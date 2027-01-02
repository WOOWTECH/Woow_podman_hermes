#!/usr/bin/env python3
"""tests/upgrade-image.py's verify step, without an image: what Hermes 1.x legitimately changes on its first
start passes, a lost or flipped member choice fails.

Seen on the woow2 -> v1.1.2-woow1 rehearsal (r55, 2027-01-01): the 1.x default-plugin pass installs google,
qqbot and weixin, records them in _default_plugins_installed and in plugins/.install-metadata.json, and its
plugin admission (hermes_cli/plugins_admission.py admit_plugin_set_change) rewrites plugins.enabled and
plugins.disabled sorted. The member's three disabled plugins stay disabled; only the order differs. The old
byte/list-equality checks failed on that (file-preservation:plugins/.install-metadata.json, then
disabled-plugins:upgrade-history). This runs the real verify source against synthetic homes.
"""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types

SRC = (Path(__file__).resolve().parent / "upgrade-image.py").read_text()
VERIFY = SRC.split("verify = '''", 1)[1].split("'''", 1)[0]
DISABLED = ["disk-cleanup", "hermes-paseo", "hermes-mobile-app-connector"]
NEW = {"google": {"pinned": True, "revision": "74185f30"}, "qqbot": {"pinned": True, "revision": "565f6b52"}}


class FakeDB:
    def __init__(self, path):
        self.path = Path(path)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_session(self, sid):
        return {"id": sid}

    def get_messages(self, sid):
        return [{"content": text} for text in json.loads((self.path.parent / "history.json").read_text())]


# No PyYAML on the runner: config.yaml is written as JSON (valid YAML) and verify's `import hermes_yaml as yaml`
# gets this JSON reader.
yaml = types.SimpleNamespace(safe_load=lambda text: json.loads(text) if text.strip() else None,
                             safe_dump=lambda value, sort_keys=False: json.dumps(value, indent=1))
sys.modules["hermes_yaml"] = yaml
sys.modules["hermes_state"] = types.SimpleNamespace(SessionDB=FakeDB)


def home_tree(tmp, ledger_rows):
    home = tmp / "data"
    profile = home / "profiles/acceptance"
    for root, text in ((home, "preserved synthetic history"), (profile, "preserved profile history")):
        (root / "plugins").mkdir(parents=True)
        (root / "history.json").write_text(json.dumps([text]))
        cfg = {"approvals": {"mode": "manual"}, "web": {"search_backend": "ddgs"},
               "plugins": {"disabled": list(DISABLED), "enabled": ["security-guidance"]},
               "_default_plugins_installed": ["hermes-mobile-app-connector"]}
        (root / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
        (root / "plugins/.install-metadata.json").write_text(json.dumps(ledger_rows))
        (root / "plugins/keep.txt").write_text("member file\n")
    (home / "acceptance-profile-path").write_text(str(profile))
    names = ["plugins/.install-metadata.json", "plugins/keep.txt",
             "profiles/acceptance/plugins/.install-metadata.json", "profiles/acceptance/plugins/keep.txt"]
    (home / "acceptance-snapshot.json").write_text(json.dumps(
        {n: hashlib.sha256((home / n).read_bytes()).hexdigest() for n in names}))
    (home / "acceptance-ledgers.json").write_text(json.dumps(
        {n: json.loads((home / n).read_text()) for n in names if n.endswith(".install-metadata.json")}))
    return home, profile


def upgrade_like_1x(home, profile):
    """What the 1.x first start did on the rehearsal: sorted lists, new defaults enabled, recorded, ledgered."""
    for root in (home, profile):
        cfg = yaml.safe_load((root / "config.yaml").read_text())
        cfg["plugins"]["disabled"] = sorted(cfg["plugins"]["disabled"])
        cfg["plugins"]["enabled"] = sorted(cfg["plugins"]["enabled"] + list(NEW))
        cfg["_default_plugins_installed"] = sorted(cfg["_default_plugins_installed"] + list(NEW))
        (root / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
        ledger = json.loads((root / "plugins/.install-metadata.json").read_text())
        (root / "plugins/.install-metadata.json").write_text(json.dumps({**ledger, **NEW}, indent=2))


def verify(home):
    scope = {}
    try:
        exec(VERIFY.replace('Path("/opt/data")', repr(str(home)).join(("Path(", ")"))), scope)
        return "ok", None
    except AssertionError as error:
        return "fail", scope.get("acceptance_check")


def case(label, ledger_rows, mutate, want, want_check=None):
    with tempfile.TemporaryDirectory() as tmp:
        home, profile = home_tree(Path(tmp), ledger_rows)
        upgrade_like_1x(home, profile)
        mutate(home, profile)
        got, check = verify(home)
        assert got == want and (want_check is None or check == want_check), (label, got, check)
        print(f"ok   {label}: {got}" + (f" at {check}" if check else ""))


def edit_cfg(fn, root_name="home"):
    def mutate(home, profile):
        root = home if root_name == "home" else profile
        cfg = yaml.safe_load((root / "config.yaml").read_text())
        fn(cfg)
        (root / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    return mutate


def edit_ledger(fn):
    def mutate(home, profile):
        path = home / "plugins/.install-metadata.json"
        rows = json.loads(path.read_text())
        fn(rows)
        path.write_text(json.dumps(rows))
    return mutate


member_row = {"acceptance": {"source": "https://example.invalid/acceptance", "revision": "abc"}}
case("1.x first start (sorted lists, google/qqbot enabled and recorded, ledger rows added)", {}, lambda h, p: None, "ok")
case("... with a member ledger row kept", member_row, lambda h, p: None, "ok")
case("a disabled plugin dropped from plugins.disabled", {},
     edit_cfg(lambda c: c["plugins"]["disabled"].remove("hermes-paseo")), "fail", "disabled-plugins:upgrade-history")
case("a disabled plugin enabled", {},
     edit_cfg(lambda c: c["plugins"]["enabled"].append("hermes-paseo")), "fail", "enabled-plugins:upgrade-history")
case("the member's enable lost (profile)", {},
     edit_cfg(lambda c: c["plugins"]["enabled"].remove("security-guidance"), "profile"), "fail",
     "enabled-plugins:profile-history")
case("a plugin enabled that no default install recorded", {},
     edit_cfg(lambda c: c["plugins"]["enabled"].append("surprise")), "fail", "enabled-plugins:upgrade-history")
case("a member ledger row rewritten", member_row,
     edit_ledger(lambda r: r["acceptance"].update(revision="other")), "fail",
     "file-preservation:plugins/.install-metadata.json")
case("a ledger row for a plugin no default install recorded", {},
     edit_ledger(lambda r: r.update(surprise={"pinned": False})), "fail",
     "file-preservation:plugins/.install-metadata.json")
case("another plugin file changed", {},
     lambda h, p: (h / "plugins/keep.txt").write_text("changed\n"), "fail", "file-preservation:plugins/keep.txt")
print("upgrade-image verify: member plugin choices checked by meaning, 1.x default installs allowed")
