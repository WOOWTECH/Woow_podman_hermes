#!/usr/bin/env bash
# Real install, upgrade, lock, manifest and rollback in a disposable HOME. No host services.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")/.." && pwd -P)
work=$(mktemp -d "${TMPDIR:-/tmp}/hermes-pointer.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
pkg="$work/new checkout"
mkdir -p "$pkg"/{config,scripts/lib,tests,systemd} "$work/bin"
cp "$src"/scripts/{install,upgrade,common,hermes-helpers,render-args}.sh "$pkg/scripts/"
cp "$src/config/hermes.env.example" "$pkg/config/"
cp "$src/systemd/hermes-provision.service" "$pkg/systemd/"
cp -r "$src/quadlet" "$pkg/"
cp "$src/scripts/lib/quadlet-lib.sh" "$pkg/scripts/lib/"
# Stub host interactions only in the disposable copy.
cat >>"$pkg/scripts/lib/quadlet-lib.sh" <<'LIB'

ql_preflight() { :; }
ql_enable_linger() { :; }
ql_check_container_collision() { :; }
ql_check_unit_shadow() { :; }
ql_dryrun() { :; }
ql_pull_images() { :; }
ql_secret_ensure() { :; }
ql_apply_units() { : >"$HOME/applied"; }
ql_wait_container_healthy() {
  : >"$HOME/health"
  [[ $FAIL != health || -f $HOME/restarted ]]
}
ql_wait_http() { : >"$HOME/readiness"; [[ $FAIL != readiness ]]; }
LIB
printf '\nhermes_check_memory() { :; }\n' >>"$pkg/scripts/hermes-helpers.sh"

cat >"$work/bin/double" <<'MOCK'
#!/usr/bin/env bash
set -eu
ptr=$HOME/.config/hermes/package-dir
case ${0##*/} in
  podman|build-image.sh|ss) exit 0 ;;
  systemctl)
    case $2 in
      show) echo active ;;
      daemon-reload) : >"$HOME/reloaded"; [[ $FAIL != reload ]] ;;
      restart) : >"$HOME/restarted" ;;
    esac ;;
  mktemp)
    if [[ ${!#} == "$ptr."* ]]; then
      case $FAIL in
        stage) : >"$HOME/stage-failed"; exit 1 ;;
        write)
          # A directory behind the temporary name makes printf's redirection fail.
          tmp=$(/usr/bin/mktemp "$@")
          ln -sf -- "$HOME" "$tmp"
          : >"$HOME/write-failed"
          echo "$tmp"
          exit 0 ;;
      esac
    fi
    exec /usr/bin/mktemp "$@" ;;
  mv)
    if [[ ${!#} == "$ptr" ]]; then
      case $ACTION in
        review) [[ -f ${ptr%/*}/hermes.env ]] || touch "$HOME/early" ;;
        files) [[ -f $HOME/reloaded ]] || touch "$HOME/early" ;;
        no-smoke) [[ -f $HOME/readiness ]] || touch "$HOME/early" ;;
        *) [[ -f $HOME/smoked ]] || touch "$HOME/early" ;;
      esac
      : >"$HOME/publish"
      [[ $FAIL != rename ]] || exit 1
    fi
    exec /bin/mv "$@" ;;
  smoke.sh)
    if [[ ${1-} == --quick ]]; then
      [[ -f $HOME/restarted && $(head -n1 "$UNIT") == previous ]]
      : >"$HOME/restored"
    else
      [[ -f $HOME/applied && $(head -n1 "$UNIT") != previous && ! -f $HOME/smoked ]]
      if [[ -f $ptr ]] && cmp -s "$ptr" - <<<"$PKG"; then touch "$HOME/early"; fi
      : >"$HOME/smoked"
      [[ $FAIL != smoke ]]
    fi ;;
  *) exit 97 ;;
esac
MOCK
chmod +x "$work/bin/double"
for cmd in podman systemctl loginctl systemd-run curl ss mv mktemp; do ln -s double "$work/bin/$cmd"; done
ln -s "$work/bin/double" "$pkg/tests/smoke.sh"
ln -s "$work/bin/double" "$pkg/scripts/build-image.sh"

check() (
  set -e
  local action=$1 initial=$2 fault=$3 rc=0
  local home=$work/$1-$2-$3
  local ptr=$home/.config/hermes/package-dir state=$home/.local/state/woow-quadlet/hermes
  local unit=$home/.config/containers/systemd/hermes-agent.container
  mkdir -p "${ptr%/*}" "${unit%/*}" "$state"
  printf '/old checkout' >"$home/old" # Preserve even a missing final newline.
  case $initial in
    previous) cp "$home/old" "$ptr" ;;
    directory) mkdir "$ptr" ;;
  esac
  # A 1.x unit: upgrade.sh reads the installed version from Image= (an unreadable one counts as 0.x -> 1.x,
  # which is not rolled back automatically and refuses --no-backup; tests/upgrade-cross-line.sh covers that).
  printf 'previous\nImage=localhost/woow-hermes-agent:v1.1.2-woow0\n' >"$unit"
  sha256sum "$unit" >"$state/manifest"
  cp "$state/manifest" "$home/before"
  local -a args=(install.sh --no-llm --no-build)
  if [[ $action != review ]]; then
    install -m 600 "$pkg/config/hermes.env.example" "${ptr%/*}/hermes.env"
  fi
  case $action in
    upgrade) args=(upgrade.sh --no-backup --no-llm) ;;
    no-smoke) args+=(--no-smoke) ;;
    files) args+=(--no-start) ;;
    dry) args+=(--dry-run) ;;
  esac
  env -i HOME="$home" PATH="$work/bin:/usr/bin:/bin" TMPDIR="$home" UNIT="$unit" \
    FAIL="$fault" ACTION="$action" PKG="$pkg" "$pkg/scripts/${args[0]}" "${args[@]:1}" \
    >"$home/output" 2>&1 || rc=$?
  if [[ $action == upgrade && -e $home/restored && -f $ptr ]] && cmp -s "$ptr" - <<<"$pkg"; then
    echo "  restored old unit but kept new checkout ($initial, $fault)"
  fi
  [[ ! -e $state/lock.d ]]
  if [[ $fault == none ]]; then
    [[ $rc == 0 ]]
  else
    [[ $rc != 0 ]]
    case $fault in
      health) [[ -f $home/health && ! -f $home/smoked ]] ;;
      readiness) [[ -f $home/readiness && ! -f $home/smoked ]] ;;
      smoke) [[ -f $home/smoked ]] ;;
      reload) [[ -f $home/reloaded ]] ;;
      stage|write) [[ -f $home/$fault-failed && -f $home/smoked && ! -f $home/publish ]] ;;
      rename|invalid) [[ -f $home/publish && -f $home/smoked ]] ;;
    esac
    if [[ $action == upgrade ]]; then
      [[ $rc == 1 && -f $home/restored ]]
      cmp -s "$state/manifest" "$home/before"
      sha256sum -c --status "$state/manifest"
    fi
  fi
  if [[ $fault == none && $action != dry ]]; then
    [[ -f $ptr && $(stat -c %a "$ptr") == 600 ]]
    cmp -s "$ptr" - <<<"$pkg"
    [[ $(stat -c %a "${ptr%/*}/hermes-extra.env") == 600 ]]
    case $action in
      review) [[ ! -f $home/applied && -f ${ptr%/*}/hermes.env ]] ;;
      files) [[ -f $home/reloaded && ! -f $home/applied ]] ;;
      no-smoke) [[ -f $home/readiness && ! -f $home/smoked ]] ;;
      *) [[ -f $home/smoked && ! -f $home/restarted ]] ;;
    esac
  else
    case $initial in
      previous) cmp -s "$ptr" "$home/old" ;;
      absent) [[ ! -e $ptr && ! -L $ptr ]] ;;
      directory) [[ -d $ptr && -z $(ls -A "$ptr") ]] ;;
    esac
  fi
  [[ ! -e $home/early ]]
  if compgen -G "$ptr.*" >/dev/null; then exit 1; fi
)

failed=0
run() {
  local status
  set +e
  check "$@"
  status=$?
  set -e
  if ((status)); then
    echo "FAIL $*"
    failed=$((failed+1))
  else
    echo "PASS $*"
  fi
}
run review absent none
for start in previous absent; do
  run dry "$start" none
  run files "$start" reload
  run files "$start" none
  run no-smoke "$start" health
  run no-smoke "$start" none
  run install "$start" smoke
  run install "$start" none
  for fault in health readiness smoke stage write rename none; do run upgrade "$start" "$fault"; done
done
run upgrade directory invalid
echo "package-dir: $failed failed"
((failed == 0))
