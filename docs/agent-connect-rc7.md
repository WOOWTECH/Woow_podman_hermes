# Agent Connect rc7 on Hermes 0.23.6

> **PENDING until plugin `0.1.5-rc.7` is tagged.** The recipes pin the reviewed local candidate
> (branch `rc7-candidate-r55`, ws 8.23.4, runtime r6); nothing here is a release. After the tag:
> change `target=` (one line), drop the `TODO(rc.7-tag)` line and this notice.

Package `v0.23.6-quadlet.3` / image `v0.23.6-woow4` bakes the rc5 host files
(see [rc5](agent-connect-rc5.md)); `v0.23.6-quadlet.4` / `v0.23.6-woow5` and `v0.23.6-quadlet.5` / `v0.23.6-woow6` keep them. rc6 and rc7 keep those four host files
byte-for-byte, so the same image is the rc7 host image; no new host bytes are
baked. rc7 changes only the plugin runtime:

| Item | rc5 | rc6 | rc7 |
| --- | --- | --- | --- |
| Runtime revision | `0.11.2-r4-6ed7631fdc1b` | `0.11.2-r5-fbfb05455059` | `0.11.2-r6-5f7513d7a894` |
| runtime/package.json | `5f91a066…` | `6520125e…` | `9d619f25c54e32f3af39f8c25e5ec2313de4010376fcd61557fc0bd1803b773c` |
| runtime/package-lock.json | `6ed7631f…` | `fbfb0545…` | `5f7513d7a894d2acdebbd6086df3ec9087f6ca69588c908af3914002a710ecad` |
| Changed overrides | — | `hono` 4.13.16 → 4.13.28, `@hono/node-server` 2.1.6 → 2.1.13 | `ws` 8.23.0 → 8.23.4 |

Why rc7 matters for Podman: the recipes require `npm audit` of the prepared
runtime to report zero findings. r4's `hono 4.13.16` has an indexed advisory
(GHSA-fchq-xxfc-3c5m), and since 2026-12-31 the `ws 8.23.0` in r4 and r5 has
four indexed high-severity DoS advisories (GHSA-rx28-c24h-x234,
GHSA-w7p6-25gg-jppr, GHSA-8862-65x6-997w, GHSA-25qv-j4h4-x525). The rc5 and
rc6 staged updates therefore stop safely at their audit step
(`AUDIT_FINDINGS`). r6 (ws 8.23.4) passes that gate. This recipe replaces the
rc6 one; it works from an rc.4, rc.5 or rc.6 checkout.

**One pin.** The rc7 plugin commit is written once, as `target=` in
[agent-connect-rc7-update.sh](agent-connect-rc7-update.sh). The rollback
recipe reads it from the update's private staging directory, the image CI
reads it from the recipe, and `tests/test-rc7-pin.py` (repo-checks) compares
it with the `v0.1.5-rc.7` tag once published (until then: the reviewed
candidate), the four baked host files and both r6 manifest hashes
(`--plugin-source <clone>` reads them from a local plugin clone while the
candidate is not on GitHub). The commands below read it from your reviewed source
checkout of this repository.

## New installation

After the normal reviewed host-image installation, review plugin permissions,
then run as the Hermes service account with the profile's existing `HOME` and
`HERMES_HOME`, from this repository's checkout:

```sh
ref=$(sed -n 's/^target=//p' docs/agent-connect-rc7-update.sh)
podman exec --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data --workdir /opt/data \
  hermes-agent hermes plugins install WOOWTECH/hermes-paseo-plugin --ref "$ref" --enable
```

The explicit enable is for a consented new installation. Existing
installations use the staged update below and keep their enabled/disabled
choice.

## Update: prepare r6 before stop

First replace the host image with `v0.23.6-woow4` or later (current: `v0.23.6-woow6`) through the normal native
maintenance/backup procedure (`scripts/upgrade.sh`). On an image that still
bakes the rc4 host (`v0.23.6-woow2`, or any earlier tag) the recipe stops with
`HOST_PAIR_MISMATCH` before it prepares anything; the old plugin keeps running.

[agent-connect-rc7-update.sh](agent-connect-rc7-update.sh) follows the same
checked steps as the rc5 recipe, with the r6 pair and revision:

1. Service UID, existing profile, clean tracked checkout; fetch the exact rc7
   commit and require fast-forward from the current commit. A shallow checkout
   (what `hermes plugins install` leaves) is first deepened to its full history;
   only `.git` changes. Refusals are named and happen before anything is staged:
   `UNSHALLOW_FAILED`, `FETCH_FAILED`, `NOT_A_FAST_FORWARD`.
2. Export rc7 to a private staging directory; record the previous commit, the
   rc7 commit and the previous source archive; check both r6 manifest hashes;
   compare all four host files with the baked host (`HOST_PAIR_MISMATCH`
   otherwise).
3. Run the **staged rc7** controller's `prepare` against the same profile.
   Require exit 0, `installed === true`, and zero `npm audit` findings for
   `releases/0.11.2-r6-5f7513d7a894` (otherwise `PREPARE_FAILED` or
   `AUDIT_FINDINGS`). The old daemon keeps serving.
4. Recheck the original commit; if the old daemon was running, stop it with
   the **original** checkout's controller (rc6 modules stop their own r5,
   rc5/rc4 modules their own r4).
5. Fast-forward the same checkout to rc7. Restart/re-enable stays with the
   operator; starting now uses the rc7 controller and r6.

```sh
podman exec --interactive --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data \
  hermes-agent sh -eu < docs/agent-connect-rc7-update.sh
```

Keep the staging directory it prints. Then Reload Dashboard and resume only if
it was running before.

Capacity: r6 is a new release next to retained r5/r4/r3/r2 (about 0.6 GB more
on a test host). The upstream installer needs at least **1536 MiB free**;
below that it returns `INSUFFICIENT_DISK` and the old service keeps running.
Never delete r5/r4/r3/r2 to make room.

## Rollback: rc7 controller stops r6

[agent-connect-rc7-rollback.sh](agent-connect-rc7-rollback.sh), with
`AGENT_CONNECT_RC7_STAGE` set to the staging directory the update printed:

```sh
podman exec --interactive --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data \
  --env AGENT_CONNECT_RC7_STAGE=/opt/data/.agent-connect-rc7-prepare.XXXXXX \
  hermes-agent sh -eu < docs/agent-connect-rc7-rollback.sh
```

1. Requires the update's `complete` checkpoint, a clean checkout at the rc7
   commit recorded in that directory, and the previous commit as an ancestor
   (a shallow checkout is deepened first; otherwise `UNSHALLOW_FAILED` or
   `NOT_AN_ANCESTOR`, with nothing stopped or changed).
2. Finds the previous commit's own runtime (from its manifests) and requires
   the rc7 plugin's own `priorRuntimeDirectory()` to accept it: a prior lock
   rc7 knows (r5, r4, r3, r2), matching receipt, the managed package name and Paseo CLI/server
   `0.11.2`. Otherwise `RETAINED_RUNTIME_MISSING` (or
   `PREVIOUS_RUNTIME_UNKNOWN`): keep rc7 and restore from the cold backup.
   Nothing has been stopped or changed at that point.
3. If the daemon is running, stops it with the **rc7** controller (the r6
   daemon is only ever controlled by rc7 modules) and requires
   `daemon.running === false`.
4. Moves the checkout back with `git reset --keep <previous>`. Reload
   Dashboard **before** reading status (the status shown before the reload can
   still describe the stopped daemon), then start only if it was running: the
   previous controller starts its retained runtime. r6 stays on disk, so the
   update can be run again.

## Evidence

- rc7 (r55, 2027-01-01, local candidate; cluster1 throwaway Podman host, fake
  systemd with the real Quadlet units): woow6 with an rc.4 shallow install was
  updated with this recipe to rc7 (audit 0); the restart came back on r6 by
  itself with the pairing identity unchanged; rollback returned to rc.4 (r4).
  The Hermes 1.1.2 candidate image ran a fresh rc7 install on the legacy
  dashboard. Not yet in image CI (the candidate commit is not on GitHub).
- Earlier rc6 evidence (same recipe steps, r5 instead of r6):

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

Until plugin `v0.1.5-rc.7` is tagged, the recipes pin the reviewed local
candidate `50acce81` (one commit on top of tag `v0.1.5-rc.6`, `d16b7ec0`: the
`ws` override, root version r6, `PRIOR_RELEASES` gains r5, version
`0.1.5-rc.7`, tests and docs; `host/` unchanged). `tests/test-rc7-pin.py`
keeps `target=` equal to that candidate while the tag is absent and to the
tagged commit afterwards, and re-reads its four host files and r6 runtime
manifests on every run; if either ever differs, this is no longer the reviewed
rc7: review again.

Previous rc6 pin: plugin tag `v0.1.5-rc.6`, commit `d16b7ec0` (the squash
merge of plugin PR #24).
