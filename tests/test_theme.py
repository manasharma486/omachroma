"""Exercise installed Omarchy in an isolated, headless home and mock IPC."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import theme
import colors


class ThemeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        current = home / ".local/state/omarchy/current"
        state = home / ".local/state/omachroma"
        themes = home / ".config/omarchy/themes"
        self.scope = patch.multiple(
            theme,
            HOME=home,
            CURRENT=current,
            STATE=state,
            THEMES=themes,
            GENERATED=themes / theme.SLUG,
            BACKUP=state / "original-theme.json",
        )
        self.scope.start()
        self.addCleanup(self.scope.stop)
        env = patch.dict(
            os.environ,
            HOME=str(home),
            XDG_RUNTIME_DIR=str(home),
            XDG_CONFIG_HOME=str(home / ".config"),
            XDG_STATE_HOME=str(home / ".local/state"),
            OMARCHY_THEME_HEADLESS="1",
            OMARCHY_PATH=str(theme.STOCK.parent),
        )
        env.start()
        self.addCleanup(env.stop)
        initial = themes / "initial"
        (initial / "backgrounds").mkdir(parents=True)
        self.colors = colors.palette(["#ef3344"], {}, {})
        (initial / "colors.toml").write_text(theme._serialize(self.colors))
        (initial / "backgrounds/example.webp").write_bytes(b"fixture")
        (initial / "foot.ini").write_text("original")
        shutil.copytree(initial, current / "theme")
        (current / "theme.name").write_text("initial")
        (current / "background").symlink_to(current / "theme/backgrounds/example.webp")
        self.settings = {"excluded": ["terminal", "icons", "browser", "splash"], "smooth": False}

    @unittest.skipUnless(shutil.which("omarchy"), "Requires installed Omarchy")
    def test_native_cycle(self):
        modified = dict(self.colors, accent="#123456")
        theme.apply(modified, self.settings)
        self.assertEqual(theme.current(), "omachroma")
        self.assertEqual(theme.base(), self.colors)
        self.assertEqual((theme.CURRENT / "background").read_bytes(), b"fixture")
        self.assertEqual((theme.CURRENT / "theme/foot.ini").read_text(), "original")
        self.assertIn("#123456", (theme.CURRENT / "theme/hyprland.lua").read_text())
        self.assertIn("#123456", (theme.CURRENT / "theme/shell.toml").read_text())
        theme.apply(dict(modified, accent="#112233"), self.settings)
        self.assertEqual(theme.base(), self.colors)
        self.assertEqual(theme.restore(), "initial")
        self.assertEqual((theme.CURRENT / "background").read_bytes(), b"fixture")

    @unittest.skipUnless(shutil.which("omarchy"), "Requires installed Omarchy")
    def test_native_appearance_switch(self):
        self.settings["excluded"].remove("terminal")
        for appearance, mode, bg in (("white", "light", "#ffffff"), ("dark", "dark", "#000000")):
            palette = colors.palette(["#dd83ff"], {"style": "amoled", "appearance": appearance}, {})
            theme.apply(palette, self.settings)
            self.assertEqual(theme._read_colors()["mode"], mode)
            self.assertEqual(theme._read_colors()["background"], bg)
            for config in ("shell.toml", "kitty.conf", "neovim.lua"):
                self.assertIn(bg, (theme.CURRENT / "theme" / config).read_text())

    def test_manual_theme_and_invalid_exports(self):
        self.assertEqual(theme.restore(), "initial")
        with self.assertRaises(ValueError):
            theme.export(dict(self.colors, accent="unsafe"), "demo")
        theme.export(self.colors, "My Theme")
        with self.assertRaises(FileExistsError):
            theme.export(self.colors, "My Theme")
        theme.GENERATED.mkdir()
        with self.assertRaises(RuntimeError):
            theme.apply(self.colors, self.settings)

    def test_failed_switch_preserves_previous_generation(self):
        with patch.object(theme, "_select", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                theme.apply(self.colors, self.settings)
        self.assertFalse(theme.GENERATED.exists())
        self.assertEqual(theme.current(), "initial")

    def test_live(self):
        (theme.CURRENT / "theme.name").write_text("omachroma")
        (theme.CURRENT / "theme/shell.toml").write_text('[bar]\ntext="#111111"')
        with patch.object(subprocess, "run") as run:
            theme.live(dict(self.colors, accent="#112233"), self.settings)
            self.assertIn("#112233", run.call_args_list[0].args[0][-1])
            self.assertEqual(run.call_args_list[1].args[0][:3], ["omarchy-shell", "shell", "applyTheme"])
            run.reset_mock()
            theme.live(self.colors, {"excluded": ["shell", "hyprland"]})
            run.assert_not_called()
        self.assertEqual(theme._read_colors(), self.colors)

    def test_scene_fade_follows_focused_output(self):
        (theme.CURRENT / "theme.name").write_text("omachroma")
        (theme.CURRENT / "theme/shell.toml").write_text("")
        options = dict(self.settings, sync="scene", smooth=True, monitorAccents={"DP-2": "#aabbcc"})
        displays = b'[{"name":"DP-1","focused":false},{"name":"DP-2","focused":true}]'
        with (
            patch.object(subprocess, "check_output", return_value=displays),
            patch.object(theme, "_refresh") as refresh,
            patch.object(theme.time, "sleep"),
        ):
            theme.live(self.colors, options)
            self.assertEqual(refresh.call_count, 4)
            self.assertEqual(refresh.call_args.args[2], "#aabbcc")
            theme.reset_live(options)
            self.assertEqual(refresh.call_args.args[2], self.colors["accent"])

    def test_never_overwrite_edited_generation(self):
        theme.GENERATED.mkdir(parents=True)
        theme._stage(theme.GENERATED, theme._serialize(self.colors), [])
        with (theme.GENERATED / "colors.toml").open("a") as file:
            file.write("# local edit\n")
        with self.assertRaisesRegex(RuntimeError, "edited theme"):
            theme.apply(self.colors, self.settings)

    def test_no_privilege_prompt(self):
        with patch.object(theme, "_passwordless", return_value=False):
            self.assertEqual(theme._exclusions([]), {"browser", "splash"})
