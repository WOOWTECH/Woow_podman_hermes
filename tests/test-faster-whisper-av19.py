#!/usr/bin/env python3
"""container/patches/faster-whisper-av19.py on made-up faster-whisper installs (no image, no PyAV).

The image moves PyAV from the base's 18.1.1 (bundled FFmpeg 8.1.3) to 19.1.0 (FFmpeg 9.1, deps/av.txt).
faster-whisper 1.2.1 calls av.open(..., metadata_errors="ignore"), which PyAV 19 removed; the patch
applies faster-whisper#1495 (one call in faster_whisper/audio.py). The build runs it, runs --check and
decodes an Opus sample; this test checks the script's own contract on a throw-away site folder:
  * 1.2.1 with the anchor once: patched, the stale audio.*.pyc removed, --check ok, a second run skips;
  * an unpatched file fails --check;
  * another faster-whisper version, or the anchor missing or doubled, fails without writing.

Run: python3 -I -B tests/test-faster-whisper-av19.py
"""
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
PATCH = REPO / "container/patches/faster-whisper-av19.py"
OLD = '    with av.open(input_file, mode="r", metadata_errors="ignore") as container:\n'
NEW = '    with av.open(input_file, mode="r") as container:\n'
AUDIO = 'import av\n\n\ndef decode_audio(input_file):\n{call}        return container\n'


def site(root, version="1.2.1", body=None):
    pkg = root / "faster_whisper"
    (pkg / "__pycache__").mkdir(parents=True)
    (pkg / "audio.py").write_text(AUDIO.format(call=OLD) if body is None else body, encoding="utf-8")
    (pkg / "__pycache__" / "audio.cpython-312.pyc").write_bytes(b"stale")
    (pkg / "__pycache__" / "other.cpython-312.pyc").write_bytes(b"keep")
    info = root / f"faster_whisper-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: faster-whisper\nVersion: {version}\n")
    return pkg


def run(root, *args):
    # -I drops PYTHONPATH, so the made-up site goes first on sys.path explicitly.
    code = ("import runpy, sys; sys.path.insert(0, sys.argv[1]); sys.argv = [sys.argv[2], *sys.argv[3:]]; "
            "runpy.run_path(sys.argv[0], run_name='__main__')")
    return subprocess.run([sys.executable, "-I", "-B", "-c", code, str(root), str(PATCH), *args],
                          capture_output=True, text=True, timeout=60)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)

    good = tmp / "good"
    pkg = site(good)
    r = run(good, "--check")
    assert r.returncode == 1 and "not patched" in r.stdout, r
    r = run(good)
    assert r.returncode == 0 and "[ok]" in r.stdout, r
    text = (pkg / "audio.py").read_text(encoding="utf-8")
    assert OLD not in text and text.count(NEW) == 1 and "faster-whisper#1495" in text, text
    assert not (pkg / "__pycache__" / "audio.cpython-312.pyc").exists(), "stale audio bytecode left"
    assert (pkg / "__pycache__" / "other.cpython-312.pyc").exists(), "only audio.*.pyc may be removed"
    r = run(good, "--check")
    assert r.returncode == 0 and "[ok]" in r.stdout, r
    r = run(good)
    assert r.returncode == 0 and "[skip]" in r.stdout, r
    assert (pkg / "audio.py").read_text(encoding="utf-8") == text, "a second run must not change the file"

    cases = {
        "other version": (dict(version="1.2.2"), "faster-whisper 1.2.2, this patch is for 1.2.1"),
        "anchor missing": (dict(body=AUDIO.format(call='    with av.open(input_file) as container:\n')),
                           "anchor found 0 times"),
        "anchor twice": (dict(body=AUDIO.format(call=OLD + OLD)), "anchor found 2 times"),
    }
    for label, (kwargs, message) in cases.items():
        root = tmp / label.replace(" ", "-")
        before = site(root, **kwargs)
        original = (before / "audio.py").read_text(encoding="utf-8")
        r = run(root)
        assert r.returncode == 1 and message in r.stderr, (label, r)
        assert (before / "audio.py").read_text(encoding="utf-8") == original, (label, "file changed")

print(f"faster-whisper-av19: ok (patch, pyc, --check, idempotent; refuses {len(cases)} kinds of mismatch)")
