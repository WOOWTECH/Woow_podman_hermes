# Agent Connect rc6 on Hermes 0.23.6

Package `v0.23.6-quadlet.3` / image `v0.23.6-woow4` bakes the rc5 host files
(see [rc5](agent-connect-rc5.md)); `v0.23.6-quadlet.4` / `v0.23.6-woow5` and `v0.23.6-quadlet.5` / `v0.23.6-woow6` keep them. rc6 keeps those four host files
byte-for-byte, so the same image is the rc6 host image; no new host bytes are
baked. rc6 changes only the plugin runtime:

| Item | rc5 | rc6 |
| --- | --- | --- |
| Runtime revision | `0.11.2-r4-6ed7631fdc1b` | `0.11.2-r5-fbfb05455059` |
| runtime/package.json | `5f91a066446222888afb2754c61a32f62bc2bd3befc4943a97eebdd06e5c6b54` | `6520125eede835611b0bef1fac5a1c01e5c39b0ad0d6c595ba7365c8c01dfd45` |
| runtime/package-lock.json | `6ed7631fdc1bcceb45c5e58602d223c2c29f981b1a07decbd5f469f614bbd380` | `fbfb054550590e629cb13dbf80aa98002d6bb674bf612687b0da9e2df5a4d8d7` |
| Changed overrides | — | `hono` 4.13.16 → 4.13.28, `@hono/node-server` 2.1.6 → 2.1.13 |

Why rc6 matters for Podman: the rc5 recipe requires `npm audit` of the
prepared runtime to report zero findings, and r4's `hono 4.13.16` now has an
indexed advisory (GHSA-fchq-xxfc-3c5m). The rc5/rc4 staged updates therefore
stop safely at their audit step. r5 passes that gate (image CI, audit 0).

**One pin.** The rc6 plugin commit is written once, as `target=` in
[agent-connect-rc6-update.sh](agent-connect-rc6-update.sh). The rollback
recipe reads it from the update's private staging directory, the image CI
reads it from the recipe, and `tests/test-rc6-pin.py` (repo-checks) compares
it with the published `v0.1.5-rc.6` tag, the four baked host files and both
r5 manifest hashes. The commands below read it from your reviewed source
checkout of this repository.

## New installation

After the normal reviewed host-image installation, review plugin permissions,
then run as the Hermes service account with the profile's existing `HOME` and
`HERMES_HOME`, from this repository's checkout:

```sh
ref=$(sed -n 's/^target=//p' docs/agent-connect-rc6-update.sh)
podman exec --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data --workdir /opt/data \
  hermes-agent hermes plugins install WOOWTECH/hermes-paseo-plugin --ref "$ref" --enable
```

The explicit enable is for a consented new installation. Existing
installations use the staged update below and keep their enabled/disabled
choice.

## Update: prepare r5 before stop

First replace the host image with `v0.23.6-woow4` or later (current: `v0.23.6-woow6`) through the normal native
maintenance/backup procedure (`scripts/upgrade.sh`). On an image that still
bakes the rc4 host (`v0.23.6-woow2`, or any earlier tag) the recipe stops with
`HOST_PAIR_MISMATCH` before it prepares anything; the old plugin keeps running.

[agent-connect-rc6-update.sh](agent-connect-rc6-update.sh) follows the same
checked steps as the rc5 recipe, with the r5 pair and revision:

1. Service UID, existing profile, clean tracked checkout; fetch the exact rc6
   commit and require fast-forward from the current commit. A shallow checkout
   (what `hermes plugins install` leaves) is first deepened to its full history;
   only `.git` changes. Refusals are named and happen before anything is staged:
   `UNSHALLOW_FAILED`, `FETCH_FAILED`, `NOT_A_FAST_FORWARD`.
2. Export rc6 to a private staging directory; record the previous commit, the
   rc6 commit and the previous source archive; check both r5 manifest hashes;
   compare all four host files with the baked host (`HOST_PAIR_MISMATCH`
   otherwise).
3. Run the **staged rc6** controller's `prepare` against the same profile.
   Require exit 0, `installed === true`, and zero `npm audit` findings for
   `releases/0.11.2-r5-fbfb05455059`. The old daemon keeps serving.
4. Recheck the original commit; if the old daemon was running, stop it with
   the **original** checkout's controller (rc5/rc4 modules stop their own r4).
5. Fast-forward the same checkout to rc6. Restart/re-enable stays with the
   operator; starting now uses the rc6 controller and r5.

```sh
podman exec --interactive --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data \
  hermes-agent sh -eu < docs/agent-connect-rc6-update.sh
```

Keep the staging directory it prints. Then Reload Dashboard and resume only if
it was running before.

Capacity: r5 is a new release next to retained r4/r3/r2 (about 0.6 GB more
on a test host). The upstream installer needs at least **1536 MiB free**;
below that it returns `INSUFFICIENT_DISK` and the old service keeps running.
Never delete r4/r3/r2 to make room.

## Rollback: rc6 controller stops r5

[agent-connect-rc6-rollback.sh](agent-connect-rc6-rollback.sh), with
`AGENT_CONNECT_RC6_STAGE` set to the staging directory the update printed:

```sh
podman exec --interactive --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data \
  --env AGENT_CONNECT_RC6_STAGE=/opt/data/.agent-connect-rc6-prepare.XXXXXX \
  hermes-agent sh -eu < docs/agent-connect-rc6-rollback.sh
```

1. Requires the update's `complete` checkpoint, a clean checkout at the rc6
   commit recorded in that directory, and the previous commit as an ancestor
   (a shallow checkout is deepened first; otherwise `UNSHALLOW_FAILED` or
   `NOT_AN_ANCESTOR`, with nothing stopped or changed).
2. Finds the previous commit's own runtime (from its manifests) and requires
   the rc6 plugin's own `priorRuntimeDirectory()` to accept it: a prior lock
   rc6 knows, matching receipt, the managed package name and Paseo CLI/server
   `0.11.2`. Otherwise `RETAINED_RUNTIME_MISSING` (or
   `PREVIOUS_RUNTIME_UNKNOWN`): keep rc6 and restore from the cold backup.
   Nothing has been stopped or changed at that point.
3. If the daemon is running, stops it with the **rc6** controller (the r5
   daemon is only ever controlled by rc6 modules) and requires
   `daemon.running === false`.
4. Moves the checkout back with `git reset --keep <previous>`. Reload
   Dashboard **before** reading status (the status shown before the reload can
   still describe the stopped daemon), then start only if it was running: the
   previous controller starts its retained runtime. r5 stays on disk, so the
   update can be run again.

## Evidence

- Image CI (`tests/paseo-runtime-image.py`): rc3 checkout on the old image
  stops at `HOST_PAIR_MISMATCH`; on the candidate image the update prepares
  r5 (audit 0) and runs the upstream locked-runtime smoke and runtime
  fixtures; the rollback refuses without the retained previous runtime and
  with a wrong Paseo CLI version, then completes and keeps r5; the update
  then brings the same checkout back to rc6 (audit 0). The retained r3 in CI
  is a stand-in with exactly the files `priorRuntimeDirectory()` reads; no
  daemon is started there.
- Podman test host (local build of this branch before the woow4 tag bump,
  same baked host files; rc5 profile with a real r4): update rc5→rc6 prepared r5 before stopping r4, the container
  restart came back on r5 without a start request, rollback returned to rc5
  and started r4, a second update returned to r5, and an image that bakes the
  rc4 host refused the recipe with `HOST_PAIR_MISMATCH`. Pairing identity was
  unchanged throughout. Not covered: `scripts/upgrade.sh` with postgres/redis,
  a paired device and a model conversation.

## Pin

The recipes pin plugin tag `v0.1.5-rc.6`, commit `d16b7ec0` (the squash merge
of plugin PR #24). Its tree is the tree of the reviewed candidate `1afcf354`
that the test host and the earlier CI runs used, so the files are the same.
`tests/test-rc6-pin.py` (repo-checks) keeps `target=` equal to the commit the
tag points to and re-reads that commit's four host files and r5 runtime
manifests from GitHub on every run; if either ever differs, this is no longer
the reviewed rc6: review again.
