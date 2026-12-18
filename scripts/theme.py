"""Omarchy integration. Keep generated files separate from the user's source themes."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import tomllib

HOME = Path.home()
CURRENT = HOME / ".local/state/omarchy/current"
STATE = HOME / ".local/state/omachroma"
THEMES = HOME / ".config/omarchy/themes"
STOCK = Path(os.environ.get("OMARCHY_PATH", "/usr/share/omarchy")) / "themes"
SLUG = "omachroma"
GENERATED = THEMES / SLUG
BACKUP = STATE / "original-theme.json"
MARKER = ".omachroma-generated"
HEX = re.compile("#[0-9A-Fa-f]{6}")
FILES = {
    "shell": ["shell.toml"],
    "hyprland": ["hyprland.lua", "hyprland-preview-share-picker.css"],
    "terminal": ["foot.ini", "kitty.conf", "ghostty.conf", "alacritty.toml"],
    "btop": ["btop.theme"],
    "neovim": ["neovim.lua"],
    "vscode": ["vscode.json", "vscode-theme.json"],
    "obsidian": ["obsidian.css"],
    "browser": ["chromium.theme"],
    "qt": ["qtengine.colors"],
    "keyboard": ["keyboard.rgb"],
    "helix": ["helix.toml"],
}
# Some running programs read colors.toml directly, even when their generated
# config is pinned. Exclude their refresh commands in the child process too.
HOOKS = {
    "terminal": ["restart-terminal", "theme-set-foot", "theme-set-tmux"],
    "gtk": ["theme-set-gnome"],
    "icons": ["theme-set-icons"],
    "btop": ["restart-btop"],
    "helix": ["restart-helix"],
    **{
        key: ["theme-set-" + key]
        for key in ("vscode", "obsidian", "browser", "keyboard", "qt", "splash")
    },
}


def current():
    try:
        return (CURRENT / "theme.name").read_text().strip()
    except FileNotFoundError:
        return ""


def _backup():
    if not BACKUP.exists():
        raise RuntimeError("No saved original theme. Select an Omarchy theme before syncing.")
    return json.loads(BACKUP.read_text())


def _save(data):
    STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=STATE, delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, BACKUP)


def _read_colors():
    raw = (CURRENT / "theme/colors.toml").read_text()
    try:
        return tomllib.loads(raw)
    except tomllib.TOMLDecodeError:
        # Older community themes can have unquoted hex values.
        return dict(re.findall(r"""(?m)^\s*([\w-]+)\s*=\s*['"]?(#[0-9a-fA-F]{6}|light|dark)""", raw))


def base():
    return _backup()["colors"] if current() == SLUG else _read_colors()


def _serialize(colors):
    for key in ("background", "foreground", "accent"):
        if not HEX.fullmatch(str(colors.get(key, ""))):
            raise ValueError(f"Missing or invalid {key} color")
    lines = []
    for key, value in colors.items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
            raise ValueError(f"Invalid theme field {key!r}")
        if not isinstance(value, str) or not (
            HEX.fullmatch(value) or (key in ("mode", "theme_type") and value in ("light", "dark"))
        ):
            raise ValueError(f"Invalid value for {key}")
        lines.append(f'{key} = "{value}"\n')
    return "".join(lines)


def export(colors, name):
    slug = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug or slug == SLUG or len(slug) > 80 or (STOCK / slug).exists():
        raise ValueError("Choose a unique theme name with letters or digits")
    content = _serialize(colors)
    target = THEMES / slug
    THEMES.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Theme {slug} already exists")
    with tempfile.TemporaryDirectory(dir=THEMES, prefix=".export-") as tmp:
        draft = Path(tmp) / slug
        draft.mkdir()
        (draft / "colors.toml").write_text(content)
        draft.rename(target)
    return str(target)


def _fingerprint(directory):
    files = {}
    for path in directory.rglob("*"):
        if path == directory / MARKER:
            continue
        if path.is_symlink():
            raise RuntimeError(f"Unexpected symlink in {directory}")
        if path.is_file():
            with path.open("rb") as fp:
                files[str(path.relative_to(directory))] = hashlib.file_digest(fp, "sha256").hexdigest()
    return files


def _check_owner():
    if (STOCK / SLUG).exists() or GENERATED.is_symlink():
        raise RuntimeError("Omachroma theme name is already in use")
    if GENERATED.exists():
        marker = GENERATED / MARKER
        if (
            not marker.is_file()
            or marker.is_symlink()
            or json.loads(marker.read_text()) != _fingerprint(GENERATED)
        ):
            raise RuntimeError(f"Refusing to replace an unmanaged or edited theme at {GENERATED}")


def _stage(directory, text, excluded):
    (directory / "colors.toml").write_text(text)
    for component in excluded:
        for filename in FILES.get(component, []):
            src = CURRENT / "theme" / filename
            if src.is_file():
                shutil.copyfile(src, directory / filename)
    # --skip-background keeps the link, but its target can be *inside* the
    # directory Omarchy replaces. Carry that one asset across the switch.
    bg = CURRENT / "background"
    if bg.is_symlink() and bg.is_file():
        target = bg.resolve()
        root = (CURRENT / "theme/backgrounds").resolve()
        if target.is_relative_to(root):
            dest = directory / "backgrounds" / target.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(target, dest)
    (directory / MARKER).write_text(json.dumps(_fingerprint(directory)))


def _passwordless(command, count):
    try:
        proc = subprocess.run(
            ["sudo", "-n", "-l", "-l", "/usr/bin/" + command, *(["000000"] * count)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=3,
        )
        return proc.returncode == 0 and b"!authenticate" in proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def _select(name, excluded):
    if not name or name.startswith((".", "-")) or "/" in name or "\n" in name:
        raise ValueError("Invalid Omarchy theme name")
    with tempfile.TemporaryDirectory(dir=STATE) as skip:
        # Native retints are looked up on PATH. Scope exclusions to this
        # invocation, wait for those jobs, then remove the private directory.
        for key in excluded:
            for hook in HOOKS.get(key, []):
                (Path(skip) / ("omarchy-" + hook)).symlink_to("/usr/bin/true")
        env = dict(
            os.environ,
            PATH=skip + os.pathsep + os.environ["PATH"],
            OMARCHY_THEME_SKIP_BACKGROUND="1",
            OMARCHY_THEME_WAIT="1",
            OMARCHY_THEME_SYNC_FROM=SLUG,
        )
        result = subprocess.run(
            ["omarchy", "theme", "set", name],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=90,
        )
        if result.returncode or current() != name:
            raise RuntimeError(
                result.stderr.strip()[-400:] or f"Theme switch to {name} did not complete"
            )
        return result.stderr.strip()


def _exclusions(requested):
    excluded = set(requested)
    for key, writer, nargs in (("browser", "browser-policy", 1), ("splash", "splash-colors", 4)):
        if key not in excluded and not _passwordless("omarchy-theme-set-" + writer, nargs):
            excluded.add(key)
    return excluded


def apply(colors, settings):
    text = _serialize(colors)
    _check_owner()
    previous = current()
    if not previous:
        raise RuntimeError("Select a base theme in Omarchy before applying Omachroma")
    old = _read_colors()
    original = (
        _backup()
        if previous == SLUG
        else {
            "name": previous,
            "colors": old,
            "touched": [],
            "background": os.readlink(CURRENT / "background")
            if (CURRENT / "background").is_symlink()
            else "",
        }
    )
    excluded = _exclusions(settings.get("excluded", ["browser"]))
    original["touched"] = sorted(set(original["touched"]) | (HOOKS.keys() - excluded))
    if "shell" in excluded:
        original.setdefault("shellColors", old)
    else:
        original.pop("shellColors", None)
    THEMES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=THEMES, prefix=".omachroma-") as scratch:
        new = Path(scratch) / "new"
        last = Path(scratch) / "last"
        new.mkdir()
        _stage(new, text, excluded)
        if current() != previous:
            raise RuntimeError("Theme changed while preparing Omachroma")
        _save(original)
        if GENERATED.exists():
            GENERATED.rename(last)
        try:
            new.rename(GENERATED)
            if (
                previous == SLUG
                and settings.get("smooth")
                and old.get("accent") != colors["accent"]
                and os.environ.get("OMARCHY_THEME_HEADLESS") != "1"
            ):
                # Let the shell and borders lead into a full app retint. A
                # cold start uses Omarchy's regular theme transition.
                try:
                    live(colors, {**settings, "sync": "static"})
                except (OSError, subprocess.SubprocessError):
                    pass  # IPC may be unavailable while the shell restarts.
            if current() != previous:
                raise RuntimeError("Theme changed while applying Omachroma")
            warning = _select(SLUG, excluded)
        except Exception:
            if GENERATED.exists():
                GENERATED.rename(new)
            if last.exists():
                last.rename(GENERATED)
            if current() == SLUG and (previous != SLUG or GENERATED.exists()):
                _select(previous, excluded)
            raise
    if os.environ.get("OMARCHY_THEME_HEADLESS") != "1":
        try:
            if "shell" in excluded:
                _shell(original["shellColors"], (CURRENT / "theme/shell.toml").read_text())
            if settings.get("monitorAccents"):
                live(colors, settings)
        except (OSError, subprocess.SubprocessError) as exc:
            warning += f" Could not refresh live accents: {exc}"
    return warning


def restore():
    if current() != SLUG:
        return current()  # A manual theme selection always wins.
    saved = _backup()
    excluded = _exclusions(HOOKS.keys() - set(saved["touched"]))
    _select(saved["name"], excluded)
    bg = CURRENT / "background"
    if saved.get("background") and not bg.is_file():
        link = STATE / "restore-background"
        link.unlink(missing_ok=True)
        link.symlink_to(saved["background"])
        os.replace(link, bg)
    return saved["name"]


def _shell(colors, shell):
    def encode(text):
        return base64.b64encode(text.encode()).decode()

    raw = "".join(
        f'{k} = "{v}"\n'
        for k, v in colors.items()
        if isinstance(v, str) and HEX.fullmatch(v) and re.fullmatch(r"[\w-]+", k)
    )
    subprocess.run(
        ["omarchy-shell", "shell", "applyTheme", encode(raw), encode(shell)],
        timeout=2,
        capture_output=True,
        check=True,
    )


def _focused(accent, mapping):
    if mapping:
        monitors = subprocess.check_output(["hyprctl", "-j", "monitors"], timeout=2)
        for monitor in json.loads(monitors):
            if monitor.get("focused"):
                accent = mapping.get(monitor["name"], accent)
                break
    if not isinstance(accent, str) or not HEX.fullmatch(accent):
        raise ValueError("Invalid live accent")
    return accent


def _refresh(active, shell, accent, excluded):
    if "hyprland" not in excluded:
        code = (
            'hl.config({general={col={active_border="'
            + accent
            + '"}},group={col={border_active="'
            + accent
            + '"}}})'
        )
        subprocess.run(["hyprctl", "eval", code], timeout=2, capture_output=True, check=True)
    if "shell" not in excluded and current() == SLUG:
        shell = re.sub(
            r'(?m)^(\s*(?:active-border|countdown|accent|selection|selected-text|selected-border)\s*=\s*")'
            + re.escape(active["accent"])
            + '"',
            rf'\g<1>{accent}"',
            shell,
            flags=re.I,
        )
        _shell({**active, "accent": accent}, shell)


def _fade(start, end):
    a, b = bytes.fromhex(start[1:]), bytes.fromhex(end[1:])
    for t in (0.15625, 0.5, 0.84375):
        yield "#" + bytes(round(x + t * (y - x)) for x, y in zip(a, b)).hex()
    yield end


def live(colors, settings):
    """Refresh ephemeral accents. The controller already interpolates Live mode."""
    if current() != SLUG:
        return
    excluded = settings.get("excluded", [])
    if "shell" in excluded and "hyprland" in excluded:
        return
    active = _read_colors()
    accent = _focused(colors["accent"], settings.get("monitorAccents"))
    shell = (CURRENT / "theme/shell.toml").read_text() if "shell" not in excluded else ""
    last = STATE / "live-accent"
    start = active["accent"]
    if last.exists() and last.stat().st_mtime_ns >= (CURRENT / "theme.name").stat().st_mtime_ns:
        previous = last.read_text()
        if HEX.fullmatch(previous):
            start = previous
    smooth = settings.get("smooth") and settings.get("sync") != "live" and start != accent
    for step in _fade(start, accent) if smooth else [accent]:
        if current() != SLUG:
            return
        _refresh(active, shell, step, excluded)
        if step != accent:
            time.sleep(0.035)
    STATE.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=STATE, mode="w", delete=False) as tmp:
        tmp.write(accent)
    os.replace(tmp.name, last)


def reset_live(settings):
    if current() == SLUG:
        live(_read_colors(), {**settings, "monitorAccents": {}})
