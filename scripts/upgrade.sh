#!/usr/bin/env bash
# scripts/upgrade.sh: upgrade the Hermes stack to the versions pinned in this checkout, with
# automatic rollback of the units when it fails (not across Hermes 0.x -> 1.x, see below).
#
#   From a separate new checkout, run scripts/upgrade.sh [--no-backup] [--no-llm] [--set KEY=VALUE]... [--rebuild]
#
#   --no-backup        skip the pre-upgrade backup (refused for an upgrade from 0.x to 1.x)
#   --no-llm           passed to install.sh: upgrade without a provider key in hermes.env (the
#                      provider is configured in the dashboard or config.yaml)
#   --set KEY=VALUE    passed to install.sh: store a per-host setting first (repeatable)
#   --rebuild          passed to install.sh: rebuild the image even when the tag exists
#
# Steps: backup (agent volume plus the parity database) -> save the installed units -> build the new
# image tag -> scripts/install.sh -> tests/smoke.sh. On failure the saved units come back, which
# points the agent at the previous image tag; that image is still there because each HERMES_IMAGE_TAG
# builds its own. The agent migrates its SQLite schema forward, so a rollback across a schema change
# also needs scripts/restore.sh with the pre-upgrade archive.
# From Hermes 0.x to 1.x (or when the installed version cannot be read) a failed upgrade is NOT rolled
# back automatically: 1.x has already migrated state.db and config.yaml, and the old image on that data
# is not a supported combination. The agent is stopped, the previous units are put back without being
# started, and the message names the scripts/restore.sh command that returns to the pre-upgrade data.
# Exit codes: 0 upgraded; 1 failed (rolled back, or the rollback failed); 2 refused before any change
# (--no-backup from 0.x to 1.x); 3 failed from 0.x to 1.x, not rolled back: run scripts/restore.sh.
# shellcheck source-path=SCRIPTDIR
set -euo pipefail
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
# shellcheck source=lib/quadlet-lib.sh
. "$REPO/scripts/lib/quadlet-lib.sh"
# shellcheck source=common.sh
. "$REPO/scripts/common.sh"
# shellcheck source=hermes-helpers.sh
. "$REPO/scripts/hermes-helpers.sh"

no_backup=0
install_args=(--no-smoke)
while (($#)); do
  case $1 in
    --no-backup) no_backup=1 ;;
    --no-llm | --rebuild) install_args+=("$1") ;;
    --set) (($# >= 2)) || ql_die "--set needs KEY=VALUE"; install_args+=(--set "$2"); shift ;;
    --set=*) install_args+=(--set "${1#--set=}") ;;
    -h | --help) sed -n '2,23p' "$0"; exit 0 ;;
    *) ql_die "unknown option $1 (see --help)" ;;
  esac
  shift
done
ql_preflight "$PODMAN_MIN"
[[ -f $ENV_FILE ]] || ql_die "$ENV_FILE does not exist: run scripts/install.sh first"
ql_lock "$APP"
snap=$(app_new_backup_dir upgrade)
podman inspect --format '{{.Name}} {{.ImageName}} {{.Image}}' hermes-agent hermes-postgresql hermes-redis >"$snap/images.txt" 2>/dev/null || true

# Hermes major version ("0", "1", ...) of an image reference or tag (v0.23.6-woow6, 1.1.2-woow1,
# localhost/woow-hermes-agent:v1.1.2-woow1, ...@sha256:...); empty when it has none.
_image_line() {
  local ref=${1%%@*} tag
  tag=${ref##*/}
  [[ $tag == *:* ]] && tag=${tag##*:}
  [[ $tag =~ ^v?([0-9]+)\.[0-9]+ ]] && printf '%s' "${BASH_REMATCH[1]}"
  return 0
}
# _source_line: the major version installed now, from (1) the running agent's image name, (2) that
# image's org.opencontainers.image.version label, (3) the installed unit's Image= line; empty if none.
_source_line() {
  local name ref id line label unit
  while read -r name ref id; do
    [[ $name == hermes-agent ]] || continue
    line=$(_image_line "$ref")
    [[ -n $line ]] && { printf '%s' "$line"; return 0; }
    if [[ -n ${id:-} ]]; then
      label=$(podman image inspect --format '{{index .Labels "org.opencontainers.image.version"}}' "$id" 2>/dev/null) || label=''
      line=$(_image_line "$label")
      [[ -n $line ]] && { printf '%s' "$line"; return 0; }
    fi
  done <"$snap/images.txt"
  unit=$(_ql_quadlet_dir)/hermes-agent.container
  [[ -f $unit ]] && _image_line "$(sed -n 's/^Image=//p' "$unit" | tail -n1)"
  return 0
}
# _cross_line <source> <target>: 0 (true) when this upgrade goes from 0.x to 1.x or later, or the
# source cannot be read and the target is 1.x or later (then the safe side: no automatic rollback).
_cross_line() {
  [[ -n $2 ]] && (($2 >= 1)) || return 1
  [[ -z $1 ]] || (($1 == 0))
}
src_line=$(_source_line)
dst_line=$(_image_line "$HERMES_IMAGE_TAG")
cross=0
_cross_line "$src_line" "$dst_line" && cross=1
printf 'source=%s target=%s cross=%s\n' "${src_line:-unknown}" "${dst_line:-unknown}" "$cross" >"$snap/line.txt"
if ((cross)); then
  ql_info "upgrade from Hermes ${src_line:-<unknown>}.x to $HERMES_IMAGE_TAG: a failure is not rolled back automatically (scripts/restore.sh)"
  if ((no_backup)); then
    printf '%s: ERROR: %s\n' "${QL_LOG_PREFIX:-${0##*/}}" "--no-backup cannot be used for an upgrade from Hermes ${src_line:-<unknown>}.x to $HERMES_IMAGE_TAG: a failed upgrade is not rolled back automatically, and scripts/restore.sh needs the pre-upgrade backup. Run without --no-backup. Nothing was changed." >&2
    exit 2
  fi
fi

data=''
if ((no_backup == 0)); then
  data=$("$REPO/scripts/backup.sh") || ql_die "backup failed; nothing was changed"
  ql_info "pre-upgrade backup: $data"
fi
app_snapshot "$snap/units"

if HERMES_UPGRADE_PID=$$ "$REPO/scripts/install.sh" "${install_args[@]}" \
  && "$REPO/tests/smoke.sh" \
  && hermes_publish_package_dir; then
  ql_info "upgrade complete (unit snapshot: $snap)"
  exit 0
fi

if ((cross)); then
  # Owner decision 2027-01-02: no automatic rollback from 0.x to 1.x. Stop the agent so the failed 1.x
  # writes nothing more, put the previous units back WITHOUT starting them (app_snapshot_restore only
  # places files and reloads), and name the restore: scripts/restore.sh stops the agent, re-imports the
  # pre-upgrade data and starts it, which then runs the previous version on the data as it was.
  systemctl --user stop hermes-agent.service || true
  placed='The agent is stopped and the previous units are back in place (not started).'
  app_snapshot_restore "$snap/units" \
    || placed="The agent is stopped. The previous units could NOT be put back (inspect $snap/units); reinstall them with scripts/install.sh from the previous checkout before the restore."
  printf '%s: ERROR: %s\n' "${QL_LOG_PREFIX:-${0##*/}}" "the upgrade from Hermes ${src_line:-<unknown>}.x to $HERMES_IMAGE_TAG failed. Hermes 1.x has already migrated the data (state.db and config.yaml), so it is NOT rolled back automatically: the previous version on that data is not a supported combination.
$placed To return to the previous version with the data as it was before the upgrade, run:
  $REPO/scripts/restore.sh --archive $data --confirm-restore $APP
Anything written after the upgrade started is lost by the restore. Unit snapshot: $snap.
Logs: journalctl --user -u hermes-agent.service" >&2
  exit 3
fi
ql_warn "upgrade failed; rolling back to the units saved in $snap/units"
app_snapshot_restore "$snap/units" || ql_die "rollback failed: no usable snapshot. Inspect $snap and journalctl --user -u hermes-agent.service"
systemctl --user restart hermes-agent.service || true
# The quick smoke checks that hermes-provision.service is active. That oneshot runs again after the
# restart (PartOf=/WantedBy= hermes-agent) and only reaches "active" when woow-provision is done,
# minutes after the agent is healthy on 1.x. Smoking right after the health wait reported a healthy
# rollback as "unhealthy too" (seen in the 1.1.2 upgrade rehearsal). Wait until it is active or failed; the smoke then judges.
# shellcheck disable=SC2317 # called through ql_wait_until
_rollback_provision_settled() {
  case $(systemctl --user show -p ActiveState --value hermes-provision.service 2>/dev/null) in
    active | failed) return 0 ;;
  esac
  return 1
}
if ql_wait_container_healthy hermes-agent 420 \
  && { ql_wait_until "${HERMES_ROLLBACK_PROVISION_WAIT_S:-1020}" "hermes-provision.service after the rollback" _rollback_provision_settled || true; } \
  && "$REPO/tests/smoke.sh" --quick; then
  ql_die "upgrade failed and was rolled back; the previous version is running again"
fi
ql_die "upgrade failed and the rollback is unhealthy too. Restore data with: scripts/restore.sh --archive ${data:-<backup>} --confirm-restore $APP"
