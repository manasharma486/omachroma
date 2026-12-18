"""Render the system Fastfetch layout once per theme, never at shell startup."""

import json
import os
import re
import tempfile
from pathlib import Path

SYSTEM = Path("/etc/fastfetch/config.jsonc")


def render(layout, palette):
    def rgb(role):
        value = palette[role]
        if not re.fullmatch("#[a-fA-F0-9]{6}", value):
            raise ValueError("Invalid Fastfetch color")
        return "38;2;" + ";".join(str(n) for n in bytes.fromhex(value[1:]))

    accent = rgb("accent")
    layout["logo"]["color"] = {"1": accent}
    layout.setdefault("display", {})["color"] = {"title": accent, "output": rgb("foreground")}
    keys = {"green": accent, "blue": rgb("blue"), "magenta": rgb("magenta")}
    for module in layout["modules"]:
        if not isinstance(module, dict):
            continue
        if module.get("keyColor") in keys:
            module["keyColor"] = keys[module["keyColor"]]
        if "format" in module:
            module["format"] = (
                module["format"]
                .replace("\033[90m", "\033[" + rgb("muted") + "m")
                .replace("{#1;32}", "{#1;" + accent + "}")
            )
        if module.get("text", "").startswith("theme=$(omarchy-theme-current);"):
            # Use a static module. That also saves one shell and theme lookup per terminal.
            dots = "".join(
                "\033[" + rgb(role) + "m●"
                for role in ("accent", "foreground", "cyan", "magenta", "blue", "yellow", "green", "red")
            )
            module.pop("text")
            module.update(type="custom", format="Omachroma " + dots + "\033[0m")
    return json.dumps(layout, ensure_ascii=False, indent=2) + "\n"


def sync(home, state, palette):
    link = home / ".config/fastfetch/config.jsonc"
    target = state / "fastfetch.jsonc"
    owned = link.is_symlink() and link.readlink() == target
    if palette is None:
        if owned:
            link.unlink()
        return ""
    if not SYSTEM.is_file():
        return ""
    if not owned and (link.is_symlink() or link.exists() or link.with_suffix(".json").exists()):
        return "Existing Fastfetch config left untouched"
    try:
        text = render(json.loads(SYSTEM.read_text()), palette)
        if not target.exists() or target.read_text() != text:
            state.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as tmp:
                tmp.write(text)
            os.replace(tmp.name, target)
        if not owned:
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
    except (OSError, KeyError, ValueError, TypeError) as error:
        return f"Fastfetch integration skipped ({error})"
    return ""
