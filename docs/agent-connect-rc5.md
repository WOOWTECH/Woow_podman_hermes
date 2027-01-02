# Agent Connect rc5 on Hermes 0.23.6

This follow-up bakes the canonical host files of released plugin `0.1.5-rc.5`
into the image, shipped as package `v0.23.6-quadlet.3` / image
`v0.23.6-woow4` (a new tag, because `scripts/build-image.sh` and `upgrade.sh`
never rebuild an image whose tag already exists on a host). The plugin update
for existing installations is the [rc7 recipe](agent-connect-rc7.md): the rc5
recipe below stops at its own audit gate (r4's `hono 4.13.16` has an indexed
advisory) and is kept for reference.
Hermes core remains `a6d60eda2aa6d0bf59189a79647ca8e35600a141` and the official
base index remains `sha256:0baca7f8fc79c3cac0b06d3537e8d2e98b5ee1283f2d7d73a763d42cabfa579b`.
The published `v0.23.6-quadlet.1` / `v0.23.6-woow2` identity stays intact.

All four baked host files are the canonical bytes of released plugin
`0.1.5-rc.5`, commit `862c154e49e3f43efbfc339aca8b348eb0c3d09e`. Relative to rc4
(`1636226611225372090017deb583e4c3c9607bc8`) only `dashboard_control.py` changes
(SHA-256 `10a3e345b62e8ebf046aeef337f1d24f636de8ac33886bd6cd1b21b1a65f6221`):
actions that turn the plugin off (Stop, Disable, Delete) are also
accepted when the browser's own Fetch Metadata attests a same-origin request,
so a dashboard opened from the public URL can switch Agent Connect off without
`HERMES_PASEO_EXTRA_ORIGIN`. Every other route keeps the rc4 origin rules. The
Home Assistant Ingress proof in the same file stays inactive in this image (it
never sets `HERMES_PASEO_INGRESS_PROOF_FILE`). The launcher (SHA-256
`5f21791f51db6a44233e4817cf7cfe733b7851e08dcc6c99dddcfc59918e8bf1`) and the other
two host modules are unchanged, so native `--run-module` forwarding and PM
bootstrap before the Dashboard import behave as in rc4.
`container/vendor/paseo/PROVENANCE.json` records the direct source; no custom
host-code diff is applied.

The optional plugin uses Paseo CLI/server **0.11.2**, runtime
`0.11.2-r4-6ed7631fdc1b`, unchanged from rc4. Its reviewed pair is:

| File | SHA-256 |
| --- | --- |
| runtime/package.json | `5f91a066446222888afb2754c61a32f62bc2bd3befc4943a97eebdd06e5c6b54` |
| runtime/package-lock.json | `6ed7631fdc1bcceb45c5e58602d223c2c29f981b1a07decbd5f469f614bbd380` |

This source change does not install or enable an optional plugin, change
consumer admission, or rotate credentials. A consumer's existing allow-list
and admission ledger must approve this exact host/runtime pair. Stop on a
rejection and obtain its normal reviewed admission; preserve all enforcement
variables and records. Never substitute a manifest, receipt, source hash or
runtime version to make admission succeed.

## New installation

After the normal reviewed host-image installation, review plugin permissions.
Run as the Hermes service account, using the intended profile's existing
`HOME` and `HERMES_HOME`:

```sh
podman exec --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data --workdir /opt/data \
  hermes-agent hermes plugins install WOOWTECH/hermes-paseo-plugin \
  --ref 862c154e49e3f43efbfc339aca8b348eb0c3d09e --enable
```

The explicit enable is for a consented new installation. Re-running install
does not update an existing checkout; existing installations use the staged
procedure below and retain their enabled/disabled choice.

## Existing installation: prepare before stop

Handle one profile at a time. Keep its normal recoverable cold backup, existing
checkout, data, pairing/identity, selected target and old image through the
authorized rollback window. Host image replacement follows the separate native
maintenance/backup procedure. This plugin procedure runs after the reviewed
image with the rc5 host is available; it verifies all four baked host bytes before preparing.

Check capacity on the profile's actual filesystem before creating the staging
copy or preparing runtime. The canonical installer requires **1536 MiB free**
for new-runtime/install-cache peak; budget source staging and extra temporary
copies separately, and account for retained r3/r2 already on disk. From rc4
the runtime is already prepared, so `prepare` only re-verifies it. Report the
next operation's additional space and retained total separately. On pi1 follow
the storage guard and use approved remote capacity; do not install runtimes there.

The [operator recipe](agent-connect-rc5-update.sh) performs these checked steps:

1. Require the service UID, existing profile and clean tracked plugin checkout.
   Fetch the exact full rc5 commit and require a fast-forward relationship.
2. Export candidate source to a private sibling staging directory. Retain the
   previous commit and its source archive there. Check the reviewed runtime
   hashes and compare all four candidate host files with the baked host.
3. Invoke candidate `node bin/control.mjs prepare` with `{}` on stdin against
   the **same** profile/state/runtime locations. Require exit 0 and JSON
   `installed === true`, then require a normal audit of that exact prepared
   runtime to return exit 0 and zero findings. The original plugin source remains
   active during preparation. Admission, install, audit or disk failures stop here; the old
   daemon and its checkout stay untouched.
4. Recheck original HEAD/cleanliness. If the old daemon was running, stop it
   with the original checkout's controller and require `daemon.running === false`.
   An already stopped/disabled installation is not started or re-enabled.
5. Fast-forward the **same checkout** to rc5. Reload Dashboard and inspect
   health, version, chosen target and identity. Resume only if previously
   running and explicitly intended. Keep private receipts and staging source.

From this reviewed source checkout, execute the recipe inside the container:

```sh
podman exec --interactive --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data \
  hermes-agent sh -eu < docs/agent-connect-rc5-update.sh
```

For a named profile, replace `HERMES_HOME` with that profile's existing home
and keep the service account/environment. Preserve any explicitly configured
state/runtime locations. The recipe does not unset or bypass ledger/admission
variables. It does not use `plugins install --force`, replace `.git/config`,
reset the checkout, or create a new installation identity. Never remove
rollback/runtime data merely to make the preparation fit.

## Rollback

Stop r4 using the **rc5** (or rc4) controller first, and verify stopped state. An rc3
controller must not control an r4 daemon. With a clean tracked tree, use the
retained previous source commit/archive through the reviewed rollback process
without forcing checkout replacement, and start its retained r3 only when the
previous enabled/running choice calls for it. Keep r3 and r2 runtime receipts,
modules, server keys, pairing data, target configuration and backups until the
retention condition is met. A whole-image rollback uses the pre-upgrade cold
backup and previous source/image as described in [the core guide](upgrade-0.23.6.md).

## Evidence boundaries

CI exercises old-woow1 launcher negative controls, actual native module
arguments/stdin/stdout, PM initialization before the Dashboard import starts,
fresh image behavior, and woow1→woow2 upgrade/restart/cold-restore with the
existing session preserved. Runtime preparation checks use owned CI data and
the normal canonical installer. Published upstream rc4/rc5 locked-runtime/audit
evidence identifies the exact pair above. No actual Podman host, device pairing
or end-to-end model conversation is claimed. Hermes Mobile and Smart push remain
separate contracts; this change implements neither.

## Next: rc6

Plugin `0.1.5-rc.6` (Hono security refresh) keeps these four host bytes but
changes the runtime to `0.11.2-r5-fbfb05455059` (new `runtime/package.json` and
`runtime/package-lock.json`). Do not point this recipe at rc6 by editing the
target alone: rc6 had its own reviewed update and rollback recipes, now replaced by
[rc7](agent-connect-rc7.md) (ws 8.23.4, runtime r6 prepared before stop; the rc7 controller stops r6;
r5/r4/r3/r2 stay retained).
