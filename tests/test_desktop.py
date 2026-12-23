"""Open the real window (skipped without Tk or a display)."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

try:
    import tkinter as tk
    from harnessdna.desktop import App
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Tk unavailable")
class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"HARNESSDNA_HOME": str(Path(temp.name) / "data")})
        env.start()
        self.addCleanup(env.stop)
        try:
            self.window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.window.destroy)

    def test_copy_buttons_fit_in_default_window(self):
        app = App(self.window)
        self.window.update()

        def buttons(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "TButton":
                    yield child
                yield from buttons(child)

        found = {str(b.cget("text")): b for b in buttons(self.window)}
        bottom = self.window.winfo_rooty() + self.window.winfo_height()
        for label in ("Create attachment", "Copy full attachment", "Copy MCP retrieval prompt"):
            button = found[label]
            self.assertTrue(button.winfo_ismapped(), label)
            self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight(), label)
            self.assertLessEqual(button.winfo_rooty() + button.winfo_height(), bottom, label)
        self.assertIsNotNone(app.session_workspace)


if __name__ == "__main__":
    unittest.main()
