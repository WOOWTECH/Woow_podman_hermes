#!/usr/bin/env python3
"""The upgrade rehearsal's seed must snapshot settled user state, never an installer's staging.

image-ci run 52046785756 attempt 1 (and run 50927728546 attempts 1-2) failed with
``file-preservation:profiles/acceptance/plugins/.install-*/plugin/.git/config``: creating the
``acceptance`` profile leaves its default catalog plugins owed, Hermes hands them to a detached
installer that clones into ``plugins/.install-*/plugin`` while the seed goes on, and the seed hashed
that half-written checkout. This runs the real ``seed`` / ``verify`` sources from
tests/upgrade-image.py (only the home path is redirected) against small doubles of the Hermes
modules they import, with a double of that detached installer: it holds the same OS lock, writes a
staging ``.git/config``, rewrites it, then publishes. No podman and no image are needed.
"""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "tests/upgrade-image.py").read_text()
TREE = ast.parse(SOURCE)


def _constant(name):
    for node in TREE.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == [name]:
            return ast.literal_eval(node.value)
    raise AssertionError(f"tests/upgrade-image.py no longer defines {name}")


def _wrap_check():
    for node in TREE.body:
        if isinstance(node, ast.FunctionDef) and node.name == "wrap_check":
            namespace = {"textwrap": textwrap}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "upgrade-image.py", "exec"), namespace)
            return namespace["wrap_check"]
    raise AssertionError("tests/upgrade-image.py no longer defines wrap_check")


SEED, VERIFY, WRAP = _constant("seed"), _constant("verify"), _wrap_check()

DOUBLES = {
    "hermes_yaml.py": '''
import json
def safe_load(text):
    return json.loads(text) if text.strip() else None
def safe_dump(value, sort_keys=False):
    return json.dumps(value)
''',
    "hermes_state.py": '''
import json
from pathlib import Path
class SessionDB:
    def __init__(self, path):
        self.path = Path(path)
    def __enter__(self):
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}
        return self
    def __exit__(self, *exc):
        self.path.write_text(json.dumps(self.data))
    def create_session(self, sid, source=None):
        self.data.setdefault(sid, [])
    def append_message(self, sid, role, content):
        self.data[sid].append({"role": role, "content": content})
    def get_session(self, sid):
        return {"id": sid} if sid in self.data else None
    def get_messages(self, sid):
        return list(self.data.get(sid, []))
''',
    "hermes_cli/__init__.py": "",
    # The OS-held lock every unattended plugin installer holds (hermes_cli.default_plugins).
    "hermes_cli/default_plugins.py": '''
import fcntl, os, time
from contextlib import contextmanager
from pathlib import Path
HOME = Path(os.environ["FAKE_HERMES_HOME"])
@contextmanager
def installer_lock(wait):
    path = HOME / "cache" / "default-plugins.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError("another default plugin install is running")
                time.sleep(0.02)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
def install_and_record(*, say=print, wait=900.0, on_start_ready=None):
    with installer_lock(wait):
        (HOME / "cache" / "default-plugins.settled").write_text("settled")
        return {"owed": [], "installed": []}
''',
    "hermes_cli/profiles.py": '''
import os, subprocess, sys, time
from pathlib import Path
HOME = Path(os.environ["FAKE_HERMES_HOME"])
def create_profile(name, clone_from=None, no_alias=False, no_skills=False):
    profile = HOME / "profiles" / name
    (profile / "plugins").mkdir(parents=True)
    (profile / "config.yaml").write_text("")
    (profile / ".env").write_text("")
    if os.environ.get("FAKE_INSTALLER") == "1":
        # Hermes starts its default-plugins child detached; it is already cloning when we return.
        subprocess.Popen([sys.executable, "-I", os.environ["FAKE_INSTALLER_SCRIPT"], str(profile)],
                         start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ready = HOME / "installer-ready"
        deadline = time.monotonic() + 20
        while not ready.exists():
            if time.monotonic() > deadline:
                raise TimeoutError("installer double did not start")
            time.sleep(0.02)
    return profile
''',
}

# The detached installer double: same lock, a git-clone-like staging rewrite, then publish.
INSTALLER = '''
import os, shutil, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, os.environ["FAKE_DOUBLES"])
from hermes_cli.default_plugins import HOME, installer_lock
profile = Path(sys.argv[1])
(HOME / "installer-pid").write_text(str(os.getpid()))
with installer_lock(60):
    staging = Path(tempfile.mkdtemp(prefix=".install-", dir=profile / "plugins"))
    config = staging / "plugin" / ".git" / "config"
    config.parent.mkdir(parents=True)
    config.write_text("[core]\\n\\trepositoryformatversion = 0\\n")
    (HOME / "installer-ready").touch()
    go = HOME / "installer-go"
    deadline = time.monotonic() + 3
    while not go.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    config.write_text(config.read_text() + '[remote "origin"]\\n\\tfetch = +refs/heads/*:refs/remotes/origin/*\\n')
    (HOME / "installer-mutated").touch()
    time.sleep(3)
    published = profile / "plugins" / "default-demo"
    published.mkdir()
    (published / "plugin.yaml").write_text("name: default-demo\\n")
    shutil.rmtree(staging)
    (HOME / "cache" / "default-plugins.settled").write_text("settled")
(HOME / "installer-done").touch()
'''


class SeedQuiescence(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="seed-quiescence-")
        base = Path(self.temporary.name)
        self.home, self.doubles = base / "data", base / "doubles"
        for name, text in DOUBLES.items():
            path = self.doubles / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text))
        (base / "installer.py").write_text(INSTALLER)
        self.home.mkdir()
        (self.home / "plugins").mkdir()
        (self.home / "config.yaml").write_text("")
        (self.home / ".env").write_text("")
        (self.home / "acceptance-cookie").write_text("session=synthetic")
        self.env = dict(os.environ, FAKE_HERMES_HOME=str(self.home), FAKE_DOUBLES=str(self.doubles),
                        FAKE_INSTALLER_SCRIPT=str(base / "installer.py"), FAKE_INSTALLER="0")

    def tearDown(self):
        pid_file = self.home / "installer-pid"
        if pid_file.exists():
            deadline = time.monotonic() + 15
            while not (self.home / "installer-done").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            try:
                os.kill(int(pid_file.read_text()), 9)
            except ProcessLookupError:
                pass
        self.temporary.cleanup()

    def run_check(self, source):
        redirected = source.replace('Path("/opt/data")', f"Path({str(self.home)!r})")
        self.assertNotEqual(redirected, source, "the fixture no longer roots its home at /opt/data")
        code = f"import sys\nsys.path.insert(0, {str(self.doubles)!r})\n" + WRAP(redirected)
        result = subprocess.run([sys.executable, "-I", "-"], input=code, env=self.env,
                                capture_output=True, text=True, timeout=120)
        for line in result.stdout.splitlines():
            try:
                failure = json.loads(line)["acceptance_check_failure"]
            except (ValueError, KeyError, TypeError):
                continue
            return failure
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        return None

    def test_seed_waits_for_the_in_flight_default_plugin_install(self):
        self.env["FAKE_INSTALLER"] = "1"
        self.assertIsNone(self.run_check(SEED))
        # Let the installer double rewrite its staging checkout, as the real clone does, then verify
        # while it would still be writing (old-seed-verification / candidate-preservation).
        (self.home / "installer-go").touch()
        deadline = time.monotonic() + 10
        while not (self.home / "installer-mutated").exists():
            self.assertLess(time.monotonic(), deadline, "installer double never progressed")
            time.sleep(0.02)
        self.assertIsNone(self.run_check(VERIFY))
        snapshot = json.loads((self.home / "acceptance-snapshot.json").read_text())
        self.assertFalse([name for name in snapshot if "/.install-" in name], "staging was snapshotted")
        self.assertIn("profiles/acceptance/plugins/default-demo/plugin.yaml", snapshot,
                      "the settled default plugin is part of the preserved state")

    def test_orphaned_installer_staging_is_refused_not_snapshotted(self):
        orphan = self.home / "plugins" / ".install-orphan" / "plugin" / ".git" / "config"
        orphan.parent.mkdir(parents=True)
        orphan.write_text("[core]\n")
        failure = self.run_check(SEED)
        self.assertIsNotNone(failure, "the seed snapshotted an installer staging tree")
        self.assertEqual(failure["check"], "seed-no-installer-staging")

    def test_quiet_home_seeds_and_verifies(self):
        # The install-metadata ledger shares the staging prefix but is a file and user state.
        (self.home / "plugins" / ".install-metadata.json").write_text("{}")
        self.assertIsNone(self.run_check(SEED))
        snapshot = json.loads((self.home / "acceptance-snapshot.json").read_text())
        self.assertIn("plugins/.install-metadata.json", snapshot)
        self.assertIsNone(self.run_check(VERIFY))


if __name__ == "__main__":
    unittest.main(verbosity=2)
