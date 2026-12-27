# Agent Connect rc6 on Hermes 0.23.6 (PENDING, not final)

> **Pending.** Plugin `0.1.5-rc.6` is not merged or tagged yet. Every commit
> pin below is the rc.6 candidate (plugin PR #24 head
> `1afcf35486ee3fa52900e200043f1eb20be6a5cf`). Do not run these recipes on a
> real profile until the finalize checklist at the end is done.

rc6 keeps the four host files of rc5 byte-for-byte, so the image that bakes
the rc5 host (see [rc5](agent-connect-rc5.md)) is also the rc6 host image; no
new host bytes are baked. rc6 changes only the plugin runtime:

| Item | rc5 | rc6 |
| --- | --- | --- |
| Runtime revision | `0.11.2-r4-6ed7631fdc1b` | `0.11.2-r5-fbfb05455059` |
| runtime/package.json | `5f91a066446222888afb2754c61a32f62bc2bd3befc4943a97eebdd06e5c6b54` | `6520125eede835611b0bef1fac5a1c01e5c39b0ad0d6c595ba7365c8c01dfd45` |
| runtime/package-lock.json | `6ed7631fdc1bcceb45c5e58602d223c2c29f981b1a07decbd5f469f614bbd380` | `fbfb054550590e629cb13dbf80aa98002d6bb674bf612687b0da9e2df5a4d8d7` |
| Changed overrides | — | `hono` 4.13.16 → 4.13.28, `@hono/node-server` 2.1.6 → 2.1.13 |

Why rc6 matters for Podman: the rc5 recipe requires `npm audit` of the
prepared runtime to report zero findings, and r4's `hono 4.13.16` now has an
indexed advisory (GHSA-fchq-xxfc-3c5m). The rc5/rc4 staged updates therefore
stop safely at their audit step today. r5 is expected to pass that gate again;
image CI already ran this recipe against the candidate with audit 0.

## Update: prepare r5 before stop

[agent-connect-rc6-update.sh](agent-connect-rc6-update.sh) follows the same
checked steps as the rc5 recipe, with the r5 pair and revision:

1. Service UID, existing profile, clean tracked checkout; fetch the exact rc6
   commit and require fast-forward from the current commit.
2. Export rc6 to a private staging directory; record the previous commit and
   its source archive; check both r5 manifest hashes; compare all four host
   files with the baked host (`HOST_PAIR_MISMATCH` otherwise).
3. Run the **staged rc6** controller's `prepare` against the same profile.
   Require exit 0, `installed === true`, and zero `npm audit` findings for
   `releases/0.11.2-r5-fbfb05455059`. The old daemon keeps serving.
4. Recheck the original commit; if the old daemon was running, stop it with
   the **original** checkout's controller (rc5/rc4 modules stop their own r4).
5. Fast-forward the same checkout to rc6. Restart/re-enable stays with the
   operator; starting now uses the rc6 controller and r5.

Capacity: r5 is a new release next to retained r4/r3/r2 (roughly 0.5–0.8 GB
more). The upstream installer needs at least **1536 MiB free**; below that it
returns `INSUFFICIENT_DISK` and the old service keeps running. Never delete
r4/r3/r2 to make room.

## Rollback: rc6 controller stops r5

[agent-connect-rc6-rollback.sh](agent-connect-rc6-rollback.sh), run with
`AGENT_CONNECT_RC6_STAGE` set to the staging directory the update printed:

1. Requires the update's `complete` checkpoint, a clean checkout at the rc6
   commit, and the previous commit as an ancestor.
2. Computes the previous commit's own runtime revision from its manifests and
   requires that retained release and its receipt to be present
   (`RETAINED_RUNTIME_MISSING` otherwise; then restore from the cold backup).
3. If the daemon is running, stops it with the **rc6** controller (the r5
   daemon is only ever controlled by rc6 modules) and requires
   `daemon.running === false`.
4. Moves the checkout back with `git reset --keep <previous>` and leaves the
   start to the operator (rc5 controller, retained r4). r5 stays on disk.

## Finalize checklist (after rc.6 is merged and tagged)

1. Read the commit `v0.1.5-rc.6` points to; confirm `host/` still equals rc5
   and both runtime hashes still equal the table above (otherwise review the
   lock again).
2. Replace `target` (update), `current` (rollback) and `TARGET` in
   `tests/paseo-runtime-image.py` with that commit; remove the PENDING headers.
3. Add a rollback phase to image CI (r5 stopped by rc6, previous source
   restored, retained r4 started) and exercise both recipes on a Podman test
   host.
4. Point README, `docs/agent-connect-rc5.md` "Next" section and the new-install
   command at rc6; add the CHANGELOG entry together with the next image tag and
   package version (required anyway before PR #26 can merge).
5. Non-author review, then owner merge.
