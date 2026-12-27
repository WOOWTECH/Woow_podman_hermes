#!/usr/bin/env bash
# Exercise the actual default helper with CLI stdout/stderr and exit-code boundaries.
set -euo pipefail
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
eval "$(sed -n '/^set_default() {$/,/^}$/p' "$REPO/container/rootfs/usr/local/bin/woow-provision")"
# shellcheck disable=SC2034 # read by the eval'd set_default
me=woow-provision # the script's log prefix ("woow-provision --pre-start" in cont-init 05-woow-first-config)
hermes_cli() {
  if [[ $2 == get ]]; then
    printf 'install out of sync (synthetic warning)\n' >&2
    case $CASE in
      missing) printf 'Config key not set: %s\n' "$3" >&2; return 1 ;;
      empty) return 0 ;;
      error) printf 'synthetic backend unavailable\n' >&2; return 2 ;;
      *) printf '%s\n' "$CASE" ;;
    esac
  elif [[ $2 == set ]]; then
    printf 'SET %s %s\n' "$3" "$4" >&2
  else
    return 3
  fi
}
nfail=0
for CASE in missing empty manual false 0 error; do
  rc=0
  output=$(set_default approvals.mode smart 2>&1) || rc=$?
  case $CASE in
    missing|empty) [[ $rc == 0 && $output == *'SET approvals.mode smart'* && $output == *'woow-provision: set approvals.mode = smart'* ]] || rc=99 ;;
    error) [[ $rc == 2 && $output != *'SET '* ]] && rc=0 || rc=99 ;;
    *) [[ $rc == 0 && $output != *'SET '* ]] || rc=99 ;;
  esac
  if ((rc == 0)); then printf 'PASS default helper: %s\n' "$CASE"; else printf 'FAIL default helper: %s\n' "$CASE"; nfail=$((nfail + 1)); fi
done
((nfail == 0))
