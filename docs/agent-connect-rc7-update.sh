#!/bin/sh
# Operator recipe for plugin 0.1.5-rc.7 (runtime 0.11.2-r6-5f7513d7a894).
# Run inside the reviewed image that bakes the rc5 host (rc6 and rc7 host bytes are identical), as its service UID.
# It prepares r6 first, stops the original daemon with the original (rc6/rc5/rc4) controller, fast-forwards the
# existing clean checkout, and leaves restart/re-enable to the operator. r5/r4/r3/r2 stay retained.
# Works from an rc.4, rc.5 or rc.6 checkout (a shallow one included).
# Rollback: docs/agent-connect-rc7-rollback.sh (the rc7 controller stops r6).
# `target` below is the only rc7 commit pin in this repository: the rollback recipe reads it from the
# staging directory and tests/paseo-runtime-image.py reads it from this file. tests/test-rc7-pin.py checks
# it against the v0.1.5-rc.7 tag once published (until then: the reviewed candidate), the four baked host
# files and the r6 manifest hashes.
set -eu
umask 077
: "${HERMES_HOME:?set the existing profile HERMES_HOME}"
# TODO(rc.7-tag): plugin 0.1.5-rc.7 is not tagged yet; this is the reviewed local candidate
# (branch rc7-candidate-r55: ws 8.23.4, runtime r6). Re-key this one line to the tag's commit.
target=50acce81597def9dda2cca1118b75473f649958d
plugin=$HERMES_HOME/plugins/hermes-paseo
test "$(id -u)" != 0
test ! -L "$HERMES_HOME"
test "$(stat -c %u "$HERMES_HOME")" = "$(id -u)"
test ! -L "$plugin"
cd "$plugin"
test -z "$(git status --porcelain --untracked-files=no)"
previous=$(git rev-parse HEAD)
if test "$previous" = "$target"; then
    echo 'Source already matches rc7; use its normal prepare/status controls.'
    exit 0
fi
# `hermes plugins install` leaves a shallow checkout. When the clone's branch tip already is (or is past)
# rc7, that commit is a shallow boundary without parents, the fetch below adds nothing and the ancestor
# check cannot see the installed commit (r52: exit 1 with no message). Fetch the full history first;
# this writes only inside .git (tracked files and HEAD stay as they are).
if test "$(git rev-parse --is-shallow-repository)" = true; then
    echo 'Plugin checkout is shallow: fetching its full history first (only .git changes).'
    GIT_TERMINAL_PROMPT=0 git fetch --unshallow origin "$target" || {
        echo 'UNSHALLOW_FAILED: could not fetch the full plugin history from origin; nothing else was changed' >&2; exit 1;
    }
else
    GIT_TERMINAL_PROMPT=0 git fetch origin "$target" || {
        echo 'FETCH_FAILED: could not fetch the rc7 commit from origin; nothing else was changed' >&2; exit 1;
    }
fi
git merge-base --is-ancestor "$previous" "$target" || {
    echo "NOT_A_FAST_FORWARD: installed commit $previous is not an ancestor of rc7 $target; nothing was changed, keep the installed version" >&2
    exit 1
}
stage=$(mktemp -d "$HERMES_HOME/.agent-connect-rc7-prepare.XXXXXX")
printf 'Private preparation/rollback records: %s\n' "$stage"
printf '%s\n' "$previous" >"$stage/previous-commit"
printf '%s\n' "$target" >"$stage/target-commit"
git archive "$previous" >"$stage/rollback-source.tar"
git archive "$target" | tar -x -C "$stage"
(
    cd "$stage"
    printf '%s\n' \
      '9d619f25c54e32f3af39f8c25e5ec2313de4010376fcd61557fc0bd1803b773c  runtime/package.json' \
      '5f7513d7a894d2acdebbd6086df3ec9087f6ca69588c908af3914002a710ecad  runtime/package-lock.json' \
      | sha256sum -c - >/dev/null
)
for module in dashboard_control.py profile_lifecycle.py resource_limits.py; do
    cmp -s "$stage/host/$module" "/opt/hermes-paseo-dashboard-control/$module" || {
        echo 'HOST_PAIR_MISMATCH: use the reviewed rc5/rc6/rc7 host image before preparing rc7' >&2; exit 1;
    }
done
cmp -s "$stage/host/hermes" /opt/hermes/.venv/bin/hermes || {
    echo 'HOST_PAIR_MISMATCH: use the reviewed rc5/rc6/rc7 host image before preparing rc7' >&2; exit 1;
}
printf 'original-status\n' >"$stage/checkpoint"
printf '{}\n' | node ./bin/control.mjs status >"$stage/before.json"
printf 'prepare\n' >"$stage/checkpoint"
printf '{}\n' | node "$stage/bin/control.mjs" prepare >"$stage/prepare.json"
node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.installed===true?0:1)' "$stage/prepare.json" || {
    echo "PREPARE_FAILED: the staged rc7 controller did not report installed=true ($stage/prepare.json); the old daemon keeps running, nothing was stopped" >&2; exit 1;
}
runtime_root=$(node --input-type=module -e 'import {pathToFileURL} from "node:url"; const m=await import(pathToFileURL(process.argv[1])); process.stdout.write(m.locations().runtimeDir)' "$stage/src/state.mjs")
printf 'audit\n' >"$stage/checkpoint"
# npm audit exits non-zero when it finds anything; the gate below reads its JSON and says so.
audit_rc=0
npm audit --omit=dev --prefix "$runtime_root/releases/0.11.2-r6-5f7513d7a894" --json >"$stage/audit.json" || audit_rc=$?
node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.metadata.vulnerabilities.total===0?0:1)' "$stage/audit.json" || {
    echo "AUDIT_FINDINGS: npm audit (exit $audit_rc) reports findings for 0.11.2-r6-5f7513d7a894, or no readable result ($stage/audit.json); the old daemon keeps running, nothing was stopped" >&2; exit 1;
}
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
echo 'Approved rc7 source prepared and fast-forwarded. Retain the private staging directory and prior runtime releases.'
echo 'Reload Dashboard; resume only if previously running. Paused/disabled choices stay operator-controlled.'
