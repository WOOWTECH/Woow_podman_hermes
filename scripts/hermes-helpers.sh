# shellcheck shell=bash
# scripts/hermes-helpers.sh: Hermes-specific helpers, sourced after scripts/common.sh.

# hermes_bytes <value>: 6g / 512m / 1024k / plain bytes -> bytes (for the MemAvailable check)
hermes_bytes() {
  local v=${1,,} n=${1//[!0-9]/}
  case $v in
    *g) printf '%s' $((n * 1024 * 1024 * 1024)) ;;
    *m) printf '%s' $((n * 1024 * 1024)) ;;
    *k) printf '%s' $((n * 1024)) ;;
    *) printf '%s' "$n" ;;
  esac
}

# hermes_check_memory <limit>: warn when the host cannot back the container's memory limit
hermes_check_memory() {
  local want avail
  want=$(hermes_bytes "$1")
  avail=$(awk '/^MemAvailable:/ { print $2 * 1024 }' /proc/meminfo 2>/dev/null || echo 0)
  if ((avail > 0 && avail < want)); then
    ql_warn "MemAvailable is $((avail / 1024 / 1024)) MB but WOOW_HERMES_MEMORY is $1; lower the limit or free memory"
  fi
}

# hermes_check_env <no_llm>: the settings the agent cannot start usefully without. A provider key
# is wanted unless --no-llm: any of the three provider keys hermes.env carries will do.
hermes_check_env() {
  local no_llm=$1 pub base
  pub=$(ql_env_get HERMES_DASHBOARD_PUBLIC_URL '')
  base=$(ql_env_get HERMES_BASE_URL '')
  [[ -n $pub ]] || ql_die "HERMES_DASHBOARD_PUBLIC_URL is empty; MCP OAuth callbacks need the URL the dashboard is opened from"
  ql_assert_match HERMES_DASHBOARD_PUBLIC_URL "$pub" 'https?://[^[:space:]/]+(/.*)?'
  [[ $pub == "$base" ]] || ql_die "HERMES_DASHBOARD_PUBLIC_URL and HERMES_BASE_URL must be the same value"
  ((no_llm == 0)) || return 0
  local k
  for k in MINIMAX_API_KEY OPENROUTER_API_KEY LITELLM_API_KEY; do
    [[ -z $(ql_env_get "$k" '') ]] || return 0
  done
  ql_die "no LLM provider key in $ENV_FILE (MINIMAX_API_KEY, OPENROUTER_API_KEY or LITELLM_API_KEY). Set one, or run with --no-llm (scripts/upgrade.sh passes it on) when the provider is configured in the dashboard or in config.yaml instead"
}

# Prepare the Cockpit settings page's extra env file before starting the agent. It holds the page's
# environment variables and has to exist, because hermes-agent.container reads it with
# EnvironmentFile= and podman does not start a container whose env file is missing. An existing
# extra file is kept as it is (only its mode is set back to 0600). Nothing is written on --dry-run.
hermes_settings_files() {
  local dir=$HOME/.config/$APP
  [[ ${QL_DRY_RUN:-0} == 1 ]] && return 0
  if [[ ! -d $dir ]]; then
    (umask 077 && mkdir -p -- "$dir") || ql_die "cannot create $dir"
  fi
  if [[ -L $EXTRA_ENV_FILE || (-e $EXTRA_ENV_FILE && ! -f $EXTRA_ENV_FILE) ]]; then
    ql_die "$EXTRA_ENV_FILE is not a regular file (a symlink?); remove it and run again"
  elif [[ -f $EXTRA_ENV_FILE ]]; then
    [[ -O $EXTRA_ENV_FILE ]] || ql_die "$EXTRA_ENV_FILE is not owned by $(id -un)"
    chmod 600 -- "$EXTRA_ENV_FILE" || ql_die "cannot chmod 600 $EXTRA_ENV_FILE"
  else
    (umask 077 && printf '%s\n' \
      "# $EXTRA_ENV_FILE (mode 0600): extra environment variables of hermes-agent." \
      '# Written by the Cockpit settings page (scripts/settings.py, field env_vars); read through a second' \
      '# EnvironmentFile= after hermes.env, so a name set here wins over the same name there.' \
      >"$EXTRA_ENV_FILE") || ql_die "cannot create $EXTRA_ENV_FILE"
  fi
}

# Point Cockpit at this checkout's settings.py. Return failures to the caller: upgrade.sh must
# restore its snapshot even when this last step fails. Its if condition disables errexit here.
hermes_publish_package_dir() {
  local file=$HOME/.config/$APP/package-dir tmp
  [[ ${QL_DRY_RUN:-0} == 1 ]] && return 0
  tmp=$(mktemp -- "$file.XXXXXX") || return 1
  ql_cleanup package_dir rm -f -- "$tmp"
  printf '%s\n' "$REPO" >"$tmp" || return 1
  mv -fT -- "$tmp" "$file"
}

# hermes_wait_provision <timeout>: the oneshot provisioning unit must finish (it enables the tools
# and plugins once, fixes the model routes and writes the defaults after the gateway is up)
_hermes_provision_done() {
  [[ $(systemctl --user show -p ActiveState --value hermes-provision.service 2>/dev/null) == active ]]
}
hermes_wait_provision() {
  ql_wait_until "$1" "hermes-provision.service to finish" _hermes_provision_done
}

# hermes_ensure_resources <rendered-dir>: a network or volume oneshot unit that is still "active
# (exited)" although its podman object is gone is restarted, together with the three containers.
# Quadlet's -network/-volume services are RemainAfterExit oneshots: when the objects are removed
# behind systemd's back (`podman system reset`, `podman network rm`, a storage wipe) the unit stays
# active, ql_apply_units only restarts units whose files changed, and the containers then fail with
# "unable to find network with name or ID hermes". A unit that is not active needs nothing: starting
# a container pulls it in and it creates the object.
hermes_ensure_resources() {
  local out=$1 f kind name unit missing=()
  for f in "$out"/*.network "$out"/*.volume; do
    [[ -f $f ]] || continue
    case $f in
      *.network) kind=network name=$(sed -n 's/^NetworkName=//p' "$f") ;;
      *) kind=volume name=$(sed -n 's/^VolumeName=//p' "$f") ;;
    esac
    [[ -n $name ]] || continue
    unit=$(ql_unit_for "$f")
    [[ $(systemctl --user is-active "$unit" 2>/dev/null || true) == active ]] || continue
    podman "$kind" exists "$name" && continue
    if [[ $kind == volume ]]; then
      ql_warn "podman volume $name is gone although $unit is active; it is recreated EMPTY. If it held data, stop now and use scripts/restore.sh"
    else
      ql_warn "podman network $name is gone although $unit is active; recreating it"
    fi
    missing+=("$unit")
  done
  ((${#missing[@]})) || return 0
  if [[ ${QL_DRY_RUN:-0} == 1 ]]; then
    ql_info "[dry-run] would restart ${missing[*]} and the hermes containers"
    return 0
  fi
  ql_mark_changed "$APP" "${missing[@]}" hermes-postgres.service hermes-redis.service hermes-agent.service
}
