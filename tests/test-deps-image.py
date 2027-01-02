#!/usr/bin/env python3
"""Pinned ddgs dependencies, on the built image (podman; same checks as HA 0.1.23).

Default (no network, blocking in CI):
1. container/deps/check-deps.py with the image's own Python as root: ddgs, primp and what they need are the
   pinned versions, once each, and /root/.cache/uv does not exist.
2. The ddgs CLI starts (`ddgs --help`). Its path comes from ddgs' own installed RECORD, not a fixed
   directory: the 1.1.2 base already ships the pinned ddgs in the venv (CLI in .venv/bin), so the
   `uv pip install --target` step only checks it and creates no site-packages/bin; on a base without
   ddgs the same step installs it and the RECORD points at site-packages/bin.
3. Hermes' own ddgs search worker (plugins/web/ddgs/_search_worker.py, the child process Hermes runs
   for every web search when `web.search_backend` is ddgs), as HERMES_UID 1000, imports ddgs and
   primp from the image: without a network it must answer a JSON envelope whose error is a network
   error, not an import error.
4. Sizes: the ddgs install layer and the contents of /root/.cache (none) are printed.

--live (network, informational in CI): the same worker runs one real search ("Home Assistant",
3 results) and prints how many results came back and their hosts. DuckDuckGo and the other engines
ddgs asks may refuse runner addresses, so CI does not block on it.

Run: python3 tests/test-deps-image.py IMAGE [--live]
"""
import json
import pathlib
import subprocess
import sys
import urllib.parse

REPO = pathlib.Path(__file__).resolve().parent.parent
PY = "/opt/hermes/.venv/bin/python3"
# Where the installer put the ddgs console script, from the RECORD of the ddgs that Python imports.
FIND_CLI = ("import importlib.metadata as m, pathlib; d = m.distribution('ddgs'); "
            "print(next(pathlib.Path(d.locate_file(f)).resolve() for f in d.files if f.parts[-2:] == ('bin', 'ddgs')))")
IMPORT_ERRORS = ("ModuleNotFoundError", "ImportError", "No module named")
QUERY = {"query": "Home Assistant", "safe_limit": 3}


def podman(*args, stdin=None, timeout=180):
    return subprocess.run(["podman", *args], input=stdin, capture_output=True, text=True, timeout=timeout)


def worker(image, network):
    # As Hermes runs it: its venv Python, cwd /opt/hermes, `plugins` importable through PYTHONPATH.
    net = ["--network", network] if network else []  # live: podman's default (rootless) network
    return podman("run", "--rm", "-i", *net, "--user", "1000:1000",
                  "--security-opt", "no-new-privileges", "--memory", "512m", "--pids-limit", "64",
                  "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONPATH=/opt/hermes", "-w", "/opt/hermes",
                  "--entrypoint", PY, image, "plugins/web/ddgs/_search_worker.py",
                  stdin=json.dumps(QUERY), timeout=120)


def envelope(result):
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return None


def main():
    image, live = sys.argv[1], "--live" in sys.argv[2:]
    if live:
        r = worker(image, None)
        env = envelope(r)
        if not env or not env.get("ok"):
            print(f"LIVE: no results (exit {r.returncode}): {(env or {}).get('error', r.stdout[-300:])!r}")
            return 1
        hosts = [urllib.parse.urlsplit(hit.get("url", "")).hostname for hit in env.get("results", [])]
        print(f"LIVE: ok, {len(hosts)} results from {', '.join(map(str, hosts))}")
        return 0 if hosts else 1

    failures = []
    r = podman("run", "--rm", "--network", "none", "--user", "0:0", "-e", "PYTHONDONTWRITEBYTECODE=1",
               "-v", f"{REPO / 'container/deps'}:/deps:ro", "--entrypoint", PY, image,
               "-I", "/deps/check-deps.py", "--forbid", "/root/.cache/uv")
    print("check-deps: " + (r.stdout + r.stderr).strip())
    if r.returncode:
        failures.append("check-deps.py failed in the image")

    r = podman("run", "--rm", "--network", "none", "--user", "1000:1000", "--entrypoint", "/bin/bash", image,
               "-c", f'cli="$({PY} -I -c "{FIND_CLI}")" && echo "$cli" && "$cli" --help')
    lines = r.stdout.splitlines()
    print(f"ddgs --help: exit {r.returncode}, {' | '.join(lines[:2]) if lines else r.stderr[-200:]!r}")
    if r.returncode or "Usage" not in r.stdout:
        failures.append("the ddgs CLI does not start")

    r = worker(image, "none")
    env = envelope(r)
    print(f"worker (no network): exit {r.returncode}, envelope {json.dumps(env)[:300] if env else None}")
    if env is None:
        failures.append("Hermes' ddgs worker printed no JSON envelope")
    elif env.get("ok") and env.get("results"):
        failures.append("results without a network")
    elif any(word in str(env.get("error", "")) for word in IMPORT_ERRORS):
        failures.append("Hermes' ddgs worker cannot import ddgs or primp")

    r = podman("run", "--rm", "--network", "none", "--user", "0:0", "--entrypoint", "/bin/sh", image, "-c",
               "du -sb /root/.cache 2>/dev/null || echo 'no /root/.cache'")
    print("root cache: " + r.stdout.strip())
    r = podman("history", "--no-trunc", "--format", "{{.Size}}\t{{.CreatedBy}}", image)
    for line in r.stdout.splitlines():
        if "woow-deps" in line:
            size, created = line.split("\t", 1)
            print(f"layer {size}: {created[-110:]}")

    for failure in failures:
        print("FAIL:", failure)
    if failures:
        return 1
    print("deps image: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
