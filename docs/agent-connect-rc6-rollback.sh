#!/bin/sh
# PENDING - NOT FINAL, NOT YET EXERCISED ON A PODMAN HOST. Operator rollback after
# docs/agent-connect-rc6-update.sh: rc6 (runtime r5) back to the commit that recipe recorded.
# Finalize only after rc.6 is tagged: set `current` to the tag's full commit and exercise this
# recipe in image CI and on a Podman test host.
# Order matters: the rc6 controller stops the r5 daemon; older controllers never touch r5.
# The retained runtime of the previous commit must still exist; it is never re-downloaded here.
# Restart/re-enable stays with the operator (resume only if previously running).
set -eu
umask 077
: "${HERMES_HOME:?set the existing profile HERMES_HOME}"
: "${AGENT_CONNECT_RC6_STAGE:?set the private staging directory printed by agent-connect-rc6-update.sh}"
current=1afcf35486ee3fa52900e200043f1eb20be6a5cf
plugin=$HERMES_HOME/plugins/hermes-paseo
stage=$AGENT_CONNECT_RC6_STAGE
test "$(id -u)" != 0
test ! -L "$HERMES_HOME"
test "$(stat -c %u "$HERMES_HOME")" = "$(id -u)"
test ! -L "$plugin"
case "$stage" in
    "$HERMES_HOME"/.agent-connect-rc6-prepare.*) ;;
    *) echo 'STAGE_OUTSIDE_PROFILE: use the staging directory the rc6 recipe printed' >&2; exit 1 ;;
esac
test -d "$stage" && test ! -L "$stage"
test "$(cat "$stage/checkpoint")" = complete
previous=$(cat "$stage/previous-commit")
printf '%s\n' "$previous" | grep -Eqx '[0-9a-f]{40}'
cd "$plugin"
test -z "$(git status --porcelain --untracked-files=no)"
test "$(git rev-parse HEAD)" = "$current"
git merge-base --is-ancestor "$previous" "$current"
# The previous commit's own runtime pair names the retained release it will start.
prev_version=$(git show "$previous:runtime/package.json" | node -e 'let b="";process.stdin.on("data",d=>b+=d).on("end",()=>process.stdout.write(JSON.parse(b).version))')
prev_lock=$(git show "$previous:runtime/package-lock.json" | sha256sum | cut -c1-64)
prev_revision=$prev_version-$(printf '%s' "$prev_lock" | cut -c1-12)
runtime_root=$(node --input-type=module -e 'import {pathToFileURL} from "node:url"; const m=await import(pathToFileURL(process.argv[1])); process.stdout.write(m.locations().runtimeDir)' "$plugin/src/state.mjs")
receipt=$runtime_root/releases/$prev_revision/.hermes-paseo-runtime.json
test ! -L "$runtime_root/releases/$prev_revision"
node -e 'const r=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(r.revision===process.argv[2]&&r.lockSha256===process.argv[3]?0:1)' "$receipt" "$prev_revision" "$prev_lock" || {
    echo "RETAINED_RUNTIME_MISSING: $prev_revision is not retained; keep rc6 and restore from the cold backup instead" >&2; exit 1;
}
printf 'rollback-status\n' >"$stage/rollback-checkpoint"
printf '{}\n' | node ./bin/control.mjs status >"$stage/rollback-before.json"
if node -e 'const s=JSON.parse(require("fs").readFileSync(process.argv[1]));process.exit(s.daemon.running===true?0:1)' "$stage/rollback-before.json"; then
    printf 'rollback-stop-r5\n' >"$stage/rollback-checkpoint"
    # rc6 controller (current checkout) stops its own r5 daemon.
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
echo "Source rolled back to $previous; retained runtime $prev_revision is present. r5 stays on disk."
echo 'Reload Dashboard. Start only if previously running (rc5 controller, retained runtime): printf "{}\n" | node bin/control.mjs start'
