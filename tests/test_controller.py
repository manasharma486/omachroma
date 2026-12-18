"""Use a temporary home and synthetic clips. Never retint the running session."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import controller as c


class ControllerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for mock in (
            patch.multiple(
                c,
                HOME=root,
                CFG=root / "cfg",
                STATE=root / "state",
                DATA=root / "data",
                MOTION=root / "motion",
            ),
            patch.object(c.theme, "current", return_value="omachroma"),
            patch.object(c.theme, "base", return_value={}),
            patch.object(c.theme, "apply", return_value=""),
            patch.object(c.theme, "live"),
            patch.object(c.theme, "restore"),
            patch.object(c.colors, "analyze", side_effect=self.analyze),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        c.save(c.CFG / "settings.json", {"auto": True})
        self.a = {"name": "DP-1", "video": "/video/red.mp4"}
        self.b = {"name": "DP-2", "video": "/video/blue.mp4"}

    def analyze(self, path, timeline):
        if path == "bad":
            raise ValueError("broken")
        swatches = ["#ef0000", "#ee7700"] if "red" in path else ["#0000ff", "#1199ee"]
        scenes = [{"time": i, "swatches": [s]} for i, s in enumerate(swatches)] if timeline else []
        return dict(swatches=swatches, duration=2, scenes=scenes)

    def sync(self, *screens):
        return c.run(["sync", json.dumps(screens)])

    def test_install_previews_until_user_applies(self):
        (c.CFG / "settings.json").unlink()
        preview = self.sync(self.a)
        self.assertTrue(preview["colors"])
        self.assertFalse(preview["settings"]["auto"])
        c.theme.apply.assert_not_called()
        c.run(["apply"])
        c.theme.apply.assert_called_once()

    def test_switch_cache_profile_and_rollback(self):
        first = self.sync(self.a)
        self.sync(self.a)
        self.assertEqual(c.theme.apply.call_count, 1)
        c.run(["profile"])
        self.sync(self.b)
        c.run(["set", "style", "pastel"])
        self.assertEqual(self.sync(self.a)["colors"], first["colors"])
        with self.assertRaises(ValueError):
            self.sync(dict(self.a, video="bad"))
        self.assertEqual(c.run(["status"])["colors"], first["colors"])
        self.assertFalse(c.run(["restore"])["settings"]["enabled"])
        c.theme.restore.assert_called_once()

    def test_lightweight_sync(self):
        self.sync(self.a)
        c.run(["set", "excluded", '["browser","fastfetch"]'])
        c.theme.apply.assert_called_once()
        self.assertFalse((c.HOME / ".config/fastfetch/config.jsonc").exists())
        c.run(["set", "sync", "live"])
        control = c.read(c.STATE / "control.json")
        self.assertEqual(len(control["timeline"]["accents"]), 2)
        self.assertEqual(control["timeline"]["screen"], "DP-1")
        before = (c.STATE / "control.json").stat().st_mtime_ns
        self.sync(self.a)
        self.assertEqual((c.STATE / "control.json").stat().st_mtime_ns, before)
        c.run(["set", "sync", "static"])
        self.assertNotIn("timeline", c.read(c.STATE / "control.json"))

    def test_appearance_override_and_return_to_style(self):
        self.sync(self.a)
        original = c.run(["set", "style", "vibrant"])["colors"]
        white = c.run(["set", "appearance", "white"])
        self.assertEqual(white["colors"]["background"], "#ffffff")
        self.assertEqual(white["settings"]["style"], "vibrant")
        self.assertEqual(self.sync(self.b)["colors"]["mode"], "light")
        self.sync(self.a)
        self.assertEqual(c.run(["set", "appearance", "auto"])["colors"], original)
        c.run(["set", "schedule", "true"])
        dark = c.run(["set", "appearance", "dark"])
        self.assertEqual(c.scheduled(dark["settings"], 12)["appearance"], "dark")
        self.assertEqual(dark["colors"]["mode"], "dark")
        with self.assertRaises(ValueError):
            c.run(["set", "appearance", "invalid"])

    def test_library(self):
        self.sync(self.a)
        saved = c.run(["favorite", "Coral"])["favorites"][0]
        self.sync(self.b)
        loaded = c.run(["load", saved["id"]])
        self.assertEqual(loaded["colors"], saved["colors"])
        self.assertTrue(loaded["settings"]["locked"])
        path = c.run(["share", "Coral"])["message"]
        self.assertEqual(c.run(["import", path])["colors"], saved["colors"])
        self.assertEqual(len(c.run(["delete", saved["id"]])["favorites"]), 1)
        with self.assertRaises(ValueError):
            c.run(["share", "../unsafe"])
        c.save(
            Path(path),
            dict(colors={"accent": '<img src="x">', "background": "#111111", "foreground": "#eeeeee"}),
        )
        with self.assertRaises(ValueError):
            c.run(["import", path])

    def test_monitors_and_timeline(self):
        self.sync(self.a, self.b)
        out = c.run(["set", "monitor", "blend"])
        self.assertEqual(out["swatches"][0], c.colors.mix(["#ef0000", "#0000ff"]))
        c.run(["set", "perMonitor", "true"])
        c.run(["set", "sync", "live"])
        c.run(["tick", '{"DP-1":0.5,"DP-2":1}'])
        self.assertEqual(set(c.theme.live.call_args.args[1]["monitorAccents"]), {"DP-1", "DP-2"})
        self.assertEqual(c.frame(self.analyze("red", True), 1.5, True), ["#ee3c00"])

    def test_monitor_color_cannot_override_a_later_palette(self):
        self.sync(self.a, self.b)
        c.run(["set", "perMonitor", "true"])
        self.assertNotIn("monitorAccents", c.read(c.CFG / "settings.json"))
        stale = dict(c.read(c.CFG / "settings.json"), monitorAccents={"DP-1": "#8eb7e3"})
        c.save(c.CFG / "settings.json", stale)
        c.run(["set", "perMonitor", "false"])
        self.assertNotIn("monitorAccents", c.theme.apply.call_args.args[1])
        self.assertNotIn("monitorAccents", c.read(c.CFG / "settings.json"))

    def test_manual_switch_and_preview(self):
        self.sync(self.a)
        c.theme.current.return_value = "another"
        self.assertFalse(self.sync(self.b)["settings"]["enabled"])
        c.theme.apply.assert_called_once()
        c.run(["set", "auto", "false"])
        c.run(["set", "enabled", "true"])
        c.theme.apply.assert_called_once()

    def test_schedule_and_validation(self):
        settings = dict(c.DEFAULT, schedule=True, dayHour=21, nightHour=8)
        self.assertEqual(c.scheduled(settings, 1)["style"], "light")
        self.assertEqual(c.scheduled(settings, 12)["saturation"], 35)
        for k, v in [
            ("brightness", -1),
            ("enabled", 1),
            ("accent", "bad"),
            ("locks", {"mode": "#111111"}),
            ("excluded", ["fake"]),
        ]:
            with self.assertRaises(ValueError):
                c.validate(k, v)

    def test_markup_is_plain(self):
        view = self.sync(dict(self.a, video="/tmp/<b>oops.mp4"))
        self.assertEqual(view["history"][0]["name"], "<b>oops")
        panel = (Path(__file__).resolve().parents[1] / "Panel.qml").read_text()
        self.assertIn("textFormat: Text.PlainText", panel)
        self.assertIn(
            'tooltipText: "Omachroma"',
            (Path(__file__).resolve().parents[1] / "BarWidget.qml").read_text(),
        )
