"""Serialized controller shared by the Quickshell service, panel and CLI."""

import fcntl
import json
import os
import re
import sys
import tempfile
import time
import uuid
from pathlib import Path

import colors
import fastfetch_theme
import theme

HOME = Path.home()
CFG = HOME / ".config/omachroma"
STATE = HOME / ".local/state/omachroma"
DATA = HOME / ".local/share/omachroma"
MOTION = HOME / ".local/state/motion-wallpaper/state.json"
DEFAULT = dict(
    style="amoled",
    appearance="auto",
    sync="static",
    enabled=True,
    auto=False,
    smooth=True,
    locked=False,
    fullscreen=True,
    battery=True,
    schedule=False,
    dayHour=7,
    nightHour=19,
    perMonitor=False,
    monitor="primary",
    saturation=50,
    brightness=50,
    contrast=50,
    temperature=50,
    accent="auto",
    locks={},
    excluded=["browser"],
    variant=0,
)
PROFILE = "style saturation brightness contrast temperature accent locks variant".split()
APPS = "fastfetch splash shell hyprland terminal btop neovim vscode obsidian browser qt keyboard helix gtk icons".split()
HEX = re.compile(r"#[0-9a-fA-F]{6}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,55}")
ROLES = set(
    "accent selection muted background dark_background darker_background lighter_background foreground dark_foreground light_foreground bright_foreground red yellow orange green cyan blue magenta brown bright_red bright_yellow bright_green bright_cyan bright_blue bright_magenta".split()
)
ROLES.update(f"color{i}" for i in range(16))


def read(path, fallback=None, limit=4_000_000):
    if not path.is_file():
        return fallback
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Oversized file " + path.name)
    return json.loads(raw)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(f.name, path)


def validate(k, v):
    if k not in DEFAULT or type(v) is not type(DEFAULT[k]):
        raise ValueError("Invalid setting " + k)
    if k == "style":
        ok = v in "adaptive amoled dark light vibrant pastel monochrome accent cinematic".split()
    elif k == "appearance":
        ok = v in ("auto", "dark", "white")
    elif k == "sync":
        ok = v in ("static", "scene", "live")
    elif k == "monitor":
        ok = re.fullmatch(r"[\w.:+-]{1,80}", v)
    elif k == "locks":
        ok = all(r in ROLES and HEX.fullmatch(x) for r, x in v.items())
    elif k == "accent":
        ok = v == "auto" or HEX.fullmatch(v)
    elif k == "excluded":
        ok = len(v) <= len(APPS) and all(x in APPS for x in v)
    elif type(v) is int:
        ok = 0 <= v <= (23 if k.endswith("Hour") else 99999 if k == "variant" else 100)
    else:
        ok = True
    if not ok:
        raise ValueError("Invalid value for " + k)
    return v


def scheduled(s, hour):
    if s["appearance"] != "auto" or not s["schedule"]:
        return s.copy()
    d, n = s["dayHour"], s["nightHour"]
    if (hour - d) % 24 < (n - d) % 24:
        return dict(s, style="light")
    return dict(
        s,
        style="dark" if s["style"] in ("light", "adaptive") else s["style"],
        saturation=max(0, s["saturation"] - 15),
    )


def selection(s, screens):
    active = {x["name"]: x["video"] for x in screens if x.get("video")}
    if not active:
        return {}
    m = s["monitor"]
    if m == "blend":
        return active
    key = m if m in active else next(iter(active))
    return {key: active[key]}


def interpolate(a, b, ratio):
    def channel(i):
        x, y = int(a[i : i + 2], 16), int(b[i : i + 2], 16)
        return f"{round(x + (y - x) * ratio):02x}"

    return "#" + "".join(channel(i) for i in (1, 3, 5))


def frame(track, position, live):
    scenes = track["scenes"]
    if not scenes:
        return track["swatches"]
    duration = max(0.001, track["duration"])
    t = position % duration
    i = next((i for i, x in enumerate(scenes) if x["time"] > t), len(scenes))
    a, b = scenes[i - 1], scenes[i % len(scenes)]
    if not live or len(scenes) == 1:
        return a["swatches"]
    left = a["time"] - (duration if i == 0 else 0)
    right = b["time"] + (duration if i == len(scenes) else 0)
    ratio = min(1, max(0, (t - left) / max(0.001, right - left)))
    return [interpolate(x, y, ratio) for x, y in zip(a["swatches"], b["swatches"])]


def blend(groups):
    if len(groups) == 1:
        return groups[0]
    return [colors.mix(row) for row in zip(*groups)]


def entry(name, palette):
    return dict(name=name, id=uuid.uuid4().hex[:12], colors=palette)


def checked_name(name):
    if not NAME.fullmatch(name) or ".." in name:
        raise ValueError("Use a short name with letters, numbers, spaces or dashes")
    return name


def run(args):
    initial_theme = theme.current()
    cmd, *arg = args or ["status"]
    s = DEFAULT | read(CFG / "settings.json", {})
    # Older releases leaked runtime overrides into persistent preferences.
    s.pop("monitorAccents", None)
    view = read(STATE / "view.json", {})
    screens = read(STATE / "screens.json", None)
    if screens is None:
        m = read(MOTION, {})
        screens = [dict(name="default", video=m.get("videoPath", "") if m.get("enabled") else "")]
    message = ""
    if cmd == "sync":
        incoming = json.loads(arg[0])
        if incoming != screens or not (STATE / "screens.json").exists():
            save(STATE / "screens.json", incoming)
        screens = incoming
    if cmd == "set":
        key, value = arg
        if key == "appearance" and s["locked"]:
            raise ValueError("Unlock the current palette before changing appearance")
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            pass
        s[key] = validate(key, value)
        if s["dayHour"] == s["nightHour"]:
            raise ValueError("Day and night must start at different hours")
    elif cmd == "regenerate":
        s.update(variant=(s["variant"] + 1) % 100000, locked=False)
    elif cmd == "restore":
        theme.restore()
        s.update(enabled=False)
        view.update(applied=False)
        message = "Original theme restored"
    elif cmd == "apply":
        s["enabled"] = True
    elif cmd not in (
        "sync",
        "status",
        "tick",
        "profile",
        "unprofile",
        "favorite",
        "delete",
        "load",
        "export",
        "import",
        "share",
        "reset-live",
    ):
        raise ValueError("Unknown command. Run omachroma --help")
    selected = selection(s, screens)
    video = next(iter(selected.values()), "")
    if (
        cmd in ("sync", "set", "tick", "regenerate")
        and view.get("applied")
        and theme.current() != "omachroma"
    ):
        s.update(enabled=False)
        view.update(applied=False)
        message = "Paused after manual theme change"
        cmd = "pause"
    if cmd == "set" and arg[0] == "locked" and s["locked"] and not view.get("colors"):
        raise ValueError("Generate a palette before locking")
    if cmd == "reset-live":
        if theme.current() == "omachroma":
            theme.reset_live(s)
        return {}
    if cmd == "tick":
        if not (s["enabled"] and s["auto"] and not s["locked"] and view.get("applied")):
            return {}
        positions = json.loads(arg[0])
        tracks = read(STATE / "tracks.json", {})
        dynamic = s["sync"] != "static"
        effective = scheduled(s, time.localtime().tm_hour)

        def sample(path, name):
            return (
                frame(tracks[path], positions.get(name, 0), s["sync"] == "live")
                if dynamic
                else tracks[path]["swatches"]
            )

        if not selected or any(p not in tracks for p in selected.values()):
            return {}
        base = theme.base()
        palette = colors.palette(blend([sample(p, n) for n, p in selected.items()]), effective, base)
        if s["perMonitor"]:
            effective["monitorAccents"] = {
                x["name"]: colors.palette(sample(x["video"], x["name"]), effective, base)["accent"]
                for x in screens
                if x["video"] in tracks
            }
        marker = [palette["accent"], effective.get("monitorAccents"), positions.get("_focus")]
        previous = read(STATE / "last-live.json")
        if previous and previous[1:] == marker[1:]:
            delta = sum(
                abs(a - b) for a, b in zip(bytes.fromhex(previous[0][1:]), bytes.fromhex(marker[0][1:]))
            )
            if delta < (52 if s["sync"] == "scene" else 9):
                return {}
        if previous != marker:
            theme.live(palette, effective)
            save(STATE / "last-live.json", marker)
        return {}
    profiles = read(CFG / "profiles.json", {})
    favorites = read(DATA / "favorites.json", [])
    history = read(STATE / "history.json", [])
    if (
        cmd in ("sync", "set", "apply", "regenerate")
        and video != view.get("profileVideo", view.get("video"))
        and not s["locked"]
    ):
        if video in profiles:
            s.update(profiles[video])
        elif view.get("profileVideo", view.get("video")) in profiles:
            s.update(read(CFG / "global.json", {}))
        view["profileVideo"] = video
    if cmd in ("profile", "unprofile"):
        if not video:
            raise ValueError("Select a video first")
        if cmd == "profile":
            if not (CFG / "global.json").exists():
                save(CFG / "global.json", {k: DEFAULT[k] for k in PROFILE})
            profiles[video] = {k: s[k] for k in PROFILE}
            message = "Saved wallpaper profile"
        else:
            profiles.pop(video, None)
            message = "Removed wallpaper profile"
        save(CFG / "profiles.json", profiles)
    if cmd == "delete":
        favorites = [x for x in favorites if x["id"] != arg[0]]
        history = [x for x in history if x["id"] != arg[0]]
        save(DATA / "favorites.json", favorites)
        save(STATE / "history.json", history)
    if cmd in ("favorite", "share", "export"):
        if not view.get("colors"):
            raise ValueError("Generate a palette first")
        name = checked_name(arg[0])
        if cmd == "favorite":
            favorites.insert(0, entry(name, view["colors"]))
            favorites = favorites[:200]
            save(DATA / "favorites.json", favorites)
            message = "Saved favorite"
        elif cmd == "share":
            path = DATA / "exports" / (name + ".json")
            if path.exists():
                raise ValueError("An export with that name exists")
            save(path, dict(name=name, colors=view["colors"]))
            message = str(path)
        else:
            theme.export(view["colors"], name)
            message = "Theme exported"
    if cmd in ("load", "import"):
        if cmd == "import":
            obj = read(Path(arg[0]).expanduser(), {}, 65536)
            p = obj.get("colors", {})
            if not isinstance(p, dict) or not {"accent", "background", "foreground"} <= p.keys():
                raise ValueError("Expected an Omachroma palette JSON file")
            for role, val in p.items():
                if role == "mode" and val in ("light", "dark"):
                    continue
                if role not in ROLES or not isinstance(val, str) or not HEX.fullmatch(val):
                    raise ValueError("Invalid palette color " + role)
            p = colors.palette([p["accent"]], DEFAULT, theme.base()) | p
            favorites.insert(0, entry(checked_name(obj.get("name", "Imported")), p))
            favorites = favorites[:200]
            save(DATA / "favorites.json", favorites)
        else:
            p = next((x["colors"] for x in favorites + history if x["id"] == arg[0]), None)
            if not p:
                raise ValueError("Palette not found")
        view.update(
            colors=p,
            swatches=[p[k] for k in ("accent", "red", "yellow", "green", "cyan", "blue", "magenta")],
        )
        s["locked"] = True
        message = "Palette loaded and locked"
    if cmd in ("sync", "set", "apply", "regenerate", "load", "import"):
        effective = scheduled(s, time.localtime().tm_hour)
        tracks = {}
        if (
            video
            and not s["locked"]
            and (s["enabled"] or (cmd == "set" and arg[0] != "enabled") or cmd == "regenerate")
        ):
            paths = list(selected.values())
            if s["perMonitor"]:
                paths += [x["video"] for x in screens if x.get("video")]
            for path in dict.fromkeys(paths):
                tracks[path] = colors.analyze(path, timeline=s["sync"] != "static")
            if tracks != read(STATE / "tracks.json", {}):
                save(STATE / "tracks.json", tracks)
            swatches = blend([tracks[p]["swatches"] for p in selected.values()])
            base = theme.base()
            palette = colors.palette(swatches, effective, base)
            view.update(
                swatches=swatches, colors=palette, preview=tracks[video].get("preview", ""), video=video
            )
            if s["perMonitor"]:
                effective["monitorAccents"] = {
                    x["name"]: colors.palette(tracks[x["video"]]["swatches"], effective, base)["accent"]
                    for x in screens
                    if x.get("video")
                }
        if video and video != view.get("video") and s["locked"]:
            # A locked palette follows the title and preview of the playing clip.
            try:
                view.update(preview=colors.analyze(video).get("preview", ""), video=video)
            except ValueError:
                view.update(preview="", video=video)
        if not video:
            view.update(video="", preview="")
            message = "Waiting for Motion Wallpaper"
        should_apply = s["enabled"] and (s["auto"] or cmd == "apply") and (video or s["locked"])
        if cmd == "apply" and not (view.get("colors") and (video or s["locked"])):
            raise ValueError("Select a motion wallpaper first")
        if should_apply and view.get("colors"):
            p = view["colors"]
            # Fastfetch has its own generated config and requires no desktop retint.
            components = [app for app in s["excluded"] if app != "fastfetch"]
            signature = [p, components, effective.get("monitorAccents"), s["sync"], s["locked"]]
            if cmd == "apply" or signature != view.get("signature") or not view.get("applied"):
                if theme.current() != initial_theme:
                    raise RuntimeError("Theme changed while sampling. Sync cancelled.")
                warning = theme.apply(p, effective)
                view.update(applied=True, signature=signature)
                if warning:
                    message = warning[-300:]
                if not history or history[0]["colors"] != p:
                    history.insert(0, entry(Path(video).stem[:60] or "Palette", p))
                    history = history[:30]
                    save(STATE / "history.json", history)
        elif view.get("applied") and (STATE / "last-live.json").exists():
            theme.reset_live(s)
        (STATE / "last-live.json").unlink(missing_ok=True)
    if cmd in ("pause", "restore") or (cmd == "set" and "fastfetch" in s["excluded"]):
        fastfetch_theme.sync(HOME, STATE, None)
    elif cmd in ("sync", "apply", "set", "regenerate", "load", "import") and view.get("applied"):
        applied = view.get("signature", [None])[0]
        if applied and "fastfetch" not in s["excluded"]:
            note = fastfetch_theme.sync(HOME, STATE, applied)
            if note:
                message = note
    if cmd != "status":
        if cmd == "set" and arg[0] in PROFILE and video not in profiles:
            save(CFG / "global.json", {k: s[k] for k in PROFILE})
        view.update(error="", message=message)
        if view != read(STATE / "view.json", {}):
            save(STATE / "view.json", view)
        if s != read(CFG / "settings.json", {}):
            save(CFG / "settings.json", s)
        if cmd in ("sync", "set", "apply", "restore", "pause", "regenerate", "load", "import"):
            control = dict(
                s, applied=bool(view.get("applied")), active=bool(view.get("applied") and video)
            )
            if (
                control["active"]
                and s["enabled"]
                and s["auto"]
                and not s["locked"]
                and s["sync"] != "static"
                and len(selected) == 1
                and not s["perMonitor"]
                and video in tracks
            ):
                # Precompute accent changes once. Quickshell can skip launching
                # workers across quiet scenes or entirely fixed palettes.
                track = tracks[video]
                control["timeline"] = {
                    "screen": next(iter(selected)),
                    "duration": track["duration"],
                    "accents": [
                        colors.palette(scene["swatches"], effective, base)["accent"]
                        for scene in track["scenes"]
                    ],
                }
            if control != read(STATE / "control.json", {}):
                save(STATE / "control.json", control)
    return {
        **{k: v for k, v in view.items() if k != "signature"},
        "settings": s,
        "video": video,
        "monitors": [x["name"] for x in screens],
        "profile": video in profiles,
        "favorites": favorites,
        "history": history,
    }


def main(args):
    if args and args[0] in ("help", "--help", "-h"):
        print(
            """omachroma status | apply | regenerate | restore | profile | unprofile
omachroma set KEY VALUE   (use JSON for lists, booleans and locks)
omachroma favorite NAME | load ID | delete ID | export NAME | share NAME | import PATH
Settings: """
            + ", ".join(DEFAULT)
        )
        return
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "controller.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            print(json.dumps(run(args), separators=(",", ":")))
        except Exception as exc:
            error = str(exc)[:400] or type(exc).__name__
            if args and args[0] == "sync":
                view = read(STATE / "view.json", {})
                save(STATE / "view.json", dict(view, error=error))
            print(json.dumps({"error": error}))
            sys.exit(1)
