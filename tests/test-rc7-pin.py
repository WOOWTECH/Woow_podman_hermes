#!/usr/bin/env python3
"""The Agent Connect rc7 pin: one line, checked against the published release (or the reviewed candidate).

`target=` in docs/agent-connect-rc7-update.sh is the only place this repository names the rc7 plugin
commit. The rollback recipe reads it from the update's staging directory and the image CI reads it from
the recipe, so re-keying to the released commit is a one-line change. This check enforces that, and:

  * while tag v0.1.5-rc.7 does not exist, the pin must be the reviewed candidate (local branch
    rc7-candidate-r55 until a plugin PR exists) and carry the TODO(rc.7-tag) line and the PENDING notice
    in docs/agent-connect-rc7.md (nothing here is a release);
  * once the tag exists, the pin must equal the commit the tag points to and the TODO/PENDING markers
    must be gone - so this check turns red on the first run after rc.7 is tagged until the pin is re-keyed;
  * the pinned commit's four host files must equal the bytes baked into the image, and its
    runtime/package.json and package-lock.json must match the hashes the recipe and image CI expect.

--offline skips the GitHub lookups (tag and raw files) and keeps the local structure checks.
--plugin-source <git dir> reads the pinned commit's host files and manifests from a local plugin clone
instead of raw.githubusercontent.com (for a candidate that is not on GitHub yet); the tag lookup still
uses GitHub unless --offline is also given.
"""
import hashlib
import pathlib
import re
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
UPDATE = ROOT / "docs/agent-connect-rc7-update.sh"
ROLLBACK = ROOT / "docs/agent-connect-rc7-rollback.sh"
GUIDE = ROOT / "docs/agent-connect-rc7.md"
IMAGE_TEST = ROOT / "tests/paseo-runtime-image.py"
PLUGIN = "WOOWTECH/hermes-paseo-plugin"
TAG = "v0.1.5-rc.7"
# Reviewed rc.7 candidate (local branch rc7-candidate-r55, r55 2027-01-01; ws 8.23.4, runtime r6);
# valid only while the tag does not exist. Replace with the plugin PR head once one is opened.
CANDIDATE = "50acce81597def9dda2cca1118b75473f649958d"
HOST_FILES = ("dashboard_control.py", "profile_lifecycle.py", "resource_limits.py", "hermes")
TODO = "TODO(rc.7-tag)"
PENDING = r"^> \*\*PENDING until plugin `0\.1\.5-rc\.7` is tagged"

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.read()


args = sys.argv[1:]
plugin_source = None
if "--plugin-source" in args:
    plugin_source = args[args.index("--plugin-source") + 1]


def pinned_file(commit, name):
    if plugin_source:
        return subprocess.run(["git", "-C", plugin_source, "show", f"{commit}:{name}"],
                              capture_output=True, check=True).stdout
    return fetch(f"https://raw.githubusercontent.com/{PLUGIN}/{commit}/{name}")


update = UPDATE.read_text()
pins = re.findall(r"^target=(\S*)$", update, re.M)
check(len(pins) == 1 and re.fullmatch(r"[0-9a-f]{40}", pins[0] or ""),
      "docs/agent-connect-rc7-update.sh must have exactly one target=<full 40-hex commit> line")
target = pins[0] if pins else ""
manifest = dict((name, digest) for digest, name in
                re.findall(r"'([0-9a-f]{64})  (runtime/package(?:-lock)?\.json)'", update))
check(set(manifest) == {"runtime/package.json", "runtime/package-lock.json"},
      "the update recipe must check both runtime manifest hashes")
image_test = IMAGE_TEST.read_text()
lock_const = re.search(r'^LOCK = "([0-9a-f]{64})"$', image_test, re.M)
revision_const = re.search(r'^REVISION = "(0\.11\.2-r6-[0-9a-f]{12})"$', image_test, re.M)
check(lock_const and lock_const.group(1) == manifest.get("runtime/package-lock.json"),
      "tests/paseo-runtime-image.py LOCK must equal the recipe's package-lock.json hash")
check(revision_const and manifest.get("runtime/package-lock.json", "").startswith(revision_const.group(1)[-12:]),
      "tests/paseo-runtime-image.py REVISION must end with the first 12 characters of the lock hash")
check(revision_const and revision_const.group(1) in update,
      "the update recipe must audit the same runtime revision the image CI expects")

# The pin is not repeated anywhere else (rollback reads the stage, image CI parses the recipe).
tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
for name in tracked.decode().split("\0"):
    path = ROOT / name
    if not name or name == "tests/test-rc7-pin.py" or not path.is_file():
        continue
    text = path.read_bytes().decode(errors="replace")
    if target and target in text and path != UPDATE:
        failures.append(f"{name} repeats the rc7 pin; read it from docs/agent-connect-rc7-update.sh instead")
    if path != UPDATE and CANDIDATE in text:
        failures.append(f"{name} names the rc7 candidate commit")
check("target-commit" in update and '"$stage/target-commit"' in ROLLBACK.read_text(),
      "the update must record target-commit and the rollback must read it")
check(not re.search(r"^current=[0-9a-f]{40}$", ROLLBACK.read_text(), re.M), "the rollback must not pin a commit")
check(re.search(r"^TARGET = re\.search\(", image_test, re.M) is not None,
      "tests/paseo-runtime-image.py must read TARGET from the update recipe")

markers = {"todo": TODO in update, "pending": re.search(PENDING, GUIDE.read_text(), re.M) is not None}
state = "offline"
if "--offline" not in args:
    refs = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/{PLUGIN}.git",
                           f"refs/tags/{TAG}", f"refs/tags/{TAG}^{{}}"],
                          capture_output=True, text=True, timeout=60, check=True).stdout.split("\n")
    rows = dict(reversed(line.split("\t")) for line in refs if line)
    tagged = rows.get(f"refs/tags/{TAG}^{{}}") or rows.get(f"refs/tags/{TAG}")
    if tagged:
        state = "released"
        check(target == tagged, f"{TAG} is published at {tagged}: set target= to it (one line)")
        check(not markers["todo"], f"{TAG} is published: delete the {TODO} line above target=")
        check(not markers["pending"], f"{TAG} is published: remove the PENDING notice from docs/agent-connect-rc7.md")
    else:
        state = "pending"
        check(target == CANDIDATE, f"{TAG} is not published: the only allowed pin is the reviewed candidate")
        check(markers["todo"] and markers["pending"],
              f"{TAG} is not published: keep the {TODO} line and the PENDING notice")
    if target:
        for name in HOST_FILES:
            baked = (ROOT / "container/vendor/paseo" / name).read_bytes()
            check(pinned_file(target, "host/" + name) == baked, f"host/{name} at the pin differs from the baked host file")
        for name, digest in manifest.items():
            check(hashlib.sha256(pinned_file(target, name)).hexdigest() == digest, f"{name} at the pin differs from the recipe hash")
else:
    check(markers["todo"] == markers["pending"], "the TODO line and the PENDING notice go together")

if failures:
    for failure in failures:
        print("FAIL:", failure)
    sys.exit(1)
print(f"ok: rc7 pin {target[:12]} ({state}); host files and runtime manifests "
      + ("not fetched (offline)" if state == "offline" else
         f"checked against the local plugin clone {plugin_source}" if plugin_source else "checked against GitHub"))
if state == "pending":
    print(f"::warning::Agent Connect {TAG} is not tagged yet: the rc7 recipes still pin the candidate; "
          "keep the PR a draft. After the tag: change target= (one line) and drop the TODO/PENDING markers.")
