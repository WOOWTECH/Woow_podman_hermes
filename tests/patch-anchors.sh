#!/usr/bin/env bash
# tests/patch-anchors.sh: check the image patches against the upstream source at the pinned base tag,
# before a build gets that far:
#   - container/patches/scoped-prompt-gc.py accepts the upstream session module (its reviewed source
#     hash) and its output passes its own --check
#   - container/patches/upstream-1.0.1-dashboard.py: --check refuses the unpatched source, the
#     patch applies to the reviewed source hashes, its output passes --check, and a changed source is
#     refused without writing either file
#   - the upstream contracts that replaced the dropped iss-callback / iss-permissive patches and the
#     approval patch are still there (the same anchors upstream-contract.py and the Containerfile
#     build proof rely on)
#   - what the Paseo host adapter (container/vendor/paseo) hooks into: the dashboard's auth guard and
#     plugin enable set, the s6 dashboard service it reloads, and the privilege-drop shim that execs
#     the venv entry point the adapter's wrapper replaces
# The build fails on the same drift; this only moves the failure earlier (and into CI).
#
#   tests/patch-anchors.sh [--tag v0.23.6]
#
# Downloads only reviewed source files at the immutable source commit. Missing files,
# network failure and source drift fail the check; none is accepted as a passing skip.
set -euo pipefail
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
TAG=$(sed -n 's/.*hermes-agent:\([^@]*\)@.*/\1/p' "$REPO/scripts/common.sh" | head -n1)
if (($#)); then
  [[ $# == 2 && $1 == --tag && $2 == "$TAG" ]] || { echo "only the reviewed pinned tag is accepted" >&2; exit 1; }
fi
[[ -n $TAG ]] || { echo "cannot determine the upstream tag from scripts/common.sh" >&2; exit 1; }
REF=$(sed -n 's/^HERMES_UPSTREAM_REF=//p' "$REPO/scripts/common.sh")
[[ $REF =~ ^[0-9a-f]{40}$ ]] || { echo "missing immutable upstream source ref" >&2; exit 1; }
BASE=https://raw.githubusercontent.com/NousResearch/hermes-agent/$REF
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

files=(persistence/sqlite/conversation/_store/sessions.py hermes_cli/web_routers/mcp.py
  tools/mcp/oauth.py tools/mcp/dashboard_oauth.py approval/gate.py
  hermes_cli/web_server.py hermes_cli/plugins_cmd.py docker/hermes-exec-shim.sh docker/s6-rc.d/dashboard/run
  hermes_cli/dashboard_auth/middleware.py hermes_cli/web_git.py)
for f in "${files[@]}"; do
  mkdir -p "$WORK/$(dirname "$f")"
  if ! curl -fsSL --retry 4 --retry-all-errors -m 30 -o "$WORK/$f" "$BASE/$f"; then
    echo "FAIL patch-anchors: required upstream source unavailable: $f" >&2
    exit 1
  fi
done

fails=0
# scoped-prompt-gc.py patches in place, then verifies; run it against a copy of the module.
python3 - "$REPO/container/upstream.json" "$WORK" <<'PY'
import hashlib, json, pathlib, sys
lock = json.loads(pathlib.Path(sys.argv[1]).read_text())
for name, digest in lock['source_sha256'].items():
    assert hashlib.sha256((pathlib.Path(sys.argv[2]) / name).read_bytes()).hexdigest() == digest, name
PY
if python3 "$REPO/container/patches/scoped-prompt-gc.py" --directory "$WORK" >/dev/null \
  && python3 "$REPO/container/patches/scoped-prompt-gc.py" --directory "$WORK" --check >/dev/null; then
  echo "ok   scoped-prompt-gc.py applies to upstream $TAG and verifies"
else
  echo "FAIL scoped-prompt-gc.py does not accept upstream $TAG: review the new session module and update its pins"
  fails=$((fails + 1))
fi

# upstream-1.0.1-dashboard.py on copies of the two upstream modules.
FIX="$REPO/container/patches/upstream-1.0.1-dashboard.py"
FIXW="$WORK/dashboard-fix"
mkdir -p "$FIXW/hermes_cli/dashboard_auth"
cp "$WORK/hermes_cli/web_git.py" "$FIXW/hermes_cli/web_git.py"
cp "$WORK/hermes_cli/dashboard_auth/middleware.py" "$FIXW/hermes_cli/dashboard_auth/middleware.py"
if ! python3 "$FIX" --directory "$FIXW" --check >/dev/null 2>&1 \
  && python3 "$FIX" --directory "$FIXW" >/dev/null \
  && python3 "$FIX" --directory "$FIXW" --check >/dev/null \
  && python3 "$FIX" --directory "$FIXW" >/dev/null; then
  echo "ok   upstream-1.0.1-dashboard.py applies to upstream $TAG, verifies, and is idempotent"
else
  echo "FAIL upstream-1.0.1-dashboard.py does not accept upstream $TAG: review the new modules and update its pins"
  fails=$((fails + 1))
fi
cp "$WORK/hermes_cli/web_git.py" "$FIXW/hermes_cli/web_git.py"
cp "$WORK/hermes_cli/dashboard_auth/middleware.py" "$FIXW/hermes_cli/dashboard_auth/middleware.py"
printf '\n# drift\n' >>"$FIXW/hermes_cli/web_git.py"
before=$(sha256sum "$FIXW/hermes_cli/dashboard_auth/middleware.py")
if python3 "$FIX" --directory "$FIXW" >/dev/null 2>&1; then
  echo "FAIL upstream-1.0.1-dashboard.py accepted a changed source"
  fails=$((fails + 1))
elif [[ $(sha256sum "$FIXW/hermes_cli/dashboard_auth/middleware.py") != "$before" ]]; then
  echo "FAIL upstream-1.0.1-dashboard.py wrote one file before refusing the other"
  fails=$((fails + 1))
else
  echo "ok   upstream-1.0.1-dashboard.py refuses a changed source and writes nothing"
fi

# anchor <file> <fixed string> <what>
anchor() {
  if grep -qF -- "$2" "$WORK/$1"; then
    echo "ok   $3"
  else
    echo "FAIL $3: '$2' is gone from $1 in upstream $TAG"
    fails=$((fails + 1))
  fi
}
anchor hermes_cli/web_routers/mcp.py 'iss: Optional[str] = None' "the dashboard OAuth callback still takes the RFC 9207 iss"
anchor tools/mcp/oauth.py '_authorization_code_result(*await dashboard_flow.wait_for_callback())' "the MCP OAuth flow still hands iss to the SDK"
anchor approval/gate.py 'def _presence(' "the approval gate still routes through _presence"
anchor approval/gate.py '_NOTIFIER_BLIND_APPROVAL_PLATFORMS' "unattended platforms still get the deny path"
anchor hermes_cli/web_server.py 'def _require_token(request: Request) -> None:' "the Paseo adapter's auth guard (web_server._require_token) is still there"
anchor hermes_cli/plugins_cmd.py '_get_disabled_set = ' "the Paseo adapter's plugin enable/disable sets are still there"
anchor docker/hermes-exec-shim.sh 'REAL=/opt/hermes/.venv/bin/hermes' "the privilege-drop shim still execs the venv entry point the Paseo wrapper replaces"
anchor docker/s6-rc.d/dashboard/run 's6-setuidgid hermes hermes dashboard' "the dashboard still runs as an s6 service through the hermes entry point"

((fails == 0))
