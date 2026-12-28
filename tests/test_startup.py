"""Isolated launcher tests. No host virtual environment or SDK is required."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import venv

from debugger import dependencies
from debugger.assets import Problem, ROOT


class Dependencies(unittest.TestCase):
    def test_reports_both_host_gaps_without_exposing_import_errors(self):
        def unavailable(module):
            if module in ("OpenGL", "PyQt6.QtWidgets"):
                raise ImportError("private import detail")

        with patch.object(dependencies, "import_module", side_effect=unavailable), \
                patch.object(dependencies, "has_runtime", return_value=True), \
                patch.dict(os.environ, LIVE2D_GL="egl"):
            with self.assertRaises(Problem) as raised:
                dependencies.preflight()
        message = str(raised.exception)
        self.assertIn("PyQt6", message)
        self.assertIn("PyOpenGL", message)
        self.assertNotIn("private", message)
        self.assertNotIn("live2d-py", message)

    def test_gui_can_inspect_files_without_runtime(self):
        with patch.object(dependencies, "has_runtime", return_value=False), \
                patch.dict(os.environ, LIVE2D_GL="egl"):
            dependencies.preflight(gui=True)
            with self.assertRaisesRegex(Problem, "live2d-py"):
                dependencies.preflight()

    def test_driver_requirements(self):
        with patch.object(dependencies, "has_runtime", return_value=True), \
                patch.object(dependencies.util, "find_spec", return_value=None), \
                patch.dict(os.environ, LIVE2D_GL="pygame", LIVE2D_RUNTIME=""):
            with self.assertRaisesRegex(Problem, "pygame-ce"):
                dependencies.preflight()
            os.environ["LIVE2D_GL"] = "invalid"
            with self.assertRaisesRegex(Problem, "LIVE2D_GL"):
                dependencies.preflight()
            os.environ["LIVE2D_GL"] = ""
            self.assertEqual(dependencies.gl_driver(), "egl")

    def test_explicit_runtime_directory_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "pygame.py").write_text("raise AssertionError('must not import')")
            Path(tmp, "live2d.py").write_text("raise AssertionError('must not import')")
            with patch.dict(os.environ, LIVE2D_RUNTIME=tmp, LIVE2D_GL=""):
                self.assertEqual(dependencies.gl_driver(), "pygame")
                self.assertTrue(dependencies.has_runtime())

    def test_doctor_does_not_import_runtime(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            # A placeholder in the explicit search directory must never execute.
            Path(tmp, "live2d.py").write_text("raise AssertionError()")
            with patch.dict(os.environ, LIVE2D_RUNTIME=tmp, LIVE2D_GL="egl"), \
                    patch.object(dependencies, "import_module", wraps=dependencies.import_module) as imp, \
                    redirect_stdout(output):
                dependencies.preflight(verbose=True)
            self.assertNotIn(tmp, output.getvalue())
        self.assertNotIn("live2d", [call.args[0] for call in imp.call_args_list])
        self.assertIn("尚未", output.getvalue())


class Startup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "test project"
        self.project.mkdir()
        self.launcher = self.project / "start.sh"
        shutil.copy2(ROOT / "start.sh", self.launcher)
        (self.project / "debugger").symlink_to(ROOT / "debugger", target_is_directory=True)
        self.config = self.project / ".live2d-python"

    def run_script(self, *args, **env):
        # Pass only launcher settings, never the invoking user's runtime directory.
        return subprocess.run([self.launcher, *args], cwd=self.root, text=True,
                              capture_output=True, timeout=15, env={"PATH": os.environ["PATH"], **env})

    def test_binding_persistence_override_and_relative_model(self):
        # Simulate the target interpreter to test shell dispatch on non-3.12 hosts.
        directory = self.root / "fake 312"
        (directory / "bin").mkdir(parents=True)
        stub = directory / "bin/python"
        stub.write_text("""#!/usr/bin/env bash
[[ $1 == -E && $2 == -B ]] || exit 2
if [[ $3 == -c ]]; then exit 0; fi
[[ $3 == -m && $4 == debugger ]] || exit 3
if [[ $5 == --doctor ]]; then echo test-doctor; exit 0; fi
if [[ $5 == --check ]]; then
    [[ $6 == "$CALLER/a model.model3.json" ]] || exit 4
    echo test-check; exit 0
fi
[[ $5 == "$CALLER/a model.model3.json" ]] || exit 4
echo test-model
""")
        stub.chmod(0o700)
        bind = self.run_script("--use-venv", VIRTUAL_ENV=str(directory))
        self.assertEqual(bind.returncode, 0)
        self.assertNotIn(str(directory), bind.stdout + bind.stderr)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.run_script("--doctor").stdout.strip(), "test-doctor")
        self.assertEqual(self.run_script("a model.model3.json", CALLER=str(self.root)).stdout.strip(),
                         "test-model")
        self.assertEqual(self.run_script("--check", "a model.model3.json", CALLER=str(self.root)).stdout.strip(),
                         "test-check")
        explicit = self.run_script("--help", LIVE2D_PYTHON=sys.executable)
        self.assertEqual(explicit.returncode, 0)
        self.assertIn("--doctor", explicit.stdout)
        self.assertNotEqual(self.run_script("--use-venv", "missing").returncode, 0)
        self.assertEqual(self.run_script("--doctor").stdout.strip(), "test-doctor")

    def test_bad_interpreter_and_unknown_options(self):
        bad = self.run_script("--help", LIVE2D_PYTHON=str(self.root / "missing"))
        self.assertNotEqual(bad.returncode, 0)
        self.assertNotIn(str(self.root), bad.stderr)
        invalid = self.run_script("--unknown", LIVE2D_PYTHON=sys.executable)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("--doctor", invalid.stderr)

    def test_actual_clean_venv_no_cross_abi_imports(self):
        target = self.root / "isolated venv"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(target)
        bind = self.run_script("--use-venv", target)
        if sys.version_info[:2] == (3, 12):
            self.assertEqual(bind.returncode, 0)
        else:
            self.assertNotEqual(bind.returncode, 0)
            self.assertFalse(self.config.exists())
        options = dict(LIVE2D_PYTHON=str(target / "bin/python"),
                       PYTHONPATH=str(self.root), PYTHONHOME=str(self.root))
        help_result = self.run_script("--help", **options)
        self.assertEqual(help_result.returncode, 0)
        for mode in ("--doctor", "--check"):
            result = self.run_script(mode, **options)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn(str(target), result.stdout + result.stderr)
            self.assertIn("虚拟环境", result.stdout + result.stderr)
            for module in ("PyQt6", "PyOpenGL", "Pillow", "NumPy", "live2d-py"):
                self.assertIn(module, result.stderr)
