import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import colors


class PaletteTests(unittest.TestCase):
    samples = ["#fc6120", "#169b79", "#11c4ff"]

    def test_roles_and_contrast(self):
        for style in (
            "dark",
            "light",
            "adaptive",
            "amoled",
            "vibrant",
            "pastel",
            "monochrome",
            "cinematic",
            "accent",
        ):
            for value in (0, 50, 100):
                with self.subTest(style=style, value=value):
                    result = colors.palette(
                        self.samples,
                        {
                            "style": style,
                            "saturation": value,
                            "brightness": value,
                            "contrast": 100 - value,
                            "temperature": value,
                        },
                        {},
                    )
                    for index, role in enumerate(colors.ANSI):
                        self.assertEqual(result[f"color{index}"], result[role])
                        self.assertRegex(result[role], colors.HEX)
                    for role in ("accent", "foreground"):
                        self.assertGreaterEqual(colors.contrast(result[role], result["background"]), 4.5)
                    if style == "amoled":
                        self.assertEqual(result["background"], "#000000")

    def test_accent_only_and_locks(self):
        base = colors.palette(self.samples, {"style": "light"}, {})
        updated = colors.palette(self.samples, {"style": "accent", "variant": 1}, base)
        self.assertNotEqual(updated["accent"], base["accent"])
        self.assertEqual({**updated, "accent": base["accent"]}, base)
        locked = colors.palette(
            self.samples, {"variant": 1, "locks": {"accent": "#aa0000", "color1": "#c73c26"}}, {}
        )
        self.assertEqual(locked["accent"], "#aa0000")
        self.assertEqual(locked["red"], "#c73c26")

    def test_grayscale_and_invalid_data(self):
        for sample in ("#000000", "#eeeeee"):
            result = colors.palette([sample], {}, {})
            self.assertEqual(result["mode"], "dark" if sample == "#000000" else "light")
        with self.assertRaises(ValueError):
            colors.palette(["bad source"], {}, {})

    def test_grayscale_regeneration_does_not_invent_blue(self):
        samples = ["#585858", "#c8c8c8", "#181818", "#989898", "#e8e8e8", "#383838", "#787878", "#282828"]
        accents = set()
        for index in range(len(samples)):
            palette = colors.palette(samples, {"style": "amoled", "variant": index}, {})
            accents.add(palette["accent"])
            for role, value in palette.items():
                if role != "mode":
                    self.assertEqual(len(set(bytes.fromhex(value[1:]))), 1, role)
        self.assertEqual(len(accents), len(samples))

    def test_chromatic_swatches_take_priority_and_tint_amoled(self):
        settings = {"style": "amoled", "variant": 1}
        red = colors.palette(["#777777", "#aaaaaa", "#bf1010"], settings, {})
        green = colors.palette(["#777777", "#aaaaaa", "#10bf10"], settings, {})
        for key in ("accent", "selection", "foreground", "blue"):
            self.assertNotEqual(red[key], green[key])
        self.assertGreater(int(red["accent"][1:3],16),int(red["accent"][5:],16))
        manual = colors.palette(["#444444"], dict(settings, accent="#ffaa00"), {})
        self.assertEqual(manual["accent"], "#ffaa00")

    def test_white_and_dark_across_styles(self):
        for style in "adaptive light amoled dark cinematic pastel vibrant monochrome accent".split():
            for appearance in ("white", "dark"):
                s = dict(style=style, appearance=appearance, locks={"background": "#333333"})
                p = colors.palette(self.samples, s, {"background": "#abcdef"})
                if appearance == "white":
                    self.assertEqual(p["background"], "#ffffff")
                    self.assertEqual(p["mode"], "light")
                else:
                    self.assertEqual(p["mode"], "dark")
                    self.assertLess(colors._luminance(p["background"]), 0.1)
                for role in ("foreground", "accent"):
                    self.assertGreaterEqual(colors.contrast(p[role], p["background"]), 4.5)

    def test_blend(self):
        self.assertEqual(colors.mix(self.samples), colors.mix(self.samples[::-1]))
        self.assertNotIn(colors.mix(self.samples), self.samples)
        self.assertEqual(colors.mix(["#123456"]), "#123456")

    def test_color_conversion(self):
        for sample in self.samples + ["#000000", "#ffffff", "#777777"]:
            self.assertEqual(colors._color(*colors._lch(sample)), sample)


class SamplingTests(unittest.TestCase):
    def test_scenes_static_cache_and_invalid_input(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"XDG_CACHE_HOME": directory}),
        ):
            clip = Path(directory) / "two colors ' $clip.mkv"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=red:s=96x54:r=12:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=blue:s=96x54:r=12:d=1",
                    "-filter_complex",
                    "concat=n=2:v=1:a=0",
                    "-c:v",
                    "ffv1",
                    str(clip),
                ],
                check=True,
            )
            static = colors.analyze(clip)
            self.assertFalse(static["scenes"])
            self.assertTrue(Path(static["preview"]).is_file())
            with patch.object(colors.subprocess, "run", side_effect=AssertionError):
                self.assertEqual(colors.analyze(clip), static)
            data = colors.analyze(clip, timeline=True)
            self.assertAlmostEqual(data["duration"], 2, places=2)
            self.assertGreaterEqual(len(data["scenes"]), 10)
            first = data["scenes"][0]["swatches"][0]
            last = data["scenes"][-1]["swatches"][0]
            self.assertGreater(int(first[1:3], 16), 200)
            self.assertGreater(int(last[-2:], 16), 200)
            clip.write_text("invalid")
            with self.assertRaises(ValueError):
                colors.analyze(clip)


if __name__ == "__main__":
    unittest.main()
