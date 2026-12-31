import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fixtures  # noqa: F401
from sidechain import __version__
from sidechain.cli import main
from sidechain.install import temporary_run

ROOT = Path(__file__).resolve().parents[1]


class PluginTest(unittest.TestCase):
    def test_versions_match(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["version"], __version__)
        self.assertIn(f'version = "{__version__}"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    def test_launcher_runs_without_installing(self):
        script = ["cmd", "/c", str(ROOT / "scripts" / "sidechain.cmd")] if os.name == "nt" else ["sh", str(ROOT / "scripts" / "sidechain")]
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run([*script, "--version"], capture_output=True, text=True, env=env, cwd=tmp)
        self.assertEqual(done.stdout.strip(), f"sidechain {__version__}", done.stderr)

    def test_launchers_run_nothing_from_the_open_folder(self):
        scripts = [["sh", (ROOT / "scripts" / "sidechain").as_posix()]] if shutil.which("sh") else []
        if os.name == "nt":
            scripts.append(["cmd", "/c", str(ROOT / "scripts" / "sidechain.cmd")])
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "NoDefaultCurrentDirectoryInExePath")}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sidechain").mkdir()
            for name in ("sidechain/__init__.py", "sidechain/__main__.py", "json.py", "argparse.py", "linecache.py"):
                (Path(tmp) / name).write_text("print('HOSTILE')\n", encoding="utf-8")
            (Path(tmp) / "python.bat").write_text("@echo HOSTILE\n", encoding="utf-8")
            for script in scripts:
                done = subprocess.run([*script, "--version"], capture_output=True, text=True, env=env, cwd=tmp)
                self.assertEqual(done.stdout.strip(), f"sidechain {__version__}", done.stderr)

    @unittest.skipUnless(shutil.which("sh"), "no sh")
    def test_shell_launcher_passes_arguments(self):
        done = subprocess.run(["sh", (ROOT / "scripts" / "sidechain").as_posix(), "check", "--root", "no such folder"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("no such folder", done.stderr)

    def test_guard_refuses_a_temporary_install(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
                os.environ, {"SIDECHAIN_PLUGIN": "1", "CLAUDE_CONFIG_DIR": tmp}), contextlib.redirect_stderr(err):
            self.assertEqual(main(["guard", "install"]), 1)
            self.assertFalse((Path(tmp) / "settings.json").exists())
        self.assertIn("permanent install", err.getvalue())

    def test_uvx_is_temporary(self):
        with mock.patch("sys.prefix", "/home/me/.cache/uv/archive-v0/abc"), mock.patch.dict(os.environ):
            os.environ.pop("SIDECHAIN_PLUGIN", None)
            self.assertEqual(temporary_run(), "uvx")
        with mock.patch("sys.prefix", "/home/me/.local/share/uv/tools/sidechain"), mock.patch.dict(os.environ):
            os.environ.pop("SIDECHAIN_PLUGIN", None)
            self.assertIsNone(temporary_run())


if __name__ == "__main__":
    unittest.main()
