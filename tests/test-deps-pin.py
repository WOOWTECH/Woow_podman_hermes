#!/usr/bin/env python3
"""ddgs and what it needs at run time are pinned, and the image keeps no uv cache (as HA 0.1.23).

Up to woow5 the Containerfile pinned only `ddgs==9.16.0`; its HTTP client primp was resolved at build
time, so the woow2 the release CI built has primp 2.0.2 (image-ci run 50690070186), while a woow2
built three days after primp 2.0.3 reached PyPI on 2026-12-24 (the base's uv `exclude-newer`) has 2.0.3
(a CI rebuild of the same source on 2026-12-27 got it, run 52175428175). woow-provision makes ddgs the default web search
backend. This test checks, without podman:
  * the Containerfile installs exactly deps/ddgs.txt, hash-checked, without resolving dependencies and
    without a uv cache, runs deps/check-deps.py right after, and the build proofs refuse the cache;
  * the pin files have the right form (hashes on what is installed, none on what the base gives);
  * check-deps.py itself: it passes on a made-up site that matches and fails on every kind of drift
    (a different primp, a missing or doubled package, a new unpinned requirement, a cache left);
  * repo-checks runs this test and image-ci runs the image check.
image-ci (tests/test-deps-image.py) runs check-deps.py inside the built image."""
import pathlib
import re
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
DEPS = REPO / "container/deps"
CHECK = DEPS / "check-deps.py"
DOCKERFILE = (REPO / "container/Containerfile").read_text()
IMAGE_CI = (REPO / ".github/workflows/image-ci.yml").read_text()
REPO_CHECKS = (REPO / ".github/workflows/repo-checks.yml").read_text()

# 1. Containerfile: one ddgs install, from the pin file, hashed, no resolution, no cache, then checked.
flat = DOCKERFILE.replace("\\\n", " ")
installs = [line for line in flat.splitlines() if re.search(r"\bpip install\b", line)]
assert len(installs) == 1, installs
install = installs[0]
for flag in ("--no-cache", "--no-deps", "--require-hashes", "-r /tmp/woow-deps/ddgs.txt", '--target="$SITE"'):
    assert flag in install, (flag, install)
assert "ddgs==" not in DOCKERFILE and "DDGS_VERSION" not in DOCKERFILE, "pin ddgs in deps/ddgs.txt only"
assert re.search(r"^COPY deps/ /tmp/woow-deps/$", DOCKERFILE, re.M)
after = install.split("-r /tmp/woow-deps/ddgs.txt", 1)[1]
assert "/tmp/woow-deps/check-deps.py --forbid /root/.cache/uv" in after, after
assert after.rstrip().endswith("rm -rf /tmp/woow-deps"), after
assert "rm -rf /root/.cache/uv" not in DOCKERFILE, "--no-cache must leave no cache; the check proves it"
slim = flat.split("FROM slim AS full", 1)[0]
proofs = slim.split("# Build-time proof of every deploy.sh step", 1)[1]
assert "&& test ! -e /root/.cache/uv " in proofs, "the last build proof must refuse a uv cache"

# 1b. PyAV 19.1.0 (bundled FFmpeg 9.1; the base's 18.1.1 bundles 8.1.3): installed from deps/av.txt into
# the venv in the same RUN, hashed, no resolution, no cache; the old copy in upstream's uv cache is dropped;
# one av 19.1.0 with FFmpeg 9.1 and one libavcodec must be left. faster-whisper is patched for PyAV 19 and
# an Opus sample is decoded through it afterwards.
for piece in ('"$UV" pip install --no-cache --no-deps --require-hashes --python /opt/hermes/.venv/bin/python3 -r /tmp/woow-deps/av.txt',
              'assert v == ["19.1.0"] and av.ffmpeg_version_info == "9.1"',
              '"$UV" cache clean av --cache-dir /opt/hermes/uv-cache',
              "test \"$(find /opt/hermes -name 'libavcodec*.so*' | wc -l)\" = 1"):
    assert piece in after, ("the ddgs RUN must install and check PyAV", piece)
assert after.index("av.txt") < after.index("cache clean av") < after.index("libavcodec"), after
assert "av==" not in DOCKERFILE, "pin av in deps/av.txt only"
patches_run = re.sub(r"[ \t]+", " ", flat.split("COPY patches/ /tmp/woow-patches/", 1)[1].split("\n# deploy.sh step 7", 1)[0])
fw = "/opt/hermes/.venv/bin/python3 -I /tmp/woow-patches/faster-whisper-av19.py"
assert f"{fw} && " in patches_run and f"{fw} --check" in patches_run, "faster-whisper must be patched and checked"
assert patches_run.index(f"{fw} --check") < patches_run.index("decode_audio(\"/tmp/woow-stt.ogg\")"), \
    "the Opus decode through faster_whisper must run after the patch"
assert "-c:a libopus /tmp/woow-stt.ogg" in patches_run and "rm -f /tmp/woow-stt.ogg" in patches_run
assert 'av.ffmpeg_version_info == "9.1"' in proofs, "the last build proof must name FFmpeg 9.1 in PyAV"

# 2. Pin files.
HASHED = re.compile(r"^[a-z0-9-]+==[0-9][0-9a-z.]* --hash=sha256:[0-9a-f]{64}$")
PLAIN = re.compile(r"^[a-z0-9-]+==[0-9][0-9a-z.]*$")


def pins(path):
    return [line for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")]


installed, base = pins(DEPS / "ddgs.txt"), pins(DEPS / "ddgs-base.txt")
assert pins(DEPS / "av.txt") == [
    "av==19.1.0 --hash=sha256:11b038fd6a842030fb7d2bc9bb43c1fe3fe57009f98fe7c9ac9a5c26e1c4c190"], \
    "av.txt: one hashed av 19.1.0 line (the HA add-on pin; a change is an FFmpeg upgrade, re-check the patch)"
assert installed and all(HASHED.match(line) for line in installed), installed
assert base and all(PLAIN.match(line) for line in base), base
names = {line.split("==")[0] for line in installed}
assert {"ddgs", "primp"} <= names, names
assert not names & {line.split("==")[0] for line in base}

# 3. check-deps.py on made-up sites.
GOOD = {
    "ddgs": ("9.16.1", ["click>=8.1.8", "primp>=1.3.1", "lxml>=4.9.4", 'pytest>=8.4.1; extra == "dev"',
                        'fastapi>=0.135.1; extra == "api"']),
    "primp": ("2.0.2", ["certifi ; extra == 'dev'",
                        "typing-extensions ; python_full_version < '3.12' and extra == 'dev'"]),
    "click": ("8.5.1", []),
    "lxml": ("6.2.1", ['cssselect>=0.7; extra == "cssselect"']),
}
PINS = {"ddgs.txt": installed, "ddgs-base.txt": base}


def site(root, packages, extra=()):
    root.mkdir(parents=True)
    for name, (version, requires) in list(packages.items()) + list(extra):
        info = root / f"{name}-{version}.dist-info"
        info.mkdir()
        body = ["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}"]
        body += [f"Requires-Dist: {r}" for r in requires]
        (info / "METADATA").write_text("\n".join(body) + "\n")
    return root


def run(root, *args, deps=DEPS):
    return subprocess.run([sys.executable, "-I", str(CHECK), "--path", str(root), "--deps", str(deps), *args],
                          capture_output=True, text=True, timeout=60)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    good = site(tmp / "good", GOOD)
    r = run(good, "--forbid", str(tmp / "no-cache"))
    assert r.returncode == 0 and r.stdout.startswith("ok: ") and "primp 2.0.2" in r.stdout, r

    cases = {
        "primp 2.0.3": ({**GOOD, "primp": ("2.0.3", [])}, (), "primp is 2.0.3, pinned 2.0.2"),
        "lxml from a newer base": ({**GOOD, "lxml": ("6.3.0", [])}, (), "lxml is 6.3.0, pinned 6.2.1"),
        "click missing": ({k: v for k, v in GOOD.items() if k != "click"}, (), "click is not installed"),
        "new requirement": ({**GOOD, "ddgs": ("9.16.1", GOOD["ddgs"][1] + ["httpx>=0.28"])}, (),
                            "ddgs 9.16.1 needs httpx, which deps/ does not pin"),
        "primp twice": (GOOD, (("primp", ("2.0.3", [])),), "primp is installed 2 times"),
    }
    for label, (packages, extra, message) in cases.items():
        r = run(site(tmp / label.replace(" ", "-"), packages, extra))
        assert r.returncode == 1 and f"FAIL: {message}" in r.stdout, (label, r)

    cache = tmp / "cache" / "uv"
    cache.mkdir(parents=True)
    r = run(good, "--forbid", str(cache))
    assert r.returncode == 1 and f"FAIL: {cache} exists" in r.stdout, r

    bad = tmp / "bad-deps"
    bad.mkdir()
    (bad / "ddgs.txt").write_text("ddgs==9.16.0\n")  # no hash
    (bad / "ddgs-base.txt").write_text("\n".join(base) + "\n")
    r = run(good, deps=bad)
    assert r.returncode != 0 and "expected name==version --hash=sha256" in r.stdout + r.stderr, r

# 4. CI runs this test and checks the built candidate image.
assert "python3 tests/test-deps-pin.py" in REPO_CHECKS
assert re.search(r"python3 tests/test-deps-image\.py localhost/woow-hermes-agent:v1\.1\.2-woow\d+\n", IMAGE_CI), \
    "image-ci must run tests/test-deps-image.py on the candidate"

print(f"deps pin: ok ({', '.join(installed_line.split(' ')[0] for installed_line in installed)}, av==19.1.0 hashed; "
      f"{', '.join(base)} from the base; check-deps catches {len(cases) + 2} kinds of drift)")
