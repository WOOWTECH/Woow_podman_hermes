# Changelog

All notable changes to the WoowTech Hermes Agent deployment package.

## [Unreleased]

## [1.1.2-quadlet.1] - draft (local branch, not released)

Proposed package `v1.1.2-quadlet.1` / local image `localhost/woow-hermes-agent:v1.1.2-woow1`.

- **Hermes 1.1.2, phase 1 (base only, old interface kept).** The image is built on
  `nousresearch/hermes-agent:v1.1.2@sha256:9f8dd7b1…` (commit `d8778557`) instead of v0.23.6. The dashboard
  stays the legacy `hermes dashboard` on 9119; the 1.x Webapp is not switched on. Upstream marks that
  dashboard deprecated with no removal version, so check `hermes dashboard --help` and `web/` before every
  later base bump.
- The hermes-agent 1.0.1 Dashboard backport (`upstream-1.0.1-dashboard.*`) is removed: v1.1.2 contains the
  fix. `upstream-contract.py` follows the moved modules (`tools.mcp.auth.flows`, `list_interactive_entries`),
  `scoped-prompt-gc.py` and `container/upstream.json` are re-pinned to the 1.1.2 files, and the build checks
  the 1.x launcher shim line.
- `woow-provision` writes the 1.x defaults once, only where `config.yaml` has no value (stamp
  `.woow-defaults-1x-v1`; `--pre-start` also waits for it): `display.prompt_suggestions: false`,
  `cron.proactive: false`, `goals.max_turns: 20`, `plugins.auto_apply: false` and `dashboard.sessions: legacy`
  (1.1.2 reads an unset value as `gateway`). `config/golden-config.yaml` carries the same values;
  `tests/smoke.sh` A9 warns when sessions is not legacy.
- `scripts/upgrade.sh`: after an automatic rollback it waits (bounded, `HERMES_ROLLBACK_PROVISION_WAIT_S`,
  default 1020 s) until `hermes-provision.service` is active or failed before the quick smoke, so a healthy
  rollback is no longer reported as "unhealthy too". Three new shim tests in `tests/install-flags.sh`.
- **1.x default plugins held (phase 1, owner decision 2027-01-02).** Hermes 1.x installs and enables the
  catalog plugins `google`, `qqbot` and `weixin` on the first start (`hermes-mobile-app-connector` has been
  a default since 0.23.6 and is unchanged). New boot hook `cont-init.d/004-woow-hold-defaults` runs before
  upstream's stage2 (`01-hermes-setup`) and records the three in each home's `_default_plugins_installed`
  (upstream's `write_config_key`, one key; owner and mode kept; a new volume gets `config.yaml` seeded from
  `cli-config.yaml.example` first, as stage2 would), so the default-plugin pass skips them. Not for a home
  that uses the feature (upstream's `left_core_migration.feature_in_use`: a Gemini provider, QQ or WeChat
  credentials), that already has the plugin, or that lists it in `plugins.enabled`: those follow upstream.
  Upstream's only switch (`security.allow_lazy_installs` / `HERMES_DISABLE_LAZY_INSTALLS`) would also stop
  that migration and every lazy dependency install, so it is not used. Installed plugins are not disabled
  (`hermes plugins disable <name>` keeps the data); `WOOW_HOLD_DEFAULT_PLUGINS=off` follows upstream.
  Known gap: a profile created while the container runs still gets them from upstream's post-create pass.
  Tests: `tests/test-hold-defaults.py` (in the candidate image, no network; image CI step `hold_defaults`),
  and `tests/upgrade-image.py` now also checks on the candidate that `plugins.enabled` is exactly the
  member's, the three are recorded but not installed, and no install ledger gained a row. The Containerfile
  checks the hook runs before `01-hermes-setup`. The hook is one file shared with the Home Assistant add-on
  and the k3s chart (sha256 `2457915961e3cbf3677bc9fbf082a7e8ecdf0dd1f7a463d890415a150a58e039`); on an error
  it logs only the exception type, never a line of `config.yaml`.
- **`scripts/upgrade.sh`: no automatic rollback from 0.x to 1.x (owner decision 2027-01-02).** When the
  installed agent is Hermes 0.x (running image name, else its version label, else the unit's `Image=`; an
  unreadable version counts as 0.x) and the target is 1.x, a failed upgrade stops the agent, puts the
  previous units back without starting them, prints
  `scripts/restore.sh --archive <pre-upgrade backup> --confirm-restore hermes` and exits 3. `--no-backup`
  is refused for such an upgrade (exit 2, nothing changed). Failures within 0.x or within 1.x roll back
  automatically as before (exit 1). `--help` lists the exit codes; new `tests/upgrade-cross-line.sh`
  (shims, in `repo-checks.yml`); `tests/install-flags.sh` and `tests/package-dir.sh` give their fixtures a
  1.x unit.
- ddgs pin moves to 9.16.1 (the version the 1.1.2 base ships; primp unchanged), click 8.5.1, lxml 6.2.1.
- **Security: PyAV 18.1.1 -> 19.1.0, so its bundled FFmpeg libraries move from 8.1.3 to 9.1** (same change
  as the HA add-on 0.1.25 draft, `6388f41`). The 1.1.2 base brings PyAV 18.1.1 for local speech-to-text
  (faster-whisper, the `stt` provider `local`, used when no provider is set and Hermes is not signed in to
  Nous); its FFmpeg 8.1.3 has 15 Critical/High vulnerabilities fixed in 9.1 (found by the HA Store upgrade
  check on the same base: CVE-2026-135736 and CVE-2026-135743 Critical, 13 High). Voice messages are decoded
  with it. `container/deps/av.txt` pins the wheel by hash; the ddgs RUN installs it into the venv, removes
  the 18.1.1 copy unpacked in upstream's uv cache (`/opt/hermes/uv-cache`, about 131 MiB) and proves one
  PyAV and one libavcodec are left. 19.1.0, not 19.2.0: the base's uv policy refuses packages younger than
  three days. `container/patches/faster-whisper-av19.py` (vendored byte-for-byte from the add-on) applies
  faster-whisper's merged, unreleased fix #1495 (PyAV 19 dropped `metadata_errors`), and the build decodes
  an Opus sample through `faster_whisper.audio.decode_audio`. New `tests/test-faster-whisper-av19.py`
  (repo-checks) covers the script; `tests/test-deps-pin.py` checks the Containerfile steps. Both go away
  when the Hermes base ships them. The `ffmpeg`/`ffprobe` commands (upstream's static 9.0.1, the same file as in the
  0.23.6 images) are not changed by this.
- Tests: `tests/image-test.sh` B6 accepts upstream 1.x's own `/opt/data/.hermes-uid-remap` marker
  (written by root as `hermes:root 644` by `docker/stage2-hook.sh`) and checks it separately (regular file,
  uid 1000, records 1000) instead of failing the "every file is 1000:1000" check. Image CI builds and tests
  `v1.1.2-woow1`.
- Image CI upgrade rehearsal (`tests/upgrade-image.py`): without the hold above, the Hermes 1.x first start
  installs its new default plugins (google, qqbot, weixin), records them in `_default_plugins_installed` and
  `plugins/.install-metadata.json`, and its plugin admission (`hermes_cli/plugins_admission.py`) rewrites
  `plugins.enabled`/`plugins.disabled` sorted. The member's disabled plugins stay disabled (only the order
  changes), so nothing is restored; verify now compares the ledger by rows (member rows unchanged, new rows
  only for recorded default installs) and the plugin lists by meaning (same disabled set, none of them
  enabled, the member's enable kept, extra enables only recorded defaults). New
  `tests/test-upgrade-image-ledger.py` (no image) runs that verify against synthetic homes: the 1.x change
  passes, a dropped or flipped choice and a rewritten member row fail; the previous verify fails on it.
- Data: the first 1.x start migrates `config.yaml` (56 to 61) and `state.db` (34 to 35); rolling back to
  woow6 across that change needs the pre-upgrade backup `scripts/upgrade.sh` takes (`scripts/restore.sh`), not
  the migrated volume; do not use `--no-backup` for this upgrade.
  Rehearsed on synthetic data with image `v0.23.6-woow2` (upstream 0.23.6 `a6d60eda`, the same core as
  woow6, whose image was no longer available) against `v1.1.2-woow1`. Two start-up steps added after woow2
  that can touch `config.yaml` were not exercised in this rehearsal: the pre-start provisioning
  (`cont-init.d/05-woow-first-config`, `woow-provision --pre-start`, since woow5) and the woow5
  `cont-init.d/03-woow-dotenv` change (removing cleared keys, including OpenRouter's value in the model routes):
  - Units-only rollback (the old image on the migrated volume; what `upgrade.sh` did on failure before the
    0.x -> 1.x change above, and no longer does across 0.x -> 1.x) boots and
    stays healthy; sessions written before and after the upgrade are readable, new writes work, the old
    Dashboard cookie still works, and starting 1.1.2 again afterwards is fine. It is not a return to the
    0.23.6 data, though: `state.db` stays at schema 35 (two new tables, two new `sessions` columns),
    `config.yaml` stays at 61 with the 1.x keys (`dashboard`, `goals`, `voice`), and the default plugins 1.x
    enabled (google, qqbot, weixin; rehearsed before the hold above) stay enabled. Treat it as a way to get the agent back up, not as the
    rollback.
  - The rollback is `scripts/restore.sh --archive <pre-upgrade backup> --confirm-restore hermes`: after it,
    0.23.6 runs on schema 34 / config 56 with the same sessions, settings and plugin lists as before the
    upgrade; anything written under 1.1.2 is gone.

- Agent Connect **rc7** (plugin `0.1.5-rc.7`, local candidate, not tagged): since 2026-12-31 `npm audit`
  lists four high-severity `ws` DoS advisories for 8.23.0, so the rc6 recipe stopped at its audit gate
  (`AUDIT_FINDINGS`) and rc6 could not be installed on an existing profile. The rc6 recipes are replaced by
  `docs/agent-connect-rc7-update.sh` and `docs/agent-connect-rc7-rollback.sh` (runtime
  `0.11.2-r6-5f7513d7a894`, ws 8.23.4; same steps, shallow fix and named refusals; works from rc.4/rc.5/rc.6;
  r5/r4/r3/r2 retained), the guide is `docs/agent-connect-rc7.md`, and the pin check is
  `tests/test-rc7-pin.py` (pending state: the reviewed candidate, `TODO(rc.7-tag)` and the PENDING notice;
  new `--plugin-source <clone>` reads the pinned files from a local plugin clone). Image CI
  (`tests/paseo-runtime-image.py`, `tests/image-test.sh` F6) and the shallow recipe test follow the rc7
  recipe. Host files are unchanged. The candidate commit must be on GitHub (plugin PR) before image CI can
  fetch it.
- Agent Connect recipes (`docs/agent-connect-rc6-update.sh`, `docs/agent-connect-rc5-update.sh`,
  `docs/agent-connect-rc6-rollback.sh`): `hermes plugins install` leaves a shallow (depth-1) plugin
  checkout. When the clone's branch tip already was the target commit, the fetch added no history and the
  fast-forward check failed, so the update stopped with exit 1 and **no message** (r52 rehearsal,
  woow6 + rc.4). The recipes now fetch the full history first when the checkout is shallow (only `.git`
  changes; HEAD and tracked files stay), and every git refusal names its reason before anything is
  staged or stopped: `UNSHALLOW_FAILED`, `FETCH_FAILED`, `NOT_A_FAST_FORWARD` (update) and
  `UNSHALLOW_FAILED`, `NOT_AN_ANCESTOR` (rollback). The two later gates that also exited without a word
  now name themselves too: `PREPARE_FAILED` and `AUDIT_FINDINGS` (update; the old daemon keeps running; `npm audit`
  itself exits non-zero on findings, which used to end the recipe on that line) and
  `STAGE_NOT_COMPLETE` (rollback of an update that never finished). The rc6 pin and runtime hashes are unchanged.
- Tests: `tests/agent-connect-recipe-shallow.sh` runs the real recipes against a local file:// plugin
  origin with exactly that shallow checkout (plus full-clone, diverged and unreachable-origin cases) and
  is a `repo-checks` step.

## [0.23.6-quadlet.5] - 2026-12-29

Follows `v0.23.6-quadlet.4` / `v0.23.6-woow5` (published 2026-12-28); proposes package
`v0.23.6-quadlet.5` and local image `v0.23.6-woow6`. Core 0.23.6 commit, official base digest, the
Agent Connect rc5 host bytes and the rc6 pin stay unchanged. The settings engine 2.0.8 change (#27) was merged
after `v0.23.6-quadlet.4` was published, so it is not in quadlet.4 and ships in this version. Hosts never
rebuild an existing tag, so woow5 hosts move to woow6 with the normal `scripts/upgrade.sh`.

- Settings engine 2.0.8 (byte-identical to Woow_cockpit `app-settings/`, SHA-256 pinned by the tests): after a settings
  change's `try-restart` reports success, the units are watched for 15 seconds; a unit that stops, fails or is
  restarted again and again by systemd in that time (new settings that make the app exit right after it starts)
  now counts as a failed run and is rolled back (2.0.7 could not see it). A run that restarts units therefore takes
  about 15 seconds longer. The settings page no longer lists units this host does not have, or oneshot jobs a
  timer runs, as "waiting for a restart". Requires a Cockpit that binds replays for engine 2.0.8
  (`BOUND_REPLAY_ENGINES`): update Cockpit first.
- Security: applies the upstream hermes-agent 1.0.1 security fix (Dashboard) to the 0.23.6 source.
  `container/patches/upstream-1.0.1-dashboard.diff` is the code part of the upstream change,
  unchanged except for line offsets; `upstream-1.0.1-dashboard.py` (both vendored byte-for-byte from
  the HA add-on 0.1.24 release, see `container/patches/PROVENANCE`) applies it in the image build
  with exact context (no fuzz) and fails the build unless both files match their reviewed source
  hashes before and their pinned hashes after (`--check` runs right after). The two source hashes are
  added to `container/upstream.json`.
- Tests: `tests/patch-anchors.sh` applies the fix to the upstream files at the pinned commit, checks
  that `--check` refuses the unpatched source, that the result verifies and re-runs cleanly, and that a
  changed source is refused without writing either file; `tests/test-upstream-lock.py` checks the
  patch's source pins against `container/upstream.json` and that the Containerfile runs `--check`.
- Image CI builds and tests the candidate as `v0.23.6-woow6`; the upgrade rehearsals still start from
  the published woow2.

## [0.23.6-quadlet.4] - 2026-12-28

Follows `v0.23.6-quadlet.3` / `v0.23.6-woow4` (PR #26, published 2026-12-28); proposes package
`v0.23.6-quadlet.4` and local image `v0.23.6-woow5`. Core 0.23.6 commit, official base digest, the
Agent Connect rc5 host bytes and the rc6 pin stay unchanged. The settings-page change (#25) was merged
after `v0.23.6-quadlet.3` was published, so it is not in woow4 and ships in this version (the settings
entries below). `v0.23.6-quadlet.2` / `v0.23.6-woow3` stay skipped and never published (a first build of
#25 used that image tag on a test host). Hosts never rebuild an existing tag, so woow4 hosts move to
woow5 with the normal `scripts/upgrade.sh`.

- Fix (follow-up to r19 F6, seen on a Podman host in r23): on a volume made before this image, which has
  the tools/plugins stamp `.woow-policy-v1` but lacks some of the four defaults (for example a value
  unset on a woow2 volume, or a compose-era volume adopted by `migrate-legacy.sh`), woow4's
  `hermes-provision.service` set them after the start, 28 and 35 s after the Dashboard answered on the
  test host, with the same whole-file `config.yaml` rewrite F6 moved away from; a plugin a member
  enabled in that window could still be lost. The defaults now have their own stamp,
  `.woow-defaults-v1` (the same name as the Home Assistant add-on 0.1.22), and
  `cont-init.d/05-woow-first-config` (`woow-provision --pre-start`) runs while either stamp is missing:
  on the first start of woow5 on an older volume it fills only the missing defaults, before the
  Dashboard starts, and writes the stamp. The service only does a step whose stamp is still missing,
  i.e. when the hook failed or timed out (it keeps the old timing then); with both stamps it reads and
  writes no default. The first start of woow5 on an existing volume answers a few seconds later (one
  `config get` per default, plus a `config set` for each missing one); later starts are unchanged.
  Behaviour change: a default a member cleared after the stamp stays cleared (woow4 set it again on
  every start).
- Fix: the hook's wait for the default plugins pass had a gap: stage2's background installer answers
  `start_ready` before its child takes the installer lock, so the lock could be free for a moment while
  the pass was still to come. `--pre-start` now first waits until no `hermes_cli.default_plugins` child
  is alive (a foreground `ensure` is not one), then for the installer lock, within the same 180 s
  (the Home Assistant add-on 0.1.22's `035-woow-first-config` does the same).
- Fix (build reproducibility, as the Home Assistant add-on 0.1.23): the Containerfile pinned only
  `ddgs==9.16.0`, so primp, its HTTP client, was resolved at build time: the woow2 that the release CI
  built has primp 2.0.2 (image-ci run 50690070186). primp 2.0.3 reached PyPI on 2026-12-24 14:51 UTC,
  but the build runs uv in the base's /opt/hermes, whose pyproject.toml sets `exclude-newer = "3 days"`,
  so a woow2 built on a host from 2026-12-27 14:51 UTC on has 2.0.3 (as a CI rebuild of the same source
  on 2026-12-27 did, run 52175428175), while one built before has 2.0.2 (a test host's woow2, built
  2026-12-25, has 2.0.2). Hosts build the image themselves, so two hosts on the same tag could run
  different primp; on a host whose woow2 has 2.0.3, upgrading to woow5 moves primp back from 2.0.3 to
  2.0.2.
  ddgs and primp are now installed from `container/deps/ddgs.txt` with
  `--require-hashes --no-deps --no-cache` at the versions of the release CI's woow2 (ddgs 9.16.0,
  primp 2.0.2; the same as HA, whose published 0.1.21 image has them); `click` and `lxml`, which ddgs
  needs from the digest-pinned base, are listed in `ddgs-base.txt` (8.5.0, 6.1.3). `container/deps/check-deps.py` runs right after
  the install and fails the build when a version, a doubled package or an unpinned requirement drifts,
  or when the uv download cache exists; the last build proof also refuses `/root/.cache/uv`. The old
  install line (no `--no-cache`, uv's default cache under root's home) leaves the download cache there
  with nothing reading it: 17.6 MB (61 files) in the woow2 and woow3 images built on a test host, and
  about 1.7 MB in the HA add-on 0.1.21 image, which has the same line and base. The primp hash is the amd64
  (`cp310-abi3` manylinux x86_64) wheel only, like the image. A base bump that changes click or lxml
  stops the build at check-deps until `ddgs-base.txt` is updated.
- Tests: `tests/first-config-test.sh` adds the pre-woow5 volume (only the missing defaults set, before
  the services; the service then reads none), a failing `config set` (no defaults stamp, the service
  retries), a default cleared after both stamps, and the real installer wait with real `python3`
  against a fake installer child (waited, bare child, foreground `ensure` not waited for, still alive
  at the deadline: nothing written). Image CI `tests/image-test.sh` adds F6u: an old volume (made with
  this image, two defaults unset, defaults stamp removed), the member's Dashboard install the moment
  the Dashboard answers, then the gate: the hook set the two defaults, the service wrote 0 lines, the
  plugin is still enabled and answers. Its control (hook replaced by a no-op) must show the service
  writing after the start, so the gate is known to catch the old behaviour; whether the plugin got
  lost there is a race and only printed as INFO. B2 and B6 also check the defaults stamp and that the
  defaults a compose-era volume lacks are written before the services.
- Tests (deps): `tests/test-deps-pin.py` (repo-checks) checks the install line, the pin files, and
  check-deps on made-up package folders (passes on a match, fails on primp 2.0.3, a newer base lxml, a
  missing click, a new unpinned requirement, primp installed twice, a uv cache left, an unhashed line).
  Image CI `tests/test-deps-image.py` runs check-deps with the image's own Python, `ddgs --help`, and
  Hermes' own ddgs search worker as uid 1000 without a network (it must fail on the network, not on an
  import); a second step does one real search and only reports.
- Docs: README (en/zh-TW), the unit comment and docs/upgrade-0.23.6.md describe the defaults stamp; the
  README provisioning row no longer lists a browser default (removed in 0.23.6).
- Settings page: MiniMax, OpenRouter, LiteLLM API keys and the GitHub token can be cleared (`clearable`).
  Clearing removes the line from `hermes.env`; on the next start `03-woow-dotenv` (image
  `v0.23.6-woow5`) removes the copy it wrote in `/opt/data/.env` while that copy still has the value it
  wrote (SHA-256 in `/opt/data/.woow-dotenv/`), and for OpenRouter also the same value in
  `config.yaml`'s model routes (replaced by `__OPENROUTER_API_KEY__`). A key changed in the dashboard
  since then is kept and logged as `kept <KEY>`; keys only ever set in the dashboard are not touched.
  Up to `v0.23.6-woow4` an empty value was skipped and the old key stayed in use. Same behaviour as
  the HA add-on 0.1.20 and the PaaS service page.
- A key whose `hermes.env` line was already removed by hand under an earlier image is removed from
  `/opt/data/.env` on the first start of `v0.23.6-woow5`, under the same rule.
- Settings engine 2.0.7 (byte-identical to Woow_cockpit `app-settings/`, SHA-256 pinned by
  `tests/app-settings.sh`): when the background run of a settings change fails (installer exit code,
  or `hermes-agent.service` not coming back after its try-restart), the engine puts the changed env
  keys back to their earlier values and runs the installer, or restarts the unit, again with them; the
  page says 已回退 and offers no 重新套用. A key changed or cleared in the same save keeps its new state
  and is named in the message. `podman secret create` passes `--replace` only for an existing secret
  (this package keeps its keys in `hermes.env`, so that part does not change anything here).
  Requires a Cockpit release that binds replays for engine 2.0.7: update Cockpit first.

## [0.23.6-quadlet.3] - 2026-12-28

Pins plugin tag `v0.1.5-rc.6` (`d16b7ec0`, same tree as the reviewed candidate `1afcf354`) in
`docs/agent-connect-rc6-update.sh`; `tests/test-rc6-pin.py` keeps the pin equal to the tag commit.

- Propose package `v0.23.6-quadlet.3` and local image `v0.23.6-woow4`; core 0.23.6 commit and official
  base digest stay unchanged. `v0.23.6-quadlet.2` / `v0.23.6-woow3` are skipped and never published: a
  first build of the settings-page change (#25) already used that image tag on a test host (hosts never
  rebuild an existing tag). #25 was merged after this version was published and ships in
  `v0.23.6-quadlet.4` / `v0.23.6-woow5`.
- Bake the canonical Agent Connect `0.1.5-rc.5` host files from
  `862c154e49e3f43efbfc339aca8b348eb0c3d09e` byte-for-byte (only `dashboard_control.py`
  changes, `542cb4cd…` → `10a3e345…`): Stop, Disable and Delete also accept a browser-attested
  same-origin request, so they work without `HERMES_PASEO_EXTRA_ORIGIN`. The HA Ingress proof
  stays inactive. rc6 keeps these host bytes, so this is also the rc6 host image.
- Agent Connect rc6 (runtime `0.11.2-r5-fbfb05455059`, `hono` 4.13.28): new installs and the staged
  update move to rc6 ([guide](docs/agent-connect-rc6.md)). The rc5/rc4 recipes stop at their own audit
  step because r4's `hono 4.13.16` has an indexed advisory; r5 passes it.
  - `docs/agent-connect-rc6-update.sh` prepares r5 before the original controller stops r4, then
    fast-forwards the same checkout; an image with the rc4 host refuses it (`HOST_PAIR_MISMATCH`).
  - New `docs/agent-connect-rc6-rollback.sh`: the rc6 controller stops r5, then the checkout goes back
    with `git reset --keep` only if the previous commit's retained runtime passes the rc6 plugin's own
    `priorRuntimeDirectory()` check (known prior lock, receipt, managed package name, Paseo CLI/server
    `0.11.2`); otherwise `RETAINED_RUNTIME_MISSING` with nothing stopped or changed.
  - The rc6 commit is pinned once (`target=` in the update recipe); the rollback reads it from the
    staging directory and image CI from the recipe. `tests/test-rc6-pin.py` (repo-checks) requires the
    pin to equal the commit tag `v0.1.5-rc.6` points to and re-reads the pinned commit's host files and
    r5 manifests from GitHub.
  - Exercised on a Podman test host with a real rc5 profile: update, restart on r5 without a start
    request, rollback to rc5/r4, update again; pairing identity unchanged.
- Fix (r19 F6): on a brand-new volume, a plugin installed with "enable" in the Dashboard right after the
  first start could end up disabled (200 `enabled: true`, then `PLUGIN_DISABLED`). `hermes tools enable`
  and `hermes config set`, which hermes-provision.service ran 5-30 s after the Dashboard answered,
  rewrite the whole `config.yaml` without checking for a change made meanwhile. New
  `cont-init.d/05-woow-first-config` runs `woow-provision --pre-start` on the first start only (no
  stamp yet): it waits for the default plugins pass's installer lock, then does the same tools,
  plugins, model-route and default writes before s6 starts the Dashboard and the gateway. The service
  then writes nothing; it still covers a failed or timed-out hook (never stops the container). The
  defaults keep reading the value from stdout only, so upstream's "install out of sync" stderr warning
  does not make a missing key look set. The first start answers about the length of those writes
  later; later starts are unchanged. `tests/first-config-test.sh` (repo-checks) and image-test F6 (a
  Dashboard API install the moment it answers, plus a no-op-hook control reported as INFO) cover it.
- Image CI: the upgrade and runtime rehearsals start from the published woow2 (woow1 stays the launcher
  negative control). The runtime lane adds rollback refusals (no retained runtime, wrong Paseo CLI
  version), a completed rollback that keeps r5, and a second update back to rc6.
- Test fix: the upgrade rehearsal's seed waits for Hermes's detached default-plugin installer before it
  snapshots files (`installer_lock`, and any `.install-*`/`.update-*` left in `plugins/` fails the seed);
  `tests/test-upgrade-seed-quiescence.py` reproduces the race without an image.
- Docs: describe Hermes 0.23.6 (checked against upstream `a6d60eda`) where the README,
  README_zh-TW and the unit comments still described v0.22.5: dashboard `Host` acceptance on
  the `0.0.0.0` bind, `HERMES_DASHBOARD_INSECURE`/`_TUI`, the default uid 10000 and stage2's
  targeted ownership repair, and the MCP OAuth issuer checks with their three allowances.
  The "Tested on v0.22.5-woow3" records stay as history. The Omnigent section still names
  Hermes 0.22.5 on purpose: re-running the install is still not an update on 0.23.6, but the
  manual fast-forward update was not re-tested on 0.23.6.

## [0.23.6-quadlet.1] - 2026-12-20

- Propose local image `v0.23.6-woow2`; core 0.23.6 commit and official base digest stay unchanged.
- Adopt all four canonical Agent Connect rc4 host files from
  `1636226611225372090017deb583e4c3c9607bc8`, including native module forwarding
  and PM bootstrap before Dashboard dependencies. No custom host-code diff.
- Pin both operator guides to rc4/runtime `0.11.2-r4-6ed7631fdc1b` and document/test
  preparation from staged source before stop, preserving the existing checkout,
  identity, admission enforcement and r3/r2 rollback data.
- Add native launcher red/green image controls and rehearse released woow1 to
  woow2 upgrade/restart/cold-restore with sessions preserved.

## [0.23.6-quadlet] - 2026-12-20

- Propose package `v0.23.6-quadlet` and image `v0.23.6-woow1`, using the
  digest-pinned official core at `a6d60eda2aa6d0bf59189a79647ca8e35600a141`.
- Update fail-closed GC and OAuth/approval contracts for upstream's moved
  persistence and MCP modules. Verify install-stamp and runtime provenance.
- Add native CI image builds, current persistence negative controls and a
  cold-backup upgrade/recovery rehearsal preserving profiles, history,
  plugin installation identity and native authentication. Core 0.23.6's
  credential-bound Basic-auth sessions require one re-login with the existing
  credentials; the restored old backup must still accept its original session.
- Document native upgrade, schema rollback and separate notification/device
  acceptance in [the migration guide](docs/upgrade-0.23.6.md). Public optional
  plugins remain operator-installed and retain their reviewed provenance.

## [0.23.4-quadlet] - 2026-12-14

### Added
- Switch only the Cockpit settings source between the two supported starting
  revisions and this release. Run `scripts/cockpit-source.py` with the approved
  commit for a read-only check, add `--apply` to switch and keep the receipt
  for rollback. See the [guide](README.md#update-only-the-cockpit-settings-source).
  The agent image stays at `v0.22.5-woow4`. No service restart is required
  for the switch.

## [0.23.3-quadlet] - 2026-12-14

### Fixed
- Cockpit now uses the new checkout only after the upgrade smoke test succeeds.
  If the upgrade fails, the previous path is preserved, including an absent file.
  Keep both checkouts until the upgrade has been verified. First-time configuration
  still registers the settings page. The agent image stays at `v0.22.5-woow4`.

### Settings engine

- Settings engine 2.0.5 (Woow_cockpit release 2026.12.12.2, commit `6cb2ca08b58e2d4d27f44c7518c0da51796421b4`; byte-identical, pinned by SHA-256): extra environment variables also refuse other spellings of a protected name, i.e. another case or extra `__` around it (`api_server_key`, `__HERMES_UID__`, `pythonpath`); names refused before keep the same error, and `config/settings.json` is unchanged. Requires Cockpit 2026.12.12.2 or later for bound replay: older Cockpit binds replays only for engines 2.0.3 and 2.0.4.

- Settings engine 2.0.4 candidate: refuse settings, actions and retries when systemd state cannot be confirmed, before writing settings or starting a job; pinned by SHA-256.

- Settings engine 2.0.3 candidate (Woow_cockpit commit `07c1731e0087e78274d846d540e377fc8159e379`): bound replay checks the observed run ID under the settings lock; new run IDs include random entropy. Legacy unbound replay remains available to old clients.

### Added
- **Cockpit settings page (app settings protocol v2)**, aligned with the Home Assistant add-on and the
  PaaS service page. `scripts/settings.py` runs the shared engine `scripts/lib/woow_app_settings.py`
  (2.0.1, vendored byte-identical from `WOOWTECH/Woow_cockpit` `app-settings/`) with the fields of
  `config/settings.json`: the MiniMax, OpenRouter and LiteLLM API keys and the GitHub token (in
  `hermes.env`, never shown; not clearable, because `03-woow-dotenv` never deletes a key from
  `/opt/data/.env`), the dashboard public URL (advanced, asks for confirmation, exact origin only,
  writes `HERMES_DASHBOARD_PUBLIC_URL` and `HERMES_BASE_URL` together) and extra environment variables
  (advanced). A change restarts `hermes-agent` with `systemctl --user try-restart` only, so a stopped
  Hermes stays stopped. `install.sh` writes `~/.config/hermes/package-dir`, the checkout Cockpit runs
  the page from.
- Settings engine 2.0.2 (byte-identical to Woow_cockpit `app-settings/`, SHA-256 pinned by the tests): numbers beyond 2^53 are refused instead of failing the settings page; a podman failure shows a secret as unknown (`secret-unknown`) instead of not set, and clearing it is refused; apply checks the whole request and every env file it rewrites before the first secret is written, and a later failure says exactly what was stored (`partial`), which 重新套用 then applies; 重新套用 asks the run's confirmations again (`{"confirm": true}`). The tests' fake podman answers a missing secret with podman's own "no such secret" message.
- **`~/.config/hermes/hermes-extra.env`**: a second `EnvironmentFile=` of `hermes-agent.container`, read
  after `hermes.env`, for the page's extra environment variables. `install.sh` creates it empty (0600)
  and `uninstall.sh --purge` keeps a copy in the final backup. The page refuses every name the unit, the
  image or the package sets.
- `tests/app-settings.sh` (scripts-ci) pins the engine and checks the manifest and the get/apply contract
  against PATH shims; `tests/test-paseo-origin.py` runs the page's public URL rule through the same cases
  as the boot hook and `install.sh`.

## [0.23.2-quadlet] - 2026-11-26

### Changed
- **Optional plugin release pins** now name Paseo `v0.1.5-rc.3` at
  `7b9c88d032672f688c88df222e384ce3bc1af2f2` and Omnigent `v0.1.0-rc.21` at
  `84e0c41ce91594908a53c91fcff09123ca92f626`. The four Paseo host-adapter files are byte-identical;
  only reviewed provenance changes. Hermes 0.22.5 does not update an existing plugin with a repeated
  non-force install; the documented update now requires a clean, in-place `git fetch` plus
  `git merge --ff-only`, followed by Dashboard reload. This avoids replacement installs, and Podman
  CLI examples explicitly run as the `hermes` service user. Paseo stays on the Hermes-compatible
  runtime `0.11.2-r3-523d451cc096`, not incompatible `0.17.4`.
- **Omnigent plugin pin** in the READMEs moved from `6c86ebb` to `4f2bec4`. Omnigent sessions now see
  the profile's MCP servers and skills, and slash commands no longer run twice or show a false
  delivery error. The plugin version string is still `0.1.0-rc.16`, so the pin is what tells them apart.
- **Omnigent plugin pin** moved again, from `4f2bec4` to `d5dd277`. `4f2bec4` let a background review in
  an Omnigent session change the profile's skills without a main ledger entry; sessions now run with
  background review off.
- **Omnigent plugin pin** moved to `29dcd4e`, the release `v0.1.0-rc.18`. The first message of every new
  Omnigent session used to be lost and only a retry got it through, so on a slow host the first pairing
  check failed. Hermes' first-run "Help improve Hermes?" question answered the pasted message, and the
  bridge pasted before the TUI was ready; both are fixed in the plugin. The README text that named
  `0.1.0-rc.16` now names the pinned version.

## [0.23.1-quadlet] - 2026-11-06

New image tag `v0.22.5-woow4` (`woow-provision` only).

### Fixed
- **`hermes-provision.service` failed when it started with the container**, with "config.yaml missing
  after gateway start" although the file was there. It dropped to the hermes user before stage2 had
  remapped that user to `HERMES_UID`, so the whole run stayed uid 10000 and could not enter
  `/opt/data`. Every restart that hit this window failed the unit, and `upgrade.sh` then rolled back:
  the first real upgrade from `v0.22.5-woow2` to `woow3` failed this way. Present since 0.21.0-quadlet.
  `woow-provision` now waits for a healthy gateway first. A failure during a rollback can still be
  reported until the rolled-back image has this fix.

## [0.23.0-quadlet] - 2026-11-06

Phase 3 of the alignment with the Home Assistant add-on (`Woow_ha_hermes_add_on` @ `d4cde45`): the
optional Omnigent plugin, an OpenAI-compatible gateway (LiteLLM) as a provider with its models listed
in ACP/Paseo, and `upgrade.sh`/`install.sh` fixes. Same upstream base (Hermes v0.22.5); new image tag
`v0.22.5-woow3` (one line in `03-woow-dotenv`).

### Security
- **Omnigent grants shell-equivalent access, and the docs say so first.** README *Omnigent* (both
  languages) carries HA's warnings: every Omnigent server account that can use the host can run Hermes
  as the container's `hermes` user with its files (provider keys, config, sessions, the Omnigent login
  token) and network; pair with a dedicated non-admin account; unlinking does not revoke the grant on
  the server; backups of `hermes-data` include the login token and the host identity.
- **No Podman security option is relaxed for Omnigent.** Measured on this stack: the plugin's
  Bubblewrap probe passes in rootless Podman, but Omnigent's own sandbox (a fresh `/proc` in a new PID
  namespace) fails with `Can't mount proc on /proc` unless `--security-opt unmask=/proc/*` (or
  `unmask=ALL` / `systempaths=unconfined`) unmasks `/proc` for the whole container; `seccomp=unconfined`
  and `label=disable` do not help. Hermes 0.22 Omnigent conversations fail without direct execution
  whether or not Bubblewrap works (`profile_mismatch`), so the unmask buys nothing and is not offered.
  Hermes conversations use the plugin's direct-execution mode with the container as the sandbox
  (rootless, memory/CPU limits, no host mount but `hermes-data`; not a network boundary), as
  Woow_podman_opendesign 4.1.2 does for Codex.
- `scripts/omnigent.sh pair` needs `--allow-direct-hermes` and a typed `direct` (or `--yes`), reads the
  password without echo (or `--password-stdin`) and hands it to the plugin on stdin: never an argument,
  never printed, never stored by the script. Only codes and the verification summary are printed.
- `LITELLM_API_KEY` joins the provider keys allowed in `hermes.env` (`ENV_CREDENTIAL_ALLOW`); like the
  others it cannot be passed with `--set`.

### Added
- **Omnigent, optional** (`WOOWTECH/hermes-omnigent-plugin` `0.1.0-rc.16` @ `6c86ebb`, Omnigent 0.20.0),
  installed by the user from the dashboard as on HA; nothing is bundled. `scripts/omnigent.sh`:
  `pair` (direct execution; the pairing panel does not show that checkbox here because the probe
  passes), and `status`, `catalog`, `verify [--model]`, `acceptance [--chat]`, `disconnect` through the
  plugin's own CLI, all as the `hermes` user inside the container. README: requirements (0.6–0.7 GB,
  egress, tmux 3.5a), install, pairing, removal and the test scope.
- **OpenAI-compatible gateway such as LiteLLM** (README): a `providers:` entry with `key_env`, a
  `models:` list and `discover_models: false`, plus `model.provider: custom:<name>`, makes ACP (and so
  Paseo's model picker and Omnigent's catalog) list exactly the declared models; the `hermes config set`
  commands are documented. No new env knob: the HA add-on has no equivalent and plain config does it.
- `LITELLM_API_KEY` in `hermes.env`; `03-woow-dotenv` copies it into `/opt/data/.env` like the other
  provider keys. The gateway reads `key_env` from its environment, but Omnigent's direct-execution
  sessions start their own gateway from a scrubbed environment and see only `/opt/data/.env`
  (without the copy their first call answered 401).
- `scripts/upgrade.sh --no-llm`, `--set KEY=VALUE` (repeatable) and `--rebuild`, passed to `install.sh`.
  A host whose provider is set up in the dashboard could install with `--no-llm` but not upgrade.
- Tests: `tests/install-flags.sh` (CI, shims): upgrade's pass-through, the provider-key check, and the
  `--set` warning on a real `install.sh` run; `tests/image-test.sh` B3 checks the LiteLLM key copy.

### Changed
- `install.sh` no longer requires `MINIMAX_API_KEY` specifically: any of `MINIMAX_API_KEY`,
  `OPENROUTER_API_KEY` or `LITELLM_API_KEY` will do, and the error names `--no-llm` (also for
  `upgrade.sh`) and the dashboard/`config.yaml` alternative.

### Fixed
- **`install.sh --set` no longer warns that `hermes.env` lacks the key it is setting** (ported from
  Woow_podman_opendesign 4.2.1): an existing file gets the `--set` values before the missing-keys check,
  and a key that is still missing is still reported.

### Upgrade
`git pull && scripts/upgrade.sh` (add `--no-llm` if `hermes.env` has no provider key). It builds
`v0.22.5-woow3` and keeps `v0.22.5-woow2` for a rollback; no data migration. `install.sh` warns that
`hermes.env` lacks `LITELLM_API_KEY`; add the line (empty is fine). Omnigent and the LiteLLM provider
are opt-in: see the README.

## [0.22.0-quadlet] - 2026-11-06

Phase 2 of the alignment with the Home Assistant add-on (`Woow_ha_hermes_add_on` @ `d4cde45`): the
Paseo host adapter, the origin settings it needs, and a fix for a stack whose podman network was removed
behind systemd's back. Same upstream base (Hermes v0.22.5); new image tag `v0.22.5-woow2`.

### Security
- **The Paseo plugin accepts browser requests only from exact, operator-declared origins.** The adapter
  compares the request `Origin` with `HERMES_DASHBOARD_PUBLIC_URL` and, optionally, one more origin
  (`HERMES_PASEO_EXTRA_ORIGIN`). A public URL that is unset or not an exact origin answers
  `503 INVALID_DASHBOARD_ORIGIN` instead of guessing (adapter 0.1.4-rc.9, as in HA 0.1.14).
  `install.sh` refuses an extra origin with a path, credentials, a wildcard or a non-http(s) scheme,
  an extra origin next to a public URL that is not an exact origin, a public URL with credentials, a
  query or a fragment, and `HERMES_PASEO_INGRESS_ORIGIN` set by hand; it never prints a rejected value.
- **`/opt/data/.env` can no longer override the origins `hermes.env` declares.** `.env` wins over the
  environment, so a `HERMES_DASHBOARD_PUBLIC_URL` written there (`hermes dashboard register` does) or
  an empty `HERMES_PASEO_INGRESS_ORIGIN` would silently move the OAuth callback and the Paseo origin
  check. `03-woow-dotenv` strips `HERMES_DASHBOARD_PUBLIC_URL`, `HERMES_BASE_URL` and `HERMES_PASEO_*`.
- `podman exec hermes-agent hermes ...` still drops from root to the hermes user: the adapter's wrapper
  replaces only the venv entry point that upstream's `/opt/hermes/bin/hermes` shim execs. The build
  proves the shim and `libexec/hermes` are upstream's, and `tests/image-test.sh` P1 proves the drop.
- The wrapper refuses to start the dashboard as root.

### Added
- **Paseo host adapter** (`container/vendor/paseo`, the reviewed `host/` directory of
  `WOOWTECH/hermes-paseo-plugin` 0.1.4-rc.9 @ `1101a5d`, byte-identical to the HA add-on's copy):
  `dashboard_control.py`, `profile_lifecycle.py`, `resource_limits.py` in
  `/opt/hermes-paseo-dashboard-control/`, and the `hermes` wrapper as `/opt/hermes/.venv/bin/hermes`.
  An enabled Paseo plugin can reload the supervised dashboard and stops its daemon before a native
  disable or removal. The plugin itself is not bundled: install it from the dashboard's **Plugins**
  page (README, *Paseo*). Paseo needs Node.js 22.19+ (the image has 26.12.1; the build checks it) and
  egress to GitHub, npm and the Paseo relay on first use.
- `HERMES_PASEO_EXTRA_ORIGIN` in `hermes.env`: an optional second exact origin, typically the loopback
  `http://127.0.0.1:19119` when the public URL is an HTTPS tunnel. The boot hook
  `cont-init.d/04-woow-paseo-origin` validates it with HA's `paseo_origin.py` and hands it to the
  adapter as `HERMES_PASEO_INGRESS_ORIGIN`; a malformed value stops the boot, as on HA.
- Tests: `tests/test-paseo-vendor.py`, `tests/test-paseo-origin.py` (ported from HA; the origin cases
  also run through `install.sh`'s validator), `tests/resource-recreate.sh`, origin cases in
  `tests/dryrun.local.sh`, Paseo anchors in `tests/patch-anchors.sh`, and `tests/image-test.sh` P1-P6
  (privilege drop, adapter routes, accepted and refused origins, loopback and tunnel-shaped logins with
  an HTTPS public URL, `INVALID_DASHBOARD_ORIGIN`, a boot stopped by a bad extra origin).

### Fixed
- **`install.sh` recreates a network or volume that was removed outside systemd.** After a
  `podman system reset`-like event `hermes-network.service` stayed "active (exited)", `install.sh`
  restarted only units whose files changed, and PostgreSQL and Redis failed with "unable to find
  network with name or ID hermes". `install.sh` (and so `upgrade.sh`) now restarts any active
  `-network`/`-volume` unit whose podman object is missing, and the three containers with it. A volume
  recreated this way is empty, and `install.sh` says so loudly.

### Documentation
- README / README_zh-TW: *Public URL and HTTPS* (what an HTTPS public URL changes and what it does not:
  the loopback dashboard keeps working, sessions are per origin) and *Paseo* (requirements, install and
  enable steps, errors).

### Upgrade
`git pull && scripts/upgrade.sh`. It builds `v0.22.5-woow2` and keeps `v0.22.5-woow1` for a rollback;
no data migration. `install.sh` warns that `hermes.env` lacks `HERMES_PASEO_EXTRA_ORIGIN`; add the
line (empty is fine). To use Paseo through a tunnel, set `HERMES_DASHBOARD_PUBLIC_URL` and
`HERMES_BASE_URL` to the tunnel's `https://` origin first.

## [0.21.0-quadlet] - 2026-11-06

Hermes Agent **v0.22.5**, aligned with the Home Assistant add-on (`Woow_ha_hermes_add_on` @ `d4cde45`):
the same base, patches and provisioning defaults, without what only exists there (Ingress, the
Supervisor token boundary, Paseo). New image tag `v0.22.5-woow1`.

### Security
- **Unattended dangerous commands are refused.** Approvals run with upstream's defaults
  (`approvals.mode: smart`, `cron_mode` / `unattended_mode: deny`), so a dangerous command from a cron
  job, the OpenAI-compatible API or a webhook is blocked; `tests/test-approval-gate.py` proves it in the
  image. The `sed` in `woow-provision` that was meant to switch approvals off and cron to `yolo` is
  removed rather than made to work: it never matched the v2026.8.31 template and does not match the
  config v0.22.5 generates either, so this changes no running host. An existing `config.yaml` keeps
  what it says.
- **The MCP OAuth issuer check is no longer relaxed.** `iss-callback.py` and `iss-permissive.py` are
  dropped: v0.22.5 carries the RFC 9207 `iss` natively, and `upstream-contract.py` proves its state and
  issuer handling during the build. A server that returns a different issuer must fix its metadata;
  reconnect the integration afterwards.
- **Dashboard sessions are signed with a persistent secret,** the new podman secret
  `hermes-dashboard-session-secret` (`HERMES_DASHBOARD_BASIC_AUTH_SECRET`), so a restart no longer logs
  everyone out. `install.sh` and `migrate-legacy.sh` create it; `--rotate-secrets` rotates it with the
  other three; `tests/smoke.sh` A10 scans for it.
- **`/opt/data/.env` no longer carries a copy of a managed secret** (`API_SERVER_KEY`, `WEBHOOK_SECRET`,
  `HERMES_DASHBOARD_BASIC_AUTH_*`): `.env` wins over the environment, so a stale copy would override the
  podman secret. The boot hook strips them.
- `podman exec hermes-agent hermes ...` runs as the hermes user again: the unit no longer overrides
  `PATH`, which hid upstream's `/opt/hermes/bin` privilege-drop shim and left root-owned files behind.
- `HERMES_DASHBOARD_INSECURE` is gone from the unit (v0.22.5 no longer reads it).

### Fixed
- `hermes-provision.service` no longer fails on v0.22.5: it enabled the `moa` and `homeassistant`
  toolsets, which v0.22.5 removed (Home Assistant is a catalog plugin, MoA a model preset).

### Added
- `scoped-prompt-gc.py` (from the HA add-on): deleting a session reclaims only the system prompts that
  session and its delegate children referenced, instead of every unreferenced prompt in the store.
  Applied and verified against reviewed source hashes at build time.
- `agent-browser` baked into the image from upstream's hash-checked package pin, and provisioning
  defaults written only while a key is empty: `browser.backend off` (the built-in agent-browser on
  the image's Chromium), `web.search_backend ddgs`, `web.extract_backend parallel` (ddgs cannot
  extract), and `platforms.webhook.enabled` / `.extra.port` for the dashboard's Webhooks page.
- `cont-init.d/03-woow-dotenv` replaces the `.env` rewrite: a provider key from `hermes.env` is written
  only when its value changed since the last start, so a key edited in the dashboard survives a
  restart. `GITHUB_TOKEN` is copied too.
- Image ENV as in the HA add-on: `HERMES_DASHBOARD_PORT`, `HERMES_WRITE_SAFE_ROOT=/opt/data`, and the
  S6 grace times (`S6_BEHAVIOUR_IF_STAGE2_FAILS=2`: a failed boot hook stops the container instead of
  starting it half-provisioned).
- Tests: `tests/test-config-contract.py`, `tests/test-scoped-prompt-gc.py`,
  `tests/test-scoped-prompt-gc-patch.py` (CI); `tests/image-test.sh`, `tests/test-approval-gate.py`,
  `tests/run-scoped-prompt-gc-image.py` (local, need the built image). `tests/patch-anchors.sh` now
  checks the scoped-GC pin and the upstream contracts. `container/patches/PROVENANCE` records every
  file taken from the HA add-on with its hash.

### Changed
- Base `docker.io/nousresearch/hermes-agent:v0.22.5@sha256:9c5561579f33...` (was `v2026.8.31`).
- The TUI runs from the root-owned image tree: the `ui-tui` chown, `cont-init.d/016-fix-tui-perms`,
  `HERMES_TUI_DIR=/opt/data/ui-tui` and the copy into the volume are gone (the stale copy is removed on
  the first boot). `PLAYWRIGHT_BROWSERS_PATH` is the image's own again.
- `HERMES_UID` / `HERMES_GID` stay at **1000** (v0.22.5 defaults to 10000). Volumes carried over from
  the compose stack are owned by 1000, and v0.22.5's targeted ownership repair would leave most of such
  a volume unreadable to 10000: the gateway then fails at boot. Fresh volumes work the same.
- Generic settings moved from the unit into the image ENV; the unit keeps the permissive ones
  (`GATEWAY_ALLOW_ALL_USERS`, `API_SERVER_CORS_ORIGINS`) visible.

### Upgrade
`git pull && scripts/upgrade.sh`. The upgrade builds `v0.22.5-woow1`, creates the session secret, and
keeps `v2026.8.31-woow1` for a rollback. v0.22.5 migrates its SQLite schema forward on first start, so
a rollback also needs `scripts/restore.sh` with the pre-upgrade archive.

## [0.20.0-quadlet] - 2026-09-12 (BREAKING)

Quadlet + systemd is now the only deployment in this repo, and the image is immutable.

### Added
- **Quadlet units** (`quadlet/`) for rootless podman 4.9+: `hermes-agent`, `hermes-postgres`,
  `hermes-redis`, the `hermes` network and the three volumes. They start at boot through linger and
  are restarted when a container crashes. The compose stack had no boot recovery on rootless podman.
- **`container/Containerfile`** with a `slim` (default) and a `full` target. Everything the old
  `deploy/podman/deploy.sh` did to the *running* container — tmux, the `hermes` CLI symlink, the
  skill trims, `ddgs`, OfficeCLI, the two MCP OAuth `iss` patches, the superpowers skills seed, the
  TUI ownership fix — is now a build step that **fails the build** when an anchor moves or a download
  changes. `Pull=never`; `scripts/build-image.sh` builds it under `nice` and `--cpuset-cpus`.
- **In-image provisioning:** `cont-init.d/020-woow-provision` at boot (re-syncs the TUI and
  `/opt/data/.env` when the image version changes) and `systemd/hermes-provision.service` after the
  gateway is healthy (applies the config policy once, behind a stamp, then fixes the model routes).
- **Generated credentials in podman secrets:** `hermes-api-server-key`, `hermes-webhook-secret`,
  `hermes-dashboard-password` (type=env) and `hermes-postgres-password` (type=mount, read through
  `POSTGRES_PASSWORD_FILE`). `scripts/install.sh --rotate-secrets` rotates the first three.
- **Scripts:** `install.sh`, `upgrade.sh` (unit snapshot and rollback on failure), `uninstall.sh`
  (`--purge` is the only way to delete data; `--purge-images` as well), `backup.sh` (cold by default,
  `--hot` available), `restore.sh`.
- **Tests and CI:** `tests/dryrun.sh` (Quadlet 4.9.3 dry-run plus `systemd-analyze verify`),
  `tests/smoke.sh`, `tests/lint-repo.sh`, `tests/patch-anchors.sh`, and `.github/workflows/quadlet-ci.yml`.

### Changed (BREAKING)
- **Ports bind `127.0.0.1`** by default: gateway 18642, dashboard 19119, webhook 18644. Set
  `WOOW_HERMES_BIND=all` to go back to every interface. PostgreSQL and Redis publish no host port.
- **The dashboard password is generated.** There is no `admin` / `admin` default any more.
- **Volume names changed** (`podman_hermes-data` → `hermes-data`, and likewise for the database and
  the cache), so migrating is a copy, not an in-place adoption. See the README, "Migrating the
  podman-compose deployment".
- **The upstream base is pinned by digest** at `v2026.8.31` (it was a floating `main` build), and
  PostgreSQL 15.19 / Redis 7.4.11-alpine are pinned by digest too.
- **Settings moved** from `deploy/podman/.env` to `~/.config/hermes/hermes.env` (0600), which holds
  only user-supplied provider keys and the `WOOW_*` installer knobs.

### Removed
- `deploy/podman/` (`podman-compose.yml`, `deploy.sh`, `.env.example`, `README.md`) and `docker/`.
  The last compose version stays on the `compose-final` tag. Kubernetes users have `Woow_k3s_hermes`.
- `config/deploy-and-test.sh` and `config/post-deploy-setup.sh` (k3s-only; they live in
  `Woow_k3s_hermes`), `config/apply-env-fingerprint-patch.py` (it targeted the removed
  `hermes-webui`), and the root `.env.example` (k3s).
- `deploy/podman/SKILL.md` → `docs/odoo-posting.md`; `config/fix-model-routes.py` → `container/`.

### Migration
`scripts/build-image.sh`, stop the compose stack, copy each volume, stamp `.woow-policy-v1`, import
the old `API_SERVER_KEY` / `WEBHOOK_SECRET` / `DASHBOARD_PASSWORD` / `POSTGRES_PASSWORD` into podman
secrets, rename the legacy containers, then `scripts/install.sh`. Full steps are in the README.

## [0.17.0] - 2026-07-30

### BREAKING: single-container architecture

### Removed
- `hermes-webui` service (image `ghcr.io/nesquena/hermes-webui:latest`, port `18787`) from `deploy/podman/podman-compose.yml`
- `WEBUI_PASSWORD` from `deploy/podman/.env.example`
- `deploy/podman/apply_branding.py` + `deploy/podman/icons/` (webui-only branding assets)
- `branding/` (all sub-directories: `apporo/`, `woowtech/`, `template-icons/`) — apply_branding scripts patched WebUI internals; obsolete
- deploy.sh: dropped steps that installed the agent source into WebUI venv, waited for WebUI healthy, patched WebUI branding, and enabled skills via WebUI API

### Changed
- Dashboard TUI (port `19119`) is now the ONLY chat surface — runs in `hermes-agent` container with full CLI tool access (ffmpeg / edge-tts / rclone / playwright / node / hermes)
- Port map is now `19119` (Dashboard) + `18642` (Gateway); `18787` no longer exposed
- README (EN + zh-TW) rewritten to reflect single-container architecture

### Preserved
- `hermes-data` named volume (agent-only mount; nothing lost)
- PostgreSQL data, Redis data

### Migration
From v0.16.x: `podman-compose down && git pull && podman-compose up -d`. `.env` `WEBUI_PASSWORD` line can be deleted. Existing CF tunnel WebUI hostname route (`*-hermes.woowtech.io` → `:18787`) should be removed from the CF dashboard; keep the Dashboard hostname route.

### Rationale
Dashboard TUI (xterm.js REPL of `hermes chat` inside hermes-agent) is a superset of WebUI chat: same LLM + skills + MCP AND full CLI tool access. WebUI had almost no video/CLI tools (base image ships only `python3+pip+curl+officecli`), forcing a container-choice problem for any video-pipeline/CLI-heavy work. Single-container removes the split.

## [0.15.1] - 2026-07-13

### Changed
- Restructured GitHub repo: clean layout with `deploy/`, `config/`, `docker/`, `branding/`, `tests/`
- Added bilingual README (English + Traditional Chinese) with Mermaid architecture diagrams
- Removed OpenClaw content pollution from k3s/podman branches

## [0.15.0] - 2026-07-12

### Fixed
- Model routing: added `@openai-api:*` routes for WebUI model picker compatibility
- Synced model list with WebUI picker (added gpt-5.5-pro, gpt-5.4-nano, removed gpt-5.5-mini)

### Added
- `.env` fingerprint sync patch for K3s/Podman deployments
- Playwright-based E2E test suite (10/10 pass)

## [0.14.0] - 2026-06

### Added
- Multi-instance deployment with `deploy-instance.sh`
- White-label branding system (WoowTech + Apporo templates)
- Golden config/settings templates (`golden-config.yaml`, `golden-settings.json`)
- Cloudflare Tunnel initialization script
- Instance registry (`instances.json`)

## [0.13.0] - 2026-05

### Added
- Custom Docker image with 47 CLI tools + Playwright + Chromium 148
- 7-round enterprise test suite (infrastructure, API, security, resilience, integration, LLM, WebUI)
- API contract documentation (46 verified endpoints)
- Podman compose deployment option
- 907-line Chinese user manual (25 chapters)

## [0.12.0] - 2026-04

### Added
- Initial Hermes Agent deployment on K3s Kubernetes
- Basic deploy.sh for single-instance deployment
- PostgreSQL + Redis stack
