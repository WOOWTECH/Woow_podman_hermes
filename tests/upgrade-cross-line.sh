#!/usr/bin/env bash
# tests/upgrade-cross-line.sh: scripts/upgrade.sh across Hermes major versions (owner decision 2027-01-02).
#
#   tests/upgrade-cross-line.sh [name-filter]
#
# - 0.x -> 1.x, install fails: exit 3, no automatic rollback. The agent is stopped (never restarted), the
#   previous units are back in place, and the message names scripts/restore.sh with the backup taken.
# - 0.x -> 0.x and 1.x -> 1.x failures roll back automatically as before (restart, exit 1).
# - an installed version that cannot be read counts as 0.x -> 1.x (the safe side).
# - --no-backup from 0.x to 1.x is refused with exit 2 before anything runs.
# - a 0.x -> 1.x upgrade that succeeds exits 0 as before.
# - the source version comes from the running agent's image name first, then that image's version
#   label, then the installed unit's Image= line.
#
# podman and systemctl are the doubles in tests/shims (plus a small podman front for the inspect
# templates upgrade.sh reads); every test gets its own HOME, shim state and copy of the repo whose
# install.sh, backup.sh and smoke.sh only record their arguments. No container is created and the real
# user manager is never touched.
#
# Each test runs in its own subshell on purpose:
# shellcheck disable=SC2030,SC2031
# shellcheck source-path=SCRIPTDIR
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
REPO=$(cd "$HERE/.." && pwd -P)
SHIMS=$HERE/shims
FILTER=${1:-}
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/hermes-cross-line.XXXXXX")
trap 'rm -rf "$ROOT"' EXIT
npass=0 nfail=0
FAILED=()

die_t() { printf 'ASSERTION FAILED: %s\n' "$*" >&2; exit 1; }
has() { [[ $1 == *"$2"* ]] || die_t "${3:-output} lacks [$2] in:"$'\n'"$1"; }
hasnt() { [[ $1 != *"$2"* ]] || die_t "${3:-output} must not contain [$2] in:"$'\n'"$1"; }

UNIT_DIR=''
# setup <installed Image= or "-" for none> <target tag or ""> <install: ok|fail>
setup() {
  local src=$1 dst=$2 inst=$3 r=$T/repo f
  mkdir -p "$r"
  (cd "$REPO" && tar --exclude=.git -cf - .) | (cd "$r" && tar -xf -)
  [[ -z $dst ]] || sed -i "s/^HERMES_IMAGE_TAG=.*/HERMES_IMAGE_TAG=$dst/" "$r/scripts/common.sh"
  mkdir -p "$T/backup-1"
  printf '#!/usr/bin/env bash\nprintf "%%s\\n" "scripts/backup.sh $*" >>"%s/recorded"\necho "%s/backup-1"\n' "$T" "$T" >"$r/scripts/backup.sh"
  # install.sh rewrites the unit as a real install would, then succeeds or fails
  cat >"$r/scripts/install.sh" <<EOF
#!/usr/bin/env bash
printf '%s\n' "scripts/install.sh \$*" >>"$T/recorded"
printf '[Container]\nImage=localhost/woow-hermes-agent:NEW\n' >"$UNIT_DIR/hermes-agent.container"
$([[ $inst == ok ]] && echo 'exit 0' || echo 'exit 1')
EOF
  printf '#!/usr/bin/env bash\nprintf "%%s\\n" "tests/smoke.sh $*" >>"%s/recorded"\nexit 0\n' "$T" >"$r/tests/smoke.sh"
  for f in scripts/install.sh scripts/backup.sh tests/smoke.sh; do chmod +x "$r/$f"; done
  mkdir -p "$HOME/.config/hermes" && chmod 700 "$HOME/.config/hermes"
  install -m 600 "$REPO/config/hermes.env.example" "$HOME/.config/hermes/hermes.env"
  mkdir -p "$UNIT_DIR" "$HOME/.local/state/woow-quadlet/hermes"
  if [[ $src == - ]]; then
    printf '[Container]\n' >"$UNIT_DIR/hermes-agent.container"
  else
    printf '[Container]\nImage=%s\n' "$src" >"$UNIT_DIR/hermes-agent.container"
  fi
  cp "$UNIT_DIR/hermes-agent.container" "$T/unit-before"
  printf '%s  %s\n' "$(sha256sum <"$UNIT_DIR/hermes-agent.container" | cut -d' ' -f1)" \
    "$UNIT_DIR/hermes-agent.container" >"$HOME/.local/state/woow-quadlet/hermes/manifest"
}
# podman_front <image name of the running agent> [version label]: answers upgrade.sh's two inspect
# templates as a real host would, everything else goes to the shim.
podman_front() {
  mkdir -p "$T/bin"
  cat >"$T/bin/podman" <<EOF
#!/usr/bin/env bash
case "\$*" in
  'inspect --format {{.Name}} {{.ImageName}} {{.Image}} '*) echo "hermes-agent $1 0123abcd"; echo "hermes-redis docker.io/library/redis:7 4567"; exit 0 ;;
  'image inspect --format {{index .Labels "org.opencontainers.image.version"}} 0123abcd') echo "${2:-}"; exit 0 ;;
esac
exec "$SHIMS/podman" "\$@"
EOF
  chmod +x "$T/bin/podman"
  export PATH="$T/bin:$PATH"
}
recorded() { grep -F "$1" "$T/recorded" || true; }
calls() { grep -F "$1" "$SHIM_STATE/calls" || true; }
up() { # up [args...]: run upgrade.sh, set $out and $rc
  rc=0
  out=$(HERMES_ROLLBACK_PROVISION_WAIT_S=1 SHIM_DEFAULT_HEALTHY=1 "$T/repo/scripts/upgrade.sh" --no-llm "$@" 2>&1) || rc=$?
}

t_0x_to_1x_failure_is_not_rolled_back_and_names_restore() {
  setup localhost/woow-hermes-agent:v0.23.6-woow6 '' fail
  up
  [[ $rc == 3 ]] || die_t "exit $rc, expected 3:"$'\n'"$out"
  has "$out" 'NOT rolled back automatically'
  has "$out" "scripts/restore.sh --archive $T/backup-1 --confirm-restore hermes"
  has "$out" 'Hermes 0.x to v1.1.2-woow1'
  has "$out" 'previous units are back in place (not started)'
  hasnt "$out" 'rolling back to the units'
  has "$(calls 'systemctl --user stop hermes-agent.service')" 'stop hermes-agent.service'
  [[ -z $(calls 'restart') && -z $(calls 'systemctl --user start') ]] || die_t "the agent was started again: $(cat "$SHIM_STATE/calls")"
  [[ -z $(recorded 'tests/smoke.sh --quick') ]] || die_t "a rollback smoke ran"
  cmp -s "$UNIT_DIR/hermes-agent.container" "$T/unit-before" || die_t "the previous unit is not back: $(cat "$UNIT_DIR/hermes-agent.container")"
  grep -qx 'source=0 target=1 cross=1' "$HOME"/.local/share/woow-backups/hermes/upgrade-*/line.txt || die_t "line.txt"
}

t_0x_to_0x_failure_still_rolls_back() {
  setup localhost/woow-hermes-agent:v0.23.6-woow2 v0.23.6-woow6 fail
  up
  [[ $rc == 1 ]] || die_t "exit $rc, expected 1:"$'\n'"$out"
  has "$out" 'rolling back to the units'
  has "$out" 'the previous version is running again'
  hasnt "$out" 'NOT rolled back'
  has "$(calls 'systemctl --user restart hermes-agent.service')" 'restart'
  cmp -s "$UNIT_DIR/hermes-agent.container" "$T/unit-before" || die_t "the previous unit is not back"
}

t_1x_to_1x_failure_still_rolls_back() {
  setup localhost/woow-hermes-agent:v1.1.2-woow0 '' fail
  up --no-backup
  [[ $rc == 1 ]] || die_t "exit $rc, expected 1:"$'\n'"$out"
  has "$out" 'the previous version is running again'
  has "$(calls 'systemctl --user restart hermes-agent.service')" 'restart'
}

t_unknown_source_counts_as_cross_line() {
  setup - '' fail
  up
  [[ $rc == 3 ]] || die_t "exit $rc, expected 3:"$'\n'"$out"
  has "$out" 'Hermes <unknown>.x to v1.1.2-woow1'
  has "$out" 'NOT rolled back'
  [[ -z $(calls 'restart') ]] || die_t "restarted"
}

t_no_backup_across_0x_1x_is_refused_before_any_change() {
  setup localhost/woow-hermes-agent:v0.23.6-woow6 '' ok
  up --no-backup
  [[ $rc == 2 ]] || die_t "exit $rc, expected 2:"$'\n'"$out"
  has "$out" '--no-backup cannot be used for an upgrade from Hermes 0.x to v1.1.2-woow1'
  [[ ! -e $T/recorded ]] || die_t "something ran: $(cat "$T/recorded")"
  cmp -s "$UNIT_DIR/hermes-agent.container" "$T/unit-before" || die_t "the unit changed"
  [[ -z $(calls 'systemctl --user stop') && -z $(calls 'restart') ]] || die_t "systemctl was used"
  local snap
  snap=$(echo "$HOME"/.local/share/woow-backups/hermes/upgrade-*)
  [[ ! -e $snap/units ]] || die_t "a unit snapshot was taken"
  [[ ! -e $HOME/.local/state/woow-quadlet/hermes/lock.d ]] || die_t "the lock was kept"
}

t_no_backup_within_1x_is_still_allowed() {
  setup localhost/woow-hermes-agent:v1.1.2-woow0 '' ok
  up --no-backup
  [[ $rc == 0 ]] || die_t "exit $rc:"$'\n'"$out"
  [[ -z $(recorded scripts/backup.sh) ]] || die_t "backup ran"
}

t_0x_to_1x_success_is_unchanged() {
  setup localhost/woow-hermes-agent:v0.23.6-woow6 '' ok
  up
  [[ $rc == 0 ]] || die_t "exit $rc:"$'\n'"$out"
  has "$out" 'upgrade complete'
  [[ $(head -n1 "$T/recorded") == 'scripts/backup.sh'* ]] || die_t "backup did not run first"
}

t_running_image_name_wins_over_the_unit() {
  setup localhost/woow-hermes-agent:v1.1.2-woow0 '' fail
  podman_front localhost/woow-hermes-agent:v0.23.6-woow6
  up
  [[ $rc == 3 ]] || die_t "exit $rc, expected 3 (the running 0.x image must count):"$'\n'"$out"
}

t_image_label_when_the_name_has_no_version() {
  setup localhost/woow-hermes-agent:v1.1.2-woow0 '' fail
  podman_front localhost/woow-hermes-agent:local v0.23.6-woow6
  up
  [[ $rc == 3 ]] || die_t "exit $rc, expected 3 (the 0.x label must count):"$'\n'"$out"
}

t_help_names_the_exit_codes() {
  setup - '' ok
  local h
  h=$("$T/repo/scripts/upgrade.sh" --help)
  has "$h" '3 failed from 0.x to 1.x, not rolled back: run scripts/restore.sh'
  has "$h" '--no-backup from 0.x to 1.x'
}

run() {
  local t=$1 log rc
  [[ -z $FILTER || $t == *"$FILTER"* ]] || return 0
  log=$ROOT/$t.log
  (
    set -euo pipefail
    T=$ROOT/$t
    mkdir -p "$T/home" "$T/state" "$T/run"
    export HOME=$T/home SHIM_STATE=$T/state XDG_RUNTIME_DIR=$T/run USER=tester TMPDIR=$T
    export PATH="$SHIMS:$PATH" QL_POLL_INTERVAL=0.05 QL_LOG_PREFIX=upgrade
    unset QL_DRY_RUN QL_STATE_ROOT QL_QUADLET_DIR QL_CONFIG_ROOT
    UNIT_DIR=$HOME/.config/containers/systemd
    : >"$SHIM_STATE/calls"
    [[ $(command -v podman) == "$SHIMS/podman" && $(command -v systemctl) == "$SHIMS/systemctl" ]] \
      || die_t "the shims are not first on PATH; refusing to run"
    "$t"
  ) >"$log" 2>&1
  rc=$?
  if ((rc == 0)); then
    npass=$((npass + 1))
    printf 'ok    %s\n' "$t"
  else
    nfail=$((nfail + 1))
    FAILED+=("$t")
    printf 'FAIL  %s\n' "$t"
    tail -n 25 "$log" | sed 's/^/      | /'
  fi
}

for t in $(declare -F | sed -n 's/^declare -f \(t_.*\)$/\1/p'); do run "$t"; done
printf '\n%d passed, %d failed\n' "$npass" "$nfail"
((nfail == 0)) || { printf 'failed: %s\n' "${FAILED[*]}"; exit 1; }
