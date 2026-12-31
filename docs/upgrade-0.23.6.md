# Hermes 0.23.6 Podman candidate and native upgrade

The current follow-up proposes package `v0.23.6-quadlet.5` and local image
`localhost/woow-hermes-agent:v0.23.6-woow6`: `v0.23.6-quadlet.4` / `v0.23.6-woow5` plus the
upstream hermes-agent 1.0.1 security fix (Dashboard), backported (see the CHANGELOG).
`v0.23.6-quadlet.4` / `v0.23.6-woow5` is `v0.23.6-quadlet.3` / `v0.23.6-woow4`
(the same core with the canonical Agent Connect rc5 host bytes, also the rc6/rc7 host
bytes, and the staged plugin update and rollback, now rc7, in
[Agent Connect rc7](agent-connect-rc7.md)) plus the defaults of an existing volume
written before the Dashboard starts, and the settings-page change (provider keys
can be cleared, settings engine 2.0.7; merged as #25 after `v0.23.6-quadlet.3`
was published, so it ships in this version; see the CHANGELOG).
`v0.23.6-quadlet.2` / `v0.23.6-woow3` are skipped and never published: a first
build of that settings-page change already used that image tag on a test host,
and hosts never rebuild an existing tag. The published `v0.23.6-quadlet.1` / `v0.23.6-woow2` baked rc4
host bytes ([rc5 notes](agent-connect-rc5.md) cover the step between). The released `v0.23.6-quadlet` image
`v0.23.6-woow1` uses the same core 0.23.6; its assets remain unchanged.
The earlier `v0.23.4-quadlet` used core `v0.22.5-woow4`. Package and core versions
are separate. This change prepares a candidate; it does not publish an image
or upgrade a running service.

The official base is
`docker.io/nousresearch/hermes-agent:v0.23.6@sha256:0baca7f8fc79c3cac0b06d3537e8d2e98b5ee1283f2d7d73a763d42cabfa579b`.
Its linux/amd64 manifest is
`sha256:1baa7699ef3578af3292b740558f413459adb486b546192367da782877e7d547`.
`container/upstream.json` records source commit
`a6d60eda2aa6d0bf59189a79647ca8e35600a141` and reviewed source hashes.
The base has no OCI labels: build/runtime checks independently compare its
install stamp, `/etc/hermes/image-provenance.json`, and `version_info`. The
project/marker version is upstream's `0.0.0` placeholder; the install stamp
and runtime version authoritatively report `0.23.6`. The source revision
label and CI receipt separately identify the Podman overlay.
The retired agent-browser package is replaced by upstream's baked Chromium and native browser_exec. Fresh provisioning no longer writes the retired browser.backend=off selector; existing user config is preserved. OfficeCLI remains x64; this candidate accepts linux/amd64 only.

## Candidate gates

Require `quadlet-ci`, `repo-checks`, `scripts-ci`, Repo Guard and
`image-ci / candidate-and-upgrade` for the reviewed source head. The image
job builds the exact previous release (woow2) at
`4fb676c932853d44f76bc1ec671dc0c16ac3901a` and woow1 at
`e8173d35d4c8423ad097c0baa1817d54d80a7484` (launcher negative control only), builds the candidate with the
native launcher, boots fresh data, and checks login, origin handling,
provisioning, API authentication and current persistence behavior. An
unpatched official image must fail the scoped-GC regressions without
runtime errors.

The upgrade rehearsal seeds synthetic main/named-profile history, config,
provider settings, plugin installation markers and Agent Connect state. It
stops the old container, exports a cold backup, boots the candidate on the
same volume and checks content and preserved existing sessions for woow2→woow5
(woow2→woow4 and woow1→woow2 for the previous follow-ups).
The core and credential binding remain unchanged for this follow-up. Historically, core
0.23.6 binds Basic-auth sessions to the configured credentials and adds
revocation; a cookie issued by 0.22.5 requires one re-login. The retained optional credential-transition lane covers that older core boundary;
the current same-core rehearsal requires the original cookie to return 200,
logs in with unchanged credentials and checks the new session/data after restart. It
imports the cold backup into a separate test volume and boots the old
image to verify recovery, including the original pre-upgrade session. The receipt names and removes only its own
containers and volumes. Synthetic Agent Connect state demonstrates file
preservation; it does not prove pairing, daemon protocol compatibility or
phone delivery.

The CI job does not publish a candidate image. Parent integration must
record the accepted source SHA, built image ID/digest and CI run URLs.
An installed Quadlet host rehearsal and optional plugin/device acceptance
remain separate gates before production acceptance.

## Upgrade an existing installation

Use the existing service account and the same Podman storage, environment
file, volume names, uid/gid and five Podman secrets. Keep both checkouts
and both image tags through the authorized rollback period. Check free
space for the new image, full cold backup, restore rehearsal and retained
old image before starting; on pi1 follow the storage guard and use approved
remote build/test capacity.

Run one service upgrade at a time. Record source/image identity, gateway
`/health`, authenticated dashboard `/api/health`, named profiles, session
and message counts, config/provider routes, MCP entries, plugin source
pins and installation identity before the change. Record only comparisons
or hashes of sensitive files; never include pairing keys, auth config,
cookies or secrets in reports.

In a maintenance window, rehearse backup restore to a separate owned
volume with the old image. Then use a clean reviewed checkout and run:

```sh
scripts/upgrade.sh
```

This is the existing native path: cold backup, saved units, build the new
tag, idempotent installation, smoke checks, then publish the Cockpit
checkout pointer. Generated secrets are reused. The data volume and plugin
checkouts stay in place. Use `--no-llm` only when the provider is already
configured through the dashboard/config. Preserve the environment's
provider settings; an image upgrade does not require a plugin reinstall,
new pairing or secret rotation.

Hermes upgrades its own SQLite schema on first boot. Upstream 0.23.6 also
moves Feishu/Lark, QQ, DingTalk and Weixin to plugins and removes ByteRover
and RetainDB memory providers. Review configured use of those features
against the [upstream release](https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.6)
before allowing that first start. This patch runs no data migration.

Recheck both health endpoints, dashboard login with the existing credentials, each named
profile's readable history, config/provider/MCP settings, plugin identity,
uid/gid and plugin state after startup. `tests/smoke.sh` is the native
post-upgrade check. Compare runtime version/provenance with the lock, then
test a real model reply using the existing operator configuration.

Expect one dashboard re-login when moving from core 0.22.5 to 0.23.6.
Keep the existing password and session secret; no rotation is needed.
The native credential-bound session and revocation checks stay enabled.

If startup fails, `upgrade.sh` restores saved units. A unit rollback alone
does not reverse a forward schema change. Stop the candidate and restore
the pre-upgrade archive with `scripts/restore.sh --archive <archive>
--confirm-restore hermes` using the retained old checkout/image, following
the existing restore guide. Verify data, identity and health before
resuming work. Retain the original data and backup until the parent
authorizes release.

## Agent Connect notification acceptance

For the official Hermes Mobile app, use the separate [Mobile acceptance
contract](mobile-acceptance.md), including live-catalog defaults and the
existing dashboard versus Webapp listener assessment.

Agent Connect remains an optional public plugin. The host adapter stays
pinned to the reviewed public plugin commit in
`container/vendor/paseo/PROVENANCE.json`; this core update neither installs
nor enables it. Preserve each profile's `plugins/hermes-paseo`,
`plugin-data/hermes-paseo`, runtime home, pairing state and any installation
marker. Use the existing clean-checkout fast-forward procedure for a
separately reviewed public plugin update.

Record the plugin SHA/version, runtime lock and server capability response
alongside the core image. A host reload capability is not a notification
capability. Require the parent's public plugin/runtime contract to expose
the supported notification capability, authenticate device registration,
and handle notification submission/results. Verify the actual device
registration and delivery path using a test-owned device/session after
the server gates pass. Do not infer support from Node availability,
dashboard health or a successful pairing QR.

Report server capability/registration/delivery acceptance separately from
mobile OS permission and observed phone receipt. Until the public plugin
candidate and those tests pass, notification acceptance is **pending**.
Never claim that the phone received a push from server-only results.
