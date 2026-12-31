#!/usr/bin/env bash
# The Agent Connect update/rollback recipes on a shallow plugin checkout (no image, no network).
#
# `hermes plugins install --ref <commit>` leaves a depth-1 checkout. When the clone's branch tip already
# is the update target, that tip is a shallow boundary without parents: `git fetch origin <target>` adds
# nothing and `git merge-base --is-ancestor <installed> <target>` is false, so the recipe used to stop
# with exit 1 and no message (r52 rehearsal, 2026-12-31). This test builds that exact checkout from a
# local file:// origin and runs the real recipes (`sh -eu < recipe`, as the docs do) with only the
# commit pin and the two runtime manifest hashes re-pointed at the fixture. Everything after the git
# checks needs the image (baked host files), so a run that gets past them stops at HOST_PAIR_MISMATCH
# (update) or at the retained-runtime check (rollback): that is the expected "git steps passed" exit.
#
#   tests/agent-connect-recipe-shallow.sh              # the recipes in this checkout
#   RECIPE_DIR=<dir> tests/agent-connect-recipe-shallow.sh   # other copies (e.g. the unfixed ones)
# check() evaluates its condition string after the run, so the single quotes and the variables it
# reads (rc, out, stage, files_before) are intentional.
# shellcheck disable=SC2016,SC2034
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")/.." && pwd -P)
recipes=${RECIPE_DIR:-$src/docs}
work=$(mktemp -d "${TMPDIR:-/tmp}/hermes-recipe-shallow.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
export HOME=$work/git-home GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0 LC_ALL=C
mkdir -p "$HOME"
git config --global user.name fixture
git config --global user.email fixture@example.invalid
git config --global init.defaultBranch main
git config --global advice.detachedHead false
git config --global protocol.file.allow always

failures=0
pass() { printf 'ok   %s\n' "$1"; }
fail() { printf 'FAIL %s\n' "$1"; failures=$((failures + 1)); }
check() { if eval "$2"; then pass "$1"; else fail "$1"; fi; }

# --- fixture plugin origin: c1 -> c2 (installed) -> c3 -> c4 (target = main tip); side branch off c1.
origin=$work/origin
git init -q "$origin"
commit() { # commit <message>: a tree shaped like the plugin (manifests, host files, controller)
    mkdir -p "$origin/runtime" "$origin/host" "$origin/bin" "$origin/src"
    printf '{"name":"fixture","version":"%s"}\n' "$1" >"$origin/runtime/package.json"
    printf '{"lockfileVersion":3,"fixture":"%s"}\n' "$1" >"$origin/runtime/package-lock.json"
    for f in dashboard_control.py profile_lifecycle.py resource_limits.py hermes; do
        printf '# fixture %s %s\n' "$f" "$1" >"$origin/host/$f"
    done
    printf 'process.exit(9)\n' >"$origin/bin/control.mjs"
    git -C "$origin" add -A
    git -C "$origin" commit -q -m "$1"
    git -C "$origin" rev-parse HEAD
}
c1=$(commit c1); installed=$(commit c2); commit c3 >/dev/null; target=$(commit c4)
git -C "$origin" checkout -q -b side "$c1"
diverged=$(commit side1)
git -C "$origin" checkout -q main
url=file://$origin

# shallow_install <home> <commit>: what `hermes plugins install --ref <commit>` leaves behind.
shallow_install() {
    local plugin=$1/plugins/hermes-paseo
    mkdir -p "$1/plugins"
    git clone -q --depth 1 "$url" "$plugin"
    git -C "$plugin" fetch -q --depth 1 origin "$2"
    git -C "$plugin" checkout -q --detach "$2"
}

# recipe_copy <name> <pin>: the real recipe with its pin and manifest hashes pointed at the fixture.
recipe_copy() {
    local out=$work/$1 pin=$2 pkg lock
    pkg=$(git -C "$origin" show "$pin:runtime/package.json" | sha256sum | cut -c1-64)
    lock=$(git -C "$origin" show "$pin:runtime/package-lock.json" | sha256sum | cut -c1-64)
    sed -e "s/^target=[0-9a-f]\{40\}$/target=$pin/" \
        -e "s/'[0-9a-f]\{64\}  runtime\/package.json'/'$pkg  runtime\/package.json'/" \
        -e "s/'[0-9a-f]\{64\}  runtime\/package-lock.json'/'$lock  runtime\/package-lock.json'/" \
        "$recipes/$1" >"$out"
    grep -q "^target=$pin\$" "$out" || { echo "recipe_copy: $1 has no target= line"; exit 2; }
    printf '%s\n' "$out"
}

# run <home> <recipe> [env...]: run as the docs do; stdout+stderr -> $out, exit -> $rc
run() {
    local h=$1 r=$2; shift 2
    set +e
    out=$( (cd "$h" && env HERMES_HOME="$h" "$@" sh -eu <"$r") 2>&1 )
    rc=$?
    set -e
}

stages() { find "$1" -maxdepth 1 -name ".agent-connect-rc$2-prepare.*" | wc -l; }

# Fixture fidelity: the plain fetch the old recipe did really leaves the target without history.
h=$work/fidelity; shallow_install "$h" "$installed"
p=$h/plugins/hermes-paseo
git -C "$p" fetch -q origin "$target"
check "fixture: depth-1 install is shallow" '[ "$(git -C "$p" rev-parse --is-shallow-repository)" = true ]'
check "fixture: plain fetch leaves the ancestor check false (the r52 failure)" \
    '! git -C "$p" merge-base --is-ancestor "$installed" "$target" 2>/dev/null'

for rcn in 7 5; do
    name=agent-connect-rc$rcn-update.sh
    update=$(recipe_copy "$name" "$target")

    # 1. shallow install, target = branch tip: must deepen, pass the git checks, stop at the host check.
    h=$work/u$rcn-shallow; shallow_install "$h" "$installed"; p=$h/plugins/hermes-paseo
    files_before=$(git -C "$p" ls-files -s | sha256sum)
    run "$h" "$update"
    check "rc$rcn update, shallow: no silent exit (stops at HOST_PAIR_MISMATCH, past the git checks)" \
        '[ "$rc" -ne 0 ] && grep -q HOST_PAIR_MISMATCH <<<"$out"'
    check "rc$rcn update, shallow: says it fetched the full history" 'grep -q "shallow: fetching its full history" <<<"$out"'
    check "rc$rcn update, shallow: checkout no longer shallow" '[ "$(git -C "$p" rev-parse --is-shallow-repository)" = false ]'
    check "rc$rcn update, shallow: HEAD and tracked files unchanged" \
        '[ "$(git -C "$p" rev-parse HEAD)" = "$installed" ] && [ "$(git -C "$p" ls-files -s | sha256sum)" = "$files_before" ] && [ -z "$(git -C "$p" status --porcelain --untracked-files=no)" ]'
    stage=$(find "$h" -maxdepth 1 -name ".agent-connect-rc$rcn-prepare.*" | head -1)
    check "rc$rcn update, shallow: staging records the installed commit" \
        '[ -n "$stage" ] && [ "$(cat "$stage/previous-commit")" = "$installed" ]'

    # 2. full (non-shallow) checkout: unchanged behaviour, same stop point.
    h=$work/u$rcn-full; mkdir -p "$h/plugins"; git clone -q "$url" "$h/plugins/hermes-paseo"
    git -C "$h/plugins/hermes-paseo" checkout -q --detach "$installed"
    run "$h" "$update"
    check "rc$rcn update, full clone: past the git checks" '[ "$rc" -ne 0 ] && grep -q HOST_PAIR_MISMATCH <<<"$out" && ! grep -q "shallow: fetching" <<<"$out"'

    # 3. installed commit not an ancestor: named refusal, nothing staged, HEAD unchanged.
    h=$work/u$rcn-diverged; shallow_install "$h" "$diverged"; p=$h/plugins/hermes-paseo
    run "$h" "$update"
    check "rc$rcn update, not a fast-forward: NOT_A_FAST_FORWARD with both commits" \
        '[ "$rc" -ne 0 ] && grep -q "NOT_A_FAST_FORWARD: installed commit $diverged is not an ancestor" <<<"$out"'
    check "rc$rcn update, not a fast-forward: nothing staged, HEAD unchanged" \
        '[ "$(stages "$h" "$rcn")" = 0 ] && [ "$(git -C "$p" rev-parse HEAD)" = "$diverged" ]'

    # 4. shallow and origin unreachable: named refusal, nothing staged.
    h=$work/u$rcn-offline; shallow_install "$h" "$installed"; p=$h/plugins/hermes-paseo
    git -C "$p" remote set-url origin "file://$work/no-such-origin"
    run "$h" "$update"
    check "rc$rcn update, shallow + origin unreachable: UNSHALLOW_FAILED, nothing staged" \
        '[ "$rc" -ne 0 ] && grep -q UNSHALLOW_FAILED <<<"$out" && [ "$(stages "$h" "$rcn")" = 0 ] && [ "$(git -C "$p" rev-parse HEAD)" = "$installed" ]'
done

# --- rollback: a checkout at the rc7 commit whose recorded previous commit has no local history.
if command -v node >/dev/null; then
    rollback=$work/agent-connect-rc7-rollback.sh
    cp "$recipes/agent-connect-rc7-rollback.sh" "$rollback"
    mkstage() { # mkstage <home> <previous>: the update's staging directory, checkpoint complete
        local s=$1/.agent-connect-rc7-prepare.fixture
        mkdir -p "$s"; printf '%s\n' "$target" >"$s/target-commit"; printf '%s\n' "$2" >"$s/previous-commit"
        printf 'complete\n' >"$s/checkpoint"; printf '%s\n' "$s"
    }
    # 5. shallow at rc7 with the previous commit fetched separately (two unconnected boundaries).
    h=$work/r-shallow; shallow_install "$h" "$target"; p=$h/plugins/hermes-paseo
    git -C "$p" fetch -q --depth 1 origin "$installed"
    check "fixture: rollback checkout cannot see the previous commit as an ancestor" \
        '! git -C "$p" merge-base --is-ancestor "$installed" "$target" 2>/dev/null'
    s=$(mkstage "$h" "$installed")
    run "$h" "$rollback" AGENT_CONNECT_RC7_STAGE="$s"
    check "rc7 rollback, shallow: no silent exit (past the ancestor check, stops at the retained-runtime check)" \
        '[ "$rc" -ne 0 ] && grep -q -E "RETAINED_RUNTIME_MISSING|PREVIOUS_RUNTIME_UNKNOWN" <<<"$out" && grep -q "shallow: fetching its full history" <<<"$out"'
    check "rc7 rollback, shallow: HEAD still rc7, tracked tree clean" \
        '[ "$(git -C "$p" rev-parse HEAD)" = "$target" ] && [ -z "$(git -C "$p" status --porcelain --untracked-files=no)" ] && [ ! -e "$s/rollback-checkpoint" ]'
    # 6. recorded previous commit not an ancestor (full clone): named refusal.
    h=$work/r-diverged; mkdir -p "$h/plugins"; git clone -q "$url" "$h/plugins/hermes-paseo"
    git -C "$h/plugins/hermes-paseo" checkout -q --detach "$target"
    s=$(mkstage "$h" "$diverged")
    run "$h" "$rollback" AGENT_CONNECT_RC7_STAGE="$s"
    check "rc7 rollback, not an ancestor: NOT_AN_ANCESTOR, nothing changed" \
        '[ "$rc" -ne 0 ] && grep -q "NOT_AN_ANCESTOR: recorded previous commit $diverged" <<<"$out" && [ ! -e "$s/rollback-checkpoint" ] && [ "$(git -C "$h/plugins/hermes-paseo" rev-parse HEAD)" = "$target" ]'
    # 7. an update that stopped before `complete` (e.g. at the audit gate): named refusal.
    h=$work/r-incomplete; mkdir -p "$h/plugins"; git clone -q "$url" "$h/plugins/hermes-paseo"
    git -C "$h/plugins/hermes-paseo" checkout -q --detach "$installed"
    s=$(mkstage "$h" "$installed"); printf 'audit\n' >"$s/checkpoint"
    run "$h" "$rollback" AGENT_CONNECT_RC7_STAGE="$s"
    check "rc7 rollback, update stopped at audit: STAGE_NOT_COMPLETE, nothing changed" \
        '[ "$rc" -ne 0 ] && grep -q "STAGE_NOT_COMPLETE: .* stopped at .audit." <<<"$out" && [ ! -e "$s/rollback-checkpoint" ] && [ "$(git -C "$h/plugins/hermes-paseo" rev-parse HEAD)" = "$installed" ]'
else
    echo "skip rollback cases: node is not installed"
fi

if [ "$failures" -ne 0 ]; then
    echo "agent-connect-recipe-shallow: $failures check(s) failed"
    exit 1
fi
echo "agent-connect-recipe-shallow: all checks passed"
