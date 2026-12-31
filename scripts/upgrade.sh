#!/usr/bin/env bash
# scripts/upgrade.sh: upgrade the Hermes stack to the versions pinned in this checkout, with
# automatic rollback of the units when it fails.
#
#   From a separate new checkout, run scripts/upgrade.sh [--no-backup] [--no-llm] [--set KEY=VALUE]... [--rebuild]
#
#   --no-backup        skip the pre-upgrade backup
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
    -h | --help) sed -n '2,17p' "$0"; exit 0 ;;
    *) ql_die "unknown option $1 (see --help)" ;;
  esac
  shift
done
ql_preflight "$PODMAN_MIN"
[[ -f $ENV_FILE ]] || ql_die "$ENV_FILE does not exist: run scripts/install.sh first"
ql_lock "$APP"
snap=$(app_new_backup_dir upgrade)
data=''
if ((no_backup == 0)); then
  data=$("$REPO/scripts/backup.sh") || ql_die "backup failed; nothing was changed"
  ql_info "pre-upgrade backup: $data"
fi
app_snapshot "$snap/units"
podman inspect --format '{{.Name}} {{.ImageName}} {{.Image}}' hermes-agent hermes-postgresql hermes-redis >"$snap/images.txt" 2>/dev/null || true

if HERMES_UPGRADE_PID=$$ "$REPO/scripts/install.sh" "${install_args[@]}" \
  && "$REPO/tests/smoke.sh" \
  && hermes_publish_package_dir; then
  ql_info "upgrade complete (unit snapshot: $snap)"
  exit 0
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
