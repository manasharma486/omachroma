"""Offline video sampling and perceptual Omarchy theme generation."""

from collections import Counter
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

HEX = re.compile(r"#[0-9a-fA-F]{6}")
ANSI = (
    "background red green yellow blue magenta cyan foreground muted "
    "bright_red bright_green bright_yellow bright_blue bright_magenta "
    "bright_cyan bright_foreground"
).split()


def _clip(x):
    return min(1, max(0, x))


def _linear(x):
    x /= 255
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _srgb(x):
    x = _clip(x)
    return round(255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055))


@lru_cache(8192)
def _lab(color):
    r, g, b = map(_linear, bytes.fromhex(color[1:]))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (
        0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    )


def _lch(color):
    light, a, b = _lab(color)
    return light, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def _color(light, chroma, hue):
    """Reduce chroma until the requested hue and lightness fit sRGB."""
    light = _clip(light)
    angle = math.radians(hue)
    for _ in range(60):
        a, b = chroma * math.cos(angle), chroma * math.sin(angle)
        l = (light + 0.3963377774 * a + 0.2158037573 * b) ** 3
        m = (light - 0.1055613458 * a - 0.0638541728 * b) ** 3
        s = (light - 0.0894841775 * a - 1.291485548 * b) ** 3
        rgb = (
            4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
        )
        if min(rgb) >= -1e-7 and max(rgb) <= 1.0000001:
            break
        chroma *= 0.88
    return "#" + bytes(map(_srgb, rgb)).hex()


def mix(swatches):
    """Blend equally weighted monitor swatches in perceptual color space."""
    if len(swatches) == 1:
        return swatches[0]
    l, a, b = (sum(channel) / len(swatches) for channel in zip(*map(_lab, swatches)))
    return _color(l, math.hypot(a, b), math.degrees(math.atan2(b, a)))


def _luminance(color):
    r, g, b = map(_linear, bytes.fromhex(color[1:]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((_luminance(a), _luminance(b)))
    return (y + 0.05) / (x + 0.05)


def _readable(color, bg, ratio):
    if contrast(color, bg) >= ratio:
        return color
    l, c, h = _lch(color)
    end = 1 if _luminance(bg) < 0.179 else 0
    for step in range(1, 41):
        candidate = _color(l + (end - l) * step / 40, c, h)
        if contrast(candidate, bg) >= ratio:
            return candidate
    return "#ffffff" if end else "#000000"


def _swatches(histogram):
    # Limit rare outliers before assessing chroma and perceptual separation.
    candidates = []
    for rgb, count in histogram.most_common(160):
        color = "#" + bytes(rgb).hex()
        l, c, _ = _lch(color)
        score = count**0.42 * (0.15 + 7 * c) * (0.22 + 0.78 * min(1, l / 0.4, (1 - l) / 0.19))
        candidates.append((score, color))
    # If enough midtones exist, keep letterboxing and bright flashes out
    # of the palette. A black or white clip still yields a useful swatch.
    midtones = [pair for pair in candidates if 0.16 < _lab(pair[1])[0] < 0.95]
    if len(midtones) >= 8:
        candidates = midtones
    result = []
    while candidates and len(result) < 8:
        _, best = max(candidates)
        result.append(best)
        remaining = []
        for score, color in candidates:
            distance = math.dist(_lab(color), _lab(best))
            if distance > 0.055:
                remaining.append((score * min(distance / 0.22, 1), color))
        candidates = remaining
    return result


def _ffmpeg(path, args, output):
    return subprocess.run(
        [
            "nice",
            "-n",
            "10",
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "1",
            "-filter_threads",
            "1",
            "-protocol_whitelist",
            "file,pipe",
            *args,
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-threads",
            "1",
            *output,
            "pipe:1",
        ],
        capture_output=True,
        timeout=60,
        check=True,
    ).stdout


def _frames(path, duration, timeline):
    frame_size = 96 * 54 * 3
    count = min(96, max(16, math.ceil(duration * 2))) if timeline else 16
    output = ["-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo"]
    scale = "scale=96:54:flags=fast_bilinear"
    if duration > 90:
        # Bound decode work on long videos by seeking to nearby keyframes.
        for index in range(count):
            t = duration * index / count
            raw = _ffmpeg(
                path, ["-ss", str(t), "-noaccurate_seek"], ["-frames:v", "1", "-vf", scale, *output]
            )
            if len(raw) == frame_size:
                yield t, raw
        return
    interval = duration / count
    select = f"select='gte(t,selected_n*{interval:.9f})',"
    opts = ["-frames:v", str(count), "-vf", select + scale, *output]
    raw = b""
    if not timeline:
        raw = _ffmpeg(path, ["-skip_frame", "nokey"], opts)
    if len(raw) < frame_size * 4:
        raw = _ffmpeg(path, ["-skip_loop_filter", "all"], opts)
    for i in range(len(raw) // frame_size):
        yield i * interval, raw[i * frame_size : (i + 1) * frame_size]


def _save(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(content)
    os.replace(handle.name, path)


def analyze(path, timeline=False):
    """Sample a local clip once per file revision and sampling mode."""
    try:
        path = Path(path).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("Choose a video file")
        stat = path.stat()
        key = hashlib.sha256(f"v2:{path}:{stat.st_size}:{stat.st_mtime_ns}".encode()).hexdigest()
        cache = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "omachroma"
        cache.mkdir(parents=True, exist_ok=True)
        preview = cache / f"{key}.jpg"
        target = cache / (key + (".timeline.json" if timeline else ".json"))
        if target.is_file() and preview.is_file():
            try:
                data = json.loads(target.read_text())

                def valid_swatches(items):
                    return isinstance(items, list) and items and all(HEX.fullmatch(s) for s in items)

                scenes = data["scenes"]
                if (
                    valid_swatches(data["swatches"])
                    and data["duration"] > 0
                    and isinstance(scenes, list)
                    and bool(scenes) == bool(timeline)
                    and all(
                        0 <= scene["time"] <= data["duration"] and valid_swatches(scene["swatches"])
                        for scene in scenes
                    )
                ):
                    return dict(data, preview=str(preview))
            except (ValueError, TypeError, KeyError):
                pass
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            timeout=12,
            check=True,
        )
        duration = float(probe.stdout)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Missing video duration")
        scenes, total = [], Counter()
        # Map channels into 16 bins before counting. A full-resolution frame
        # never enters Python and a timeline stores only its color swatches.
        bins = bytes((i & 240) + 8 for i in range(256))
        for t, frame in _frames(path, duration, timeline):
            pixels = iter(frame.translate(bins))
            counts = Counter(zip(pixels, pixels, pixels))
            total.update(counts)
            if timeline:
                scenes.append({"time": round(t, 4), "swatches": _swatches(counts)})
        if not total:
            raise ValueError("No video frames decoded")
        data = dict(swatches=_swatches(total), duration=duration, scenes=scenes)
        if not preview.is_file():
            jpg = _ffmpeg(
                path,
                ["-ss", str(duration * 0.35), "-noaccurate_seek"],
                ["-frames:v", "1", "-vf", "scale=480:-2", "-c:v", "mjpeg", "-f", "image2pipe"],
            )
            if jpg:
                _save(preview, jpg)
        _save(target, json.dumps(data).encode())
        return dict(data, preview=str(preview) if preview.is_file() else "")
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            detail = error.stderr.decode(errors="replace").strip()[:180]
        else:
            detail = str(error)
        raise ValueError(f"Could not analyze {Path(path).name}: {detail}") from error


def palette(swatches, settings, base):
    """Build named Omarchy roles and corresponding numbered terminal colors."""
    swatches = [s for s in swatches if isinstance(s, str) and HEX.fullmatch(s)]
    if not swatches:
        raise ValueError("No usable wallpaper colors")
    style = settings.get("style", "adaptive")
    appearance = settings.get("appearance", "auto")
    # A forced canvas takes precedence over a base theme's fixed colors.
    if appearance != "auto" and style == "accent":
        style = "adaptive"
    # Neutral pixels are common even on vivid clips. Prefer colors that
    # actually have a hue, while keeping a grayscale source truly neutral.
    chromatic = [s for s in swatches if _lch(s)[1] >= 0.008]
    candidates = chromatic or swatches
    variation = int(settings.get("variant", 0))
    variant = variation % len(candidates)
    chosen = settings.get("accent", "auto")
    manual = isinstance(chosen, str) and HEX.fullmatch(chosen)
    seed = chosen if manual else candidates[variant]
    source_l, chroma, hue = _lch(seed)
    neutral = chroma < 0.008

    def slider(name):
        return 2 * _clip(float(settings.get(name, 50)) / 100) - 1

    brightness, strength = slider("brightness"), slider("contrast")
    temperature = slider("temperature")
    target = 55 if temperature >= 0 else 245
    hue += ((target - hue + 180) % 360 - 180) * abs(temperature) * 0.35
    saturation = (1 + slider("saturation")) * {"pastel": 0.62, "vibrant": 1.55, "cinematic": 0.82}.get(
        style, 1
    )
    light = style == "light" or (
        style == "adaptive" and sum(_lab(s)[0] for s in swatches) / len(swatches) > 0.73
    )
    if appearance != "auto":
        light = appearance == "white"
    direction = -1 if light else 1
    bg = 0.956 if light else 0.125 if style == "cinematic" else 0.195
    bg += brightness * 0.064 - direction * strength * 0.044
    tint = min(0.036, chroma * 0.18 + 0.007) * saturation
    if neutral:
        saturation = tint = 0
    # Keep the AMOLED canvas black without stripping the hue from text.
    ink = min(0.052, chroma * 0.35) * saturation
    if appearance == "white":
        bg, tint = 1.0, 0
    elif style == "amoled":
        bg = tint = 0
    fg = (0.245 if light else 0.90) + direction * strength * 0.072 + brightness * 0.026
    accent_l = (0.49 if light else 0.77) + brightness * 0.08
    if style == "pastel":
        accent_l += 0.08
    if neutral:
        # Map dark and light samples into separate readable ranges instead
        # of clipping several dark swatches to the very same contrast floor.
        accent_l = (0.18 if light else 0.59) + source_l * 0.38 + brightness * 0.055
    else:
        accent_l += (source_l - 0.6) * 0.20
        if len(candidates) == 1:
            accent_l += (0, 0.10, -0.09)[variation % 3]
    accent_c = min(0.22, chroma * 1.16) * saturation
    accent = seed if manual else _color(accent_l, accent_c, hue)
    result = {
        "mode": "light" if light else "dark",
        "background": _color(bg, tint, hue),
        "dark_background": _color(bg - 0.046, tint * 0.8, hue),
        "darker_background": _color(bg - 0.085, tint * 0.6, hue),
        "lighter_background": _color(bg + direction * 0.09, tint + 0.012 * saturation, hue),
        "foreground": _color(fg, ink, hue),
        "light_foreground": _color(fg + direction * 0.045, ink * 0.75, hue),
        "bright_foreground": _color(fg + direction * 0.09, ink * 0.45, hue),
        "dark_foreground": _color(0.53 if light else 0.62, ink, hue),
        "muted": _color(0.56 if light else 0.61, ink, hue),
        "selection": _color(
            bg + direction * (0.30 if style == "amoled" and not light else 0.15), 0.058 * saturation, hue
        ),
        "accent": accent,
    }
    for i, (name, angle) in enumerate(
        dict(red=25, green=145, yellow=93, blue=257, magenta=322, cyan=200, orange=55, brown=48).items()
    ):
        # Anchor each ANSI role to a nearby source hue where possible.
        # Preserve enough separation to distinguish command and editor states.
        value = accent_l - (0.12 * direction if name == "brown" else 0)
        if style == "monochrome" or neutral:
            angle, value = hue, accent_l + (i - 3.5) * 0.04
            role_c = accent_c
        else:
            def distance(h):
                return (h - angle + 180) % 360 - 180

            nearest = min((_lch(s) for s in candidates), key=lambda x: abs(distance(x[2])))
            delta = distance(nearest[2])
            value += (nearest[0] - 0.6) * 0.12
            if abs(delta) <= 48:
                angle += delta * 0.85
            else:
                angle += distance(hue) * 0.26
            role_c = min(0.18, 0.055 + nearest[1] * 0.65) * saturation
        result[name] = _color(value, role_c, angle)
        if i < 6:
            result["bright_" + name] = _color(value + direction * 0.09, role_c * 1.12, angle)
    if style == "accent":
        for name, value in base.items():
            if name == "mode" and value in ("light", "dark"):
                result[name] = value
            elif (name in result or re.fullmatch(r"color(?:[0-9]|1[0-5])", name)) and (
                isinstance(value, str) and HEX.fullmatch(value)
            ):
                result[name] = value
        for index, role in enumerate(ANSI):
            if role not in base and f"color{index}" in result:
                result[role] = result[f"color{index}"]
        result["accent"] = accent
    locks = {
        k: v for k, v in settings.get("locks", {}).items() if isinstance(v, str) and HEX.fullmatch(v)
    }
    if appearance != "auto":
        # Temporarily suspend surface and text pins that could invert contrast.
        for key in list(locks):
            if key.endswith(("background", "foreground")) or key in ("color0", "color7", "color15", "selection", "muted", "color8"):
                del locks[key]
    for i, name in enumerate(ANSI):
        if f"color{i}" in locks:
            locks.setdefault(name, locks[f"color{i}"])
    for name in (result.keys() & locks.keys()) - {"mode"}:
        result[name] = locks[name]
    for name in result:
        if name in locks or (style == "accent" and name != "accent"):
            continue
        if name in ("foreground", "bright_foreground", "light_foreground", "accent"):
            result[name] = _readable(result[name], result["background"], 4.5)
        elif name in ANSI or name in ("dark_foreground", "orange", "brown"):
            if name != "background":
                result[name] = _readable(result[name], result["background"], 3)
    result.update({f"color{i}": result[name] for i, name in enumerate(ANSI)})
    return result
