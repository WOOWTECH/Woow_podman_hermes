#!/bin/sh
# Operator rollback after docs/agent-connect-rc7-update.sh: rc7 (runtime r6) back to the commit that
# recipe recorded (rc.6, rc.5 or rc.4). Run inside the same container, as its service UID, with
# AGENT_CONNECT_RC7_STAGE set to the private staging directory the update printed. The rc7 commit is read
# from that directory (target-commit); the only rc7 pin lives in the update recipe.
# Order matters: the rc7 controller stops the r6 daemon; older controllers never touch r6.
# The previous commit's retained runtime must still be present and must pass the rc7 plugin's own
# priorRuntimeDirectory() check (known prior lock, receipt revision/lock, managed package name,
# Paseo CLI/server 0.11.2); it is never re-downloaded here.
# Restart/re-enable stays with the operator (resume only if previously running).
set -eu
umask 077
: "${HERMES_HOME:?set the existing profile HERMES_HOME}"
: "${AGENT_CONNECT_RC7_STAGE:?set the private staging directory printed by agent-connect-rc7-update.sh}"
plugin=$HERMES_HOME/plugins/hermes-paseo
stage=$AGENT_CONNECT_RC7_STAGE
test "$(id -u)" != 0
test ! -L "$HERMES_HOME"
test "$(stat -c %u "$HERMES_HOME")" = "$(id -u)"
test ! -L "$plugin"
case "$stage" in
    "$HERMES_HOME"/.agent-connect-rc7-prepare.*) ;;
    *) echo 'STAGE_OUTSIDE_PROFILE: use the staging directory the rc7 recipe printed' >&2; exit 1 ;;
esac
test -d "$stage" && test ! -L "$stage"
test "$(stat -c %u "$stage")" = "$(id -u)"
test "$(cat "$stage/checkpoint")" = complete || {
    echo "STAGE_NOT_COMPLETE: the rc7 update in $stage stopped at '$(cat "$stage/checkpoint")', so rc7 was never installed from it; nothing to roll back" >&2; exit 1;
}
current=$(cat "$stage/target-commit")
previous=$(cat "$stage/previous-commit")
printf '%s\n' "$current" | grep -Eqx '[0-9a-f]{40}'
printf '%s\n' "$previous" | grep -Eqx '[0-9a-f]{40}'
test "$previous" != "$current"
cd "$plugin"
test -z "$(git status --porcelain --untracked-files=no)"
test "$(git rev-parse HEAD)" = "$current"
# A shallow checkout can miss the history between the two commits; fetch it (only .git changes) and
# check again. Any failure stops here with a reason, before anything is stopped or changed.
if ! git merge-base --is-ancestor "$previous" "$current" 2>/dev/null; then
    if test "$(git rev-parse --is-shallow-repository)" = true; then
        echo 'Plugin checkout is shallow: fetching its full history first (only .git changes).'
        GIT_TERMINAL_PROMPT=0 git fetch --unshallow origin "$current" || {
            echo 'UNSHALLOW_FAILED: could not fetch the full plugin history from origin; nothing was changed, keep rc7' >&2; exit 1;
        }
    fi
    git merge-base --is-ancestor "$previous" "$current" || {
        echo "NOT_AN_ANCESTOR: recorded previous commit $previous is not an ancestor of $current; nothing was changed, keep rc7" >&2
        exit 1
    }
fi
# The previous commit's own manifests name the runtime it starts: version + first 12 of the lock hash.
prev_version=$(git show "$previous:runtime/package.json" | node -e 'let b="";process.stdin.on("data",d=>b+=d).on("end",()=>process.stdout.write(JSON.parse(b).version))')
prev_lock=$(git show "$previous:runtime/package-lock.json" | sha256sum | cut -c1-64)
prev_revision=$prev_version-$(printf '%s' "$prev_lock" | cut -c1-12)
# Same check the rc7 plugin uses before it controls an earlier daemon (src/runtime-layout.mjs).
retained=$(node --input-type=module -e '
import {pathToFileURL} from "node:url";
const [layoutFile, stateFile, lock, revision] = process.argv.slice(1);
const layout = await import(pathToFileURL(layoutFile));
const state = await import(pathToFileURL(stateFile));
const release = layout.PRIOR_RELEASES.find(row => row.lockSha256 === lock);
if (!release || release.revision !== revision) process.exit(3);
const root = layout.priorRuntimeDirectory(state.locations(), release.revision);
if (!root) process.exit(4);
process.stdout.write(root);
' "$plugin/src/runtime-layout.mjs" "$plugin/src/state.mjs" "$prev_lock" "$prev_revision") || {
    status=$?
    if test "$status" = 3; then
        echo "PREVIOUS_RUNTIME_UNKNOWN: $prev_revision is not a prior release rc7 can hand over to; keep rc7" >&2
    else
        echo "RETAINED_RUNTIME_MISSING: $prev_revision is not retained intact; keep rc7 and restore from the cold backup instead" >&2
    fi
    exit 1
}
test -n "$retained"
printf '%s\n' "$prev_revision" >"$stage/rollback-retained-revision"
printf 'rollback-status\n' >"$stage/rollback-checkpoint"
printf '{}\n' | node ./bin/control.mjs status >"$stage/rollback-before.json"
if node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.daemon.running===true?0:1)' "$stage/rollback-before.json"; then
    printf 'rollback-stop-r6\n' >"$stage/rollback-checkpoint"
    # rc7 controller (current checkout) stops its own r6 daemon.
    printf '{}\n' | node ./bin/control.mjs stop >"$stage/rollback-stopped.json"
    node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.daemon.running===false?0:1)' "$stage/rollback-stopped.json"
fi
printf 'rollback-source\n' >"$stage/rollback-checkpoint"
test "$(git rev-parse HEAD)" = "$current"
test -z "$(git status --porcelain --untracked-files=no)"
# --keep refuses to discard local changes; the tracked tree was checked clean above.
git reset --keep "$previous"
test "$(git rev-parse HEAD)" = "$previous"
printf 'rollback-complete\n' >"$stage/rollback-checkpoint"
echo "Source rolled back to $previous; retained runtime $prev_revision is present. r6 stays on disk."
printf '%s\n' 'Reload Dashboard before reading status. Start only if previously running (previous controller, retained runtime):' \
    "  printf '{}\\n' | node bin/control.mjs start"
