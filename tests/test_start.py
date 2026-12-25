import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "start.sh"

# Stands in for Python, so that nothing is installed. An environment gets pip only if the system provides it.
PYTHON = """#!/bin/sh
here=$(dirname "$0")
echo "$(basename "$here") $*" >> "$LOG"
case "$*" in
  "-c import pip") [ -e "$here/pip" ] ;;
  "-m venv"*)
    [ "$3" = --clear ] && rm -rf .venv
    mkdir -p .venv/bin
    cp "$0" .venv/bin/python
    [ -e "$here/ensurepip" ] || exit 1
    touch .venv/bin/pip ;;
  "-m pip"*) [ -e "$here/pip" ] ;;
esac
"""


class StartTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "project"
        self.system = Path(folder.name) / "system"
        self.log = Path(folder.name) / "log"
        self.project.mkdir()
        self.system.mkdir()
        shutil.copy(SCRIPT, self.project)
        (self.project / "pyproject.toml").write_text("first")
        python = self.system / "python3"
        python.write_text(PYTHON)
        python.chmod(0o755)

    def start(self):
        """The exit code, and what Python was asked to do apart from checks."""
        self.log.write_text("")
        done = subprocess.run(
            ["/bin/sh", self.project / "start.sh", "--lan"],
            env={"PATH": f"{self.system}:/usr/bin:/bin", "LOG": str(self.log)},
            capture_output=True,
            timeout=20,
        )
        return done.returncode, [line for line in self.log.read_text().splitlines() if " -c " not in line]

    def test_sets_up_once_and_installs_again_after_an_update(self):
        (self.system / "ensurepip").touch()
        code, calls = self.start()
        self.assertEqual(code, 0)
        self.assertEqual([call.split()[2] for call in calls], ["venv", "pip", "idotcontrol"])
        self.assertEqual(self.start(), (0, ["bin -m idotcontrol --lan"]))
        (self.project / "pyproject.toml").write_text("second")
        self.assertEqual([call.split()[2] for call in self.start()[1]], ["pip", "idotcontrol"])

    def test_recovers_when_the_missing_system_package_was_installed(self):
        for _ in range(2):  # The advice of the system has to appear every time, not only at first.
            code, calls = self.start()
            self.assertNotEqual(code, 0)
            self.assertEqual([call.split()[2] for call in calls], ["venv"])
        (self.system / "ensurepip").touch()
        code, calls = self.start()
        self.assertEqual(code, 0)
        self.assertEqual([call.split()[2] for call in calls], ["venv", "pip", "idotcontrol"])
