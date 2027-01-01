#!/usr/bin/env python3
"""cont-init.d/004-woow-hold-defaults on synthetic homes, inside the candidate image (upstream's own
default-plugin and left-core code, no network):

  podman run --rm --network none -v "$PWD:/repo:ro" --entrypoint /opt/hermes/.venv/bin/python \\
    localhost/woow-hermes-agent:v1.1.2-woow1 -I /repo/tests/test-hold-defaults.py

Runs as root (the hook runs as root before stage2). Each case builds its own data directory under /tmp,
owned by the image's hermes user, runs the hook with WOOW_HOLD_DEFAULTS_DATA pointing at it, and checks
what it wrote. The last case asks upstream's install_defaults for the held names: nothing installed,
nothing owed.
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import hermes_yaml as yaml
except ImportError:
    import yaml

HOOK = Path(os.environ.get("HOLD_HOOK", Path(__file__).resolve().parent.parent
                           / "container/rootfs/etc/cont-init.d/004-woow-hold-defaults"))
INSTALL = Path("/opt/hermes")
EXAMPLE = INSTALL / "cli-config.yaml.example"
HELD = ["google", "qqbot", "weixin"]
KEY = "_default_plugins_installed"
STAMP = ".woow-default-hold-v1"
pw = pwd.getpwnam("hermes")
UID, GID = pw.pw_uid, pw.pw_gid
BASE_ENV = {k: v for k, v in os.environ.items()
            if not k.startswith(("QQ_", "WEIXIN_", "GOOGLE_", "GEMINI_", "HERMES_INFERENCE", "WOOW_HOLD"))}
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


def mkdata(root):
    os.chmod(root, 0o755)  # the hook drops to the data directory's owner, who must reach it
    d = Path(root) / "data"
    d.mkdir()
    os.chown(d, UID, GID)
    return d


def member_config(home, extra=None, mode=0o600, env=""):
    """A 0.23.6-style home as tests/upgrade-image.py seeds it (the member's choices, lists unsorted)."""
    home.mkdir(parents=True, exist_ok=True)
    os.chown(home, UID, GID)
    doc = yaml.safe_load(EXAMPLE.read_text()) or {}
    doc["_config_version"] = 56
    doc.setdefault("approvals", {})["mode"] = "manual"
    doc.setdefault("web", {})["search_backend"] = "ddgs"
    doc["plugins"] = {"disabled": ["disk-cleanup", "hermes-paseo", "hermes-mobile-app-connector"],
                      "enabled": ["security-guidance"]}
    doc[KEY] = ["hermes-mobile-app-connector"]
    for k, v in (extra or {}).items():
        doc[k] = v
    cfg = home / "config.yaml"
    cfg.write_text(yaml.safe_dump(doc, sort_keys=False))
    os.chown(cfg, UID, GID)
    os.chmod(cfg, mode)
    (home / ".env").write_text(env)
    os.chown(home / ".env", UID, GID)
    return doc


def run(data, **env):
    e = dict(BASE_ENV, WOOW_HOLD_DEFAULTS_DATA=str(data), **env)
    p = subprocess.run(["bash", str(HOOK)], env=e, capture_output=True, text=True, timeout=120)
    return p


def load(home):
    return yaml.safe_load((home / "config.yaml").read_text()) or {}


def not_hermes(home):
    """Paths under *home* not owned by hermes: the hook runs as root and must leave none (a root-owned
    config.yaml.lock, skeleton dir or backups/ copy would stop the hermes runtime later)."""
    return sorted(str(p.relative_to(home)) for p in [home, *home.rglob("*")] if p.lstat().st_uid != UID)


def case_new_volume(root):
    data = mkdata(root)
    p = run(data)
    cfg = data / "config.yaml"
    check("new volume: exit 0", p.returncode == 0, p.stderr)
    check("new volume: config.yaml seeded", cfg.is_file(), p.stdout + p.stderr)
    if not cfg.is_file():
        return
    doc, ex = load(data), yaml.safe_load(EXAMPLE.read_text()) or {}
    check("new volume: ledger holds google, qqbot, weixin", doc.get(KEY) == HELD, doc.get(KEY))
    rest = {k: v for k, v in doc.items() if k != KEY}
    check("new volume: everything else is cli-config.yaml.example", rest == ex)
    st = cfg.stat()
    check("new volume: config.yaml owned by hermes, 0640", (st.st_uid, st.st_gid, st.st_mode & 0o777) == (UID, GID, 0o640),
          (st.st_uid, st.st_gid, oct(st.st_mode)))
    check("new volume: every file the hook left is owned by hermes (none by root)", not not_hermes(data), not_hermes(data))
    check("new volume: stamp owned by hermes", (data / STAMP).stat().st_uid == UID)
    check("new volume: log line", "held google,qqbot,weixin" in p.stdout, p.stdout)


def case_upgrade_volume(root):
    data = mkdata(root)
    before = member_config(data)
    p = run(data)
    doc = load(data)
    check("0.23.6 volume: exit 0", p.returncode == 0, p.stderr)
    check("0.23.6 volume: ledger = mobile + held", doc.get(KEY) == sorted(HELD + ["hermes-mobile-app-connector"]), doc.get(KEY))
    check("0.23.6 volume: every other key equal", {k: v for k, v in doc.items() if k != KEY}
          == {k: v for k, v in before.items() if k != KEY})
    check("0.23.6 volume: plugins lists unchanged, same order", doc["plugins"] == before["plugins"], doc.get("plugins"))
    st = (data / "config.yaml").stat()
    check("0.23.6 volume: owner and mode kept", (st.st_uid, st.st_gid, st.st_mode & 0o777) == (UID, GID, 0o600),
          (st.st_uid, st.st_gid, oct(st.st_mode)))
    check("0.23.6 volume: every file the hook left is owned by hermes (none by root)", not not_hermes(data), not_hermes(data))
    # second start: nothing written
    m = (data / "config.yaml").stat().st_mtime_ns
    p2 = run(data)
    check("second start: exit 0, config.yaml untouched", p2.returncode == 0 and (data / "config.yaml").stat().st_mtime_ns == m)
    # what upstream does next: nothing installed, nothing owed
    q = subprocess.run([str(INSTALL / ".venv/bin/python"), "-I", "-c", (
        "import sys,json; sys.path.insert(0,'/opt/hermes'); from pathlib import Path; "
        "from hermes_cli import default_plugins as dp; h=Path(sys.argv[1]); "
        "es=[e for e in dp.default_entries() if e.name in ('google','qqbot','weixin')]; "
        "print(json.dumps({'entries':sorted(e.name for e in es),'r':dp.install_defaults(h, entries=es)}))"), str(data)],
        env=dict(BASE_ENV, HERMES_HOME=str(data)), capture_output=True, text=True, timeout=120)
    out = json.loads(q.stdout.strip().splitlines()[-1]) if q.returncode == 0 and q.stdout.strip() else {}
    check("upstream install_defaults on the held home: installed [] owed []",
          out.get("entries") == HELD and out.get("r", {}).get("installed") == [] and not out.get("r", {}).get("owed"),
          (q.returncode, q.stdout[-400:], q.stderr[-400:]))
    check("upstream install_defaults left plugins.enabled alone", load(data)["plugins"] == before["plugins"])


def case_qq_dotenv(root):
    data = mkdata(root)
    member_config(data, env="QQ_APP_ID=1\nQQ_CLIENT_SECRET=" + "dummy-secret\n")
    p = run(data)
    doc = load(data)
    check("QQ in .env: qqbot not held", "qqbot" not in doc.get(KEY, []) and {"google", "weixin"} <= set(doc.get(KEY, [])),
          (doc.get(KEY), p.stdout, p.stderr))
    check("QQ in .env: reported in use", "in use: qqbot" in p.stdout, p.stdout)


def case_qq_container_env(root):
    data = mkdata(root)
    member_config(data)
    run(data, QQ_APP_ID="1", QQ_CLIENT_SECRET="dummy-secret")
    check("QQ in the container env (default home): qqbot not held", "qqbot" not in load(data).get(KEY, []), load(data).get(KEY))


def case_gemini(root):
    data = mkdata(root)
    member_config(data, extra={"model": {"provider": "gemini", "default": "gemini-2.5-flash"}})
    run(data)
    check("model.provider gemini: google not held", "google" not in load(data).get(KEY, []), load(data).get(KEY))


def case_profile(root):
    data = mkdata(root)
    member_config(data)
    prof = data / "profiles" / "acceptance"
    (data / "profiles").mkdir()
    os.chown(data / "profiles", UID, GID)
    member_config(prof, env="WEIXIN_TOKEN=" + "dummy-token\nWEIXIN_ACCOUNT_ID=a\n")
    p = run(data, WEIXIN_TOKEN="", WEIXIN_ACCOUNT_ID="")
    pdoc = load(prof)
    check("profile: held too", {"google", "qqbot"} <= set(pdoc.get(KEY, [])), (pdoc.get(KEY), p.stderr))
    check("profile: judged by its own .env (weixin in use, not held)", "weixin" not in pdoc.get(KEY, []), pdoc.get(KEY))
    check("profile: the default home is not affected by the profile's .env", "weixin" in load(data).get(KEY, []))
    check("profile: stamp written", (prof / STAMP).is_file())


def case_present(root):
    data = mkdata(root)
    member_config(data)
    (data / "plugins" / "qqbot").mkdir(parents=True)
    doc0 = member_config(data, extra={"plugins": {"enabled": ["security-guidance", "weixin"], "disabled": []}})
    run(data)
    led = load(data).get(KEY, [])
    check("plugins/qqbot present: qqbot not written", "qqbot" not in led, led)
    check("weixin in plugins.enabled: not written", "weixin" not in led, led)
    check("google still held", "google" in led, led)
    check("present case: plugins block unchanged", load(data)["plugins"] == doc0["plugins"])


def case_off(root):
    data = mkdata(root)
    member_config(data)
    raw = (data / "config.yaml").read_text()
    p = run(data, WOOW_HOLD_DEFAULT_PLUGINS="off")
    check("WOOW_HOLD_DEFAULT_PLUGINS=off: nothing written", p.returncode == 0 and (data / "config.yaml").read_text() == raw
          and not (data / STAMP).exists(), p.stdout)


def case_broken(root):
    data = mkdata(root)
    (data / "config.yaml").write_text("plugins: [unclosed-woowmarker\n  : :\n")
    raw = (data / "config.yaml").read_text()
    p = run(data)
    check("broken config.yaml: exit 0", p.returncode == 0, p.stderr)
    check("broken config.yaml: not rewritten, no stamp", (data / "config.yaml").read_text() == raw and not (data / STAMP).exists())
    check("broken config.yaml: reason logged", "not done" in p.stderr, p.stderr)
    # A YAML parser error quotes the offending line (it may hold a key); only the exception type is logged.
    check("broken config.yaml: no config.yaml content in the log", "woowmarker" not in p.stdout + p.stderr, p.stderr)


def case_changed_list(root):
    data = mkdata(root)
    member_config(data)
    run(data, WOOW_HOLD_DEFAULT_PLUGINS="google")
    first = load(data).get(KEY, [])
    run(data)
    second = load(data).get(KEY, [])
    check("a longer held list on a later start adds the new names", "qqbot" not in first and {"qqbot", "weixin"} <= set(second),
          (first, second))


for case in (case_new_volume, case_upgrade_volume, case_qq_dotenv, case_qq_container_env, case_gemini, case_profile,
             case_present, case_off, case_broken, case_changed_list):
    with tempfile.TemporaryDirectory(prefix="hold-") as root:
        try:
            case(root)
        except Exception as exc:  # a crash is a failure of that case, not of the run
            check(case.__name__ + " raised", False, repr(exc))
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
