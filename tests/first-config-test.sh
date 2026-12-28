#!/usr/bin/env bash
# tests/first-config-test.sh: woow-provision --pre-start and cont-init.d/05-woow-first-config without an
# image (r19 F6). The real script runs against a fake `hermes`, a fake installer lock and a fake
# fix-model-routes.py; only its paths are rewritten (each rewrite must match exactly once, so a moved
# line fails here instead of testing nothing). image-ci (tests/image-test.sh F6) runs the real race.
#
# The fake `config get` always prints upstream's "install out of sync" warning on stderr first, as
# the 0.23.6 image does: folding stderr into the value made every default look set on the HA add-on.
#
# Needs bash and coreutils only.
set -uo pipefail
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
PROV=$REPO/container/rootfs/usr/local/bin/woow-provision
HOOK=$REPO/container/rootfs/etc/cont-init.d/05-woow-first-config
T=$(mktemp -d "${TMPDIR:-/tmp}/hermes-first-config-test.XXXXXX")
trap 'rm -rf "$T"' EXIT
npass=0 nfail=0
pass() { printf 'PASS %s\n' "$*"; npass=$((npass + 1)); }
fail() { printf 'FAIL %s\n' "$*"; nfail=$((nfail + 1)); }
check() { if "${@:2}"; then pass "$1"; else fail "$1"; fi; }

# ---- static: where and in which order --------------------------------------------------------------
check "the hook is a cont-init.d script (s6 runs every one before the dashboard service and the CMD)" test -f "$HOOK"
# shellcheck disable=SC2012
last=$(ls "$REPO/container/rootfs/etc/cont-init.d" | LC_ALL=C sort | tail -1)
check "the hook runs after the other boot hooks (stage2 01-, 020-, 03-, 04-: remap, .env, origin final)" test "$last" = 05-woow-first-config
check "the hook calls woow-provision --pre-start" grep -qx 'if /usr/local/bin/woow-provision --pre-start; then' "$HOOK"
hook_never_fails() { ! grep -nE 'exit +[1-9]|set -e' "$HOOK" && test "$(grep -v '^#' "$HOOK" | grep -c 'exit 0')" = 2; }
check "the hook never exits non-zero (S6_BEHAVIOUR_IF_STAGE2_FAILS=2 would stop the container)" hook_never_fails
check "the image makes the hook executable" grep -q '/etc/cont-init.d/05-woow-first-config' "$REPO/container/Containerfile"
check "hermes-provision.service still runs woow-provision after the start (the fallback)" \
  grep -qx 'ExecStart=/usr/bin/podman exec hermes-agent /usr/local/bin/woow-provision --wait 900' "$REPO/systemd/hermes-provision.service"
lock_line=$(grep -n 'with installer_lock' "$PROV" | head -1 | cut -d: -f1)
write_line=$(grep -n 'tools enable' "$PROV" | grep -v '^[0-9]*:#' | head -1 | cut -d: -f1)
check "--pre-start waits for the installer lock before the first write (lock line $lock_line, write line $write_line)" \
  test -n "$lock_line" -a -n "$write_line" -a "${lock_line:-0}" -lt "${write_line:-0}"

# ---- the real script on fakes ----------------------------------------------------------------------
mkdir -p "$T/bin"
cat >"$T/bin/hermes" <<'EOF'
#!/usr/bin/env bash
printf 'hermes %s\n' "$*" >>"$FAKE/calls"
case "$1 $2" in
  "tools enable") [[ ${FAIL_TOOLS:-} == 1 ]] && exit 1; exit 0 ;;
  "plugins enable") exit 0 ;;
  "config get")
    printf '\342\232\240 install out of sync (pnpm: not installed or outdated) - synthetic\n' >&2
    if grep -q "^$3=" "$FAKE/values" 2>/dev/null; then sed -n "s/^$3=//p" "$FAKE/values"; exit 0; fi
    printf 'Config key not set: %s\n' "$3" >&2; exit 1 ;;
  "config set") printf '%s=%s\n' "$3" "$4" >>"$FAKE/values"; exit 0 ;;
esac
exit 9
EOF
cat >"$T/bin/python3" <<'EOF'
#!/usr/bin/env bash
printf 'lock %s\n' "${*: -1}" >>"$FAKE/calls"
exit "${LOCK_RC:-0}"
EOF
cat >"$T/bin/fixroutes" <<'EOF'
#!/usr/bin/env bash
printf 'routes %s\n' "$1" >>"$FAKE/calls"
EOF
printf '#!/bin/sh\nexit 0\n' >"$T/bin/curl"
chmod +x "$T/bin/"*

sub() { # sub <file> <from> <to>: exactly one occurrence
  local n
  n=$(grep -cF -- "$2" "$1")
  if [[ $n != 1 ]]; then echo "rewrite '$2' matched $n lines" >&2; return 1; fi
  F="$1" A="$2" B="$3" python3 -c 'import os; p=os.environ["F"]; t=open(p).read(); open(p,"w").write(t.replace(os.environ["A"], os.environ["B"]))'
}
cp "$PROV" "$T/woow-provision"
ok=1
# shellcheck disable=SC2016 # the literal lines of woow-provision, not expansions
{
sub "$T/woow-provision" 'DATA=/opt/data' 'DATA=$FAKE/data' || ok=0
sub "$T/woow-provision" 'hermes_cli() { /opt/hermes/.venv/bin/hermes "$@"; }' "hermes_cli() { $T/bin/hermes \"\$@\"; }" || ok=0
sub "$T/woow-provision" '  /opt/hermes/.venv/bin/python3 -c ' "  $T/bin/python3 -c " || ok=0
sub "$T/woow-provision" 'python3 /opt/woow/fix-model-routes.py "$CFG"' "$T/bin/fixroutes \"\$CFG\"" || ok=0
sub "$T/woow-provision" 'if [[ $(id -u) -eq 0 ]]; then exec /command/s6-setuidgid hermes "$0" "$@"; fi' ': no privilege drop in the test' || ok=0
}
cp "$HOOK" "$T/hook"
sub "$T/hook" 'if /usr/local/bin/woow-provision --pre-start; then' "if $T/woow-provision --pre-start; then" || ok=0
check "the test's path rewrites each matched exactly once" test "$ok" = 1
chmod +x "$T/woow-provision"
export PATH="$T/bin:$PATH"

fresh() { # fresh <name>: a new data dir with a seeded config.yaml, as stage2 leaves it
  export FAKE=$T/$1
  mkdir -p "$FAKE/data"
  printf 'model: {}\n' >"$FAKE/data/config.yaml"
  : >"$FAKE/calls"
}
writes() { grep -E '^hermes (tools enable|plugins enable|config set)' "$FAKE/calls"; }
val() { sed -n "s/^$1=//p" "$FAKE/values" 2>/dev/null; }

# 1. first start
fresh first
"$T/woow-provision" --pre-start >"$FAKE/out" 2>"$FAKE/err"; rc=$?
check "first start: --pre-start exits 0" test "$rc" = 0
check "first start: the installer lock is waited for (180 s) before anything else" test "$(head -1 "$FAKE/calls")" = 'lock 180'
expected='hermes tools enable video
hermes tools enable context_engine
hermes plugins enable disk-cleanup
hermes plugins enable security-guidance'
check "first start: the same tools and plugins as before, in order" test "$(grep -E '^hermes (tools|plugins) enable' "$FAKE/calls")" = "$expected"
check "first start: the stamp is written" test -f "$FAKE/data/.woow-policy-v1"
check "first start: model routes are fixed before the services" grep -qx "routes $FAKE/data/config.yaml" "$FAKE/calls"
check "first start: the stderr warning does not hide a missing key: webhook enabled" test "$(val platforms.webhook.enabled)" = true
check "first start: ... webhook port" test "$(val platforms.webhook.extra.port)" = 8644
check "first start: ... web.search_backend" test "$(val web.search_backend)" = ddgs
check "first start: ... web.extract_backend" test "$(val web.extract_backend)" = parallel
check "first start: the log names the pre-start" grep -q '^woow-provision --pre-start: tools and plugins enabled$' "$FAKE/out"

# 2. the service after that start writes nothing
: >"$FAKE/calls"
"$T/woow-provision" --wait 5 >"$FAKE/out2" 2>&1; rc=$?
check "after a pre-start the service exits 0" test "$rc" = 0
check "after a pre-start the service writes nothing (no tools/plugins enable, no config set)" test -z "$(writes)"
no_lock() { ! grep -q '^lock' "$FAKE/calls"; }
check "after a pre-start the service does not take the installer lock" no_lock

# 3. a later start: the hook does nothing at all
: >"$FAKE/calls"
bash "$T/hook" >"$FAKE/out3" 2>&1; rc=$?
check "later start: the hook exits 0" test "$rc" = 0
check "later start: no hermes call, no lock, no route fix (the Dashboard does not wait)" test ! -s "$FAKE/calls"

# 4. a value already set is kept
fresh kept
printf 'web.search_backend=searxng\nplatforms.webhook.enabled=false\n' >"$FAKE/values"
"$T/woow-provision" --pre-start >/dev/null 2>&1
check "an existing web.search_backend is kept" test "$(val web.search_backend)" = searxng
check "an existing platforms.webhook.enabled=false is kept" test "$(val platforms.webhook.enabled)" = false
check "... and only the missing keys are set" test "$(grep -c '^hermes config set' "$FAKE/calls")" = 2

# 5. a default plugin install still holding the lock: nothing is written, the service does it later
fresh busy
LOCK_RC=1 bash "$T/hook" >"$FAKE/out" 2>"$FAKE/err"; rc=$?
check "lock still held: the hook exits 0 (the container keeps booting)" test "$rc" = 0
check "lock still held: nothing is written" test -z "$(writes)"
check "lock still held: no stamp, so the service does the step after the start" test ! -e "$FAKE/data/.woow-policy-v1"
check "lock still held: the reason is logged" grep -q 'still holds the installer lock' "$FAKE/err"
check "lock still held: the fallback is logged" grep -q 'hermes-provision.service writes it after the start' "$FAKE/err"
: >"$FAKE/calls"
"$T/woow-provision" --wait 5 >/dev/null 2>&1; rc=$?
check "lock still held: the service then enables tools/plugins and writes the stamp" \
  test "$rc" = 0 -a -f "$FAKE/data/.woow-policy-v1" -a "$(grep -c '^hermes tools enable' "$FAKE/calls")" = 2

# 6. a failing tools enable: no stamp, hook exits 0
fresh toolfail
FAIL_TOOLS=1 bash "$T/hook" >/dev/null 2>&1; rc=$?
check "tools enable fails: the hook exits 0" test "$rc" = 0
check "tools enable fails: no stamp (retried by the service and the next start)" test ! -e "$FAKE/data/.woow-policy-v1"
check "tools enable fails: no defaults written after the failure" test -z "$(grep '^hermes config set' "$FAKE/calls")"

# 7. no config.yaml yet: nothing at all
fresh nocfg
rm "$FAKE/data/config.yaml"
bash "$T/hook" >/dev/null 2>&1; rc=$?
check "no config.yaml: the hook exits 0 and nothing runs" test "$rc" = 0 -a ! -s "$FAKE/calls"

printf '\n%d passed, %d failed\n' "$npass" "$nfail"
((nfail == 0))
