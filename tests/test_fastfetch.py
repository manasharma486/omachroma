import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import colors
import fastfetch_theme as ff


class FastfetchTest(unittest.TestCase):
    def test_palette_updates_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            state = home / "state"
            config = home / ".config/fastfetch/config.jsonc"
            original = home / "base.jsonc"
            original.write_text(
                json.dumps(
                    {
                        "logo": {},
                        "modules": [
                            {"keyColor": "green", "type": "host"},
                            {"type": "custom", "format": "\033[90mHeader"},
                            {"type": "command", "text": "theme=$(omarchy-theme-current); echo dots"},
                        ],
                    }
                )
            )
            with patch.object(ff, "SYSTEM", original):
                p = colors.palette(["#aa4488"], {}, {})
                p["accent"] = "#ff00aa"
                self.assertEqual(ff.sync(home, state, p), "")
                self.assertTrue(config.is_symlink())
                layout = json.loads(config.read_text())
                self.assertEqual(layout["logo"]["color"]["1"], "38;2;255;0;170")
                self.assertEqual(layout["modules"][0]["keyColor"], "38;2;255;0;170")
                self.assertNotIn("text", layout["modules"][2])
                timestamp = config.stat().st_mtime_ns
                ff.sync(home, state, p)
                self.assertEqual(config.stat().st_mtime_ns, timestamp)
                ff.sync(home, state, dict(p, accent="#0000ff"))
                self.assertIn("38;2;0;0;255", config.read_text())
                ff.sync(home, state, None)
                self.assertFalse(config.is_symlink())
                config.write_text("personal")
                ff.sync(home, state, p)
                ff.sync(home, state, None)
                self.assertEqual(config.read_text(), "personal")
