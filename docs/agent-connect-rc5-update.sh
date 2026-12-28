#!/bin/sh
# Explicit operator recipe. Run inside the reviewed image that bakes the rc5 host, as its service UID.
# It prepares first, updates the existing clean checkout, and leaves restart/re-enable to the operator.
set -eu
umask 077
: "${HERMES_HOME:?set the existing profile HERMES_HOME}"
target=862c154e49e3f43efbfc339aca8b348eb0c3d09e
plugin=$HERMES_HOME/plugins/hermes-paseo
test "$(id -u)" != 0
test ! -L "$HERMES_HOME"
test "$(stat -c %u "$HERMES_HOME")" = "$(id -u)"
test ! -L "$plugin"
cd "$plugin"
test -z "$(git status --porcelain --untracked-files=no)"
previous=$(git rev-parse HEAD)
if test "$previous" = "$target"; then
    echo 'Source already matches rc5; use its normal prepare/status controls.'
    exit 0
fi
GIT_TERMINAL_PROMPT=0 git fetch origin "$target"
git merge-base --is-ancestor "$previous" "$target"
stage=$(mktemp -d "$HERMES_HOME/.agent-connect-rc5-prepare.XXXXXX")
printf 'Private preparation/rollback records: %s\n' "$stage"
printf '%s\n' "$previous" >"$stage/previous-commit"
git archive "$previous" >"$stage/rollback-source.tar"
git archive "$target" | tar -x -C "$stage"
(
    cd "$stage"
    printf '%s\n' \
      '5f91a066446222888afb2754c61a32f62bc2bd3befc4943a97eebdd06e5c6b54  runtime/package.json' \
      '6ed7631fdc1bcceb45c5e58602d223c2c29f981b1a07decbd5f469f614bbd380  runtime/package-lock.json' \
      | sha256sum -c - >/dev/null
)
for module in dashboard_control.py profile_lifecycle.py resource_limits.py; do
    cmp -s "$stage/host/$module" "/opt/hermes-paseo-dashboard-control/$module" || {
        echo 'HOST_PAIR_MISMATCH: use the reviewed rc5 host image before preparing rc5' >&2; exit 1;
    }
done
cmp -s "$stage/host/hermes" /opt/hermes/.venv/bin/hermes || {
    echo 'HOST_PAIR_MISMATCH: use the reviewed rc5 host image before preparing rc5' >&2; exit 1;
}
printf 'original-status\n' >"$stage/checkpoint"
printf '{}\n' | node ./bin/control.mjs status >"$stage/before.json"
printf 'prepare\n' >"$stage/checkpoint"
printf '{}\n' | node "$stage/bin/control.mjs" prepare >"$stage/prepare.json"
node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.installed===true?0:1)' "$stage/prepare.json"
runtime_root=$(node --input-type=module -e 'import {pathToFileURL} from "node:url"; const m=await import(pathToFileURL(process.argv[1])); process.stdout.write(m.locations().runtimeDir)' "$stage/src/state.mjs")
printf 'audit\n' >"$stage/checkpoint"
npm audit --omit=dev --prefix "$runtime_root/releases/0.11.2-r4-6ed7631fdc1b" --json >"$stage/audit.json"
node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.metadata.vulnerabilities.total===0?0:1)' "$stage/audit.json"
# A concurrent source edit or update stops this operation before stopping the daemon.
printf 'recheck-original-source\n' >"$stage/checkpoint"
test "$(git rev-parse HEAD)" = "$previous"
test -z "$(git status --porcelain --untracked-files=no)"
if node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.daemon.running===true?0:1)' "$stage/before.json"; then
    printf 'stop-original\n' >"$stage/checkpoint"
    printf '{}\n' | node ./bin/control.mjs stop >"$stage/stopped.json"
    node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.daemon.running===false?0:1)' "$stage/stopped.json"
fi
printf 'fast-forward\n' >"$stage/checkpoint"
git merge --ff-only "$target"
test "$(git rev-parse HEAD)" = "$target"
printf 'complete\n' >"$stage/checkpoint"
echo 'Approved rc5 source prepared and fast-forwarded. Retain the private staging directory and prior runtime releases.'
echo 'Reload Dashboard; resume only if previously running. Paused/disabled choices stay operator-controlled.'
