# Official Hermes Mobile notification acceptance

Hermes Mobile, Agent Connect/Paseo and Smart's `woowtechPush` are separate
contracts. The [official Mobile guide](https://hermesagent.com/docs/user-guide/mobile)
describes `hermes-mobile-app-connector`, device pairing and encrypted push
previews. Its notification delivery platform is `push`, including routine
and webhook `deliver: push`. A successful Smart `server_info` response
does not establish this connector's availability or delivery.

## Catalog and default behavior

At core commit `a6d60eda2aa6d0bf59189a79647ca8e35600a141`, the bundled catalog
does not contain `hermes-mobile-app-connector.yaml`. It contains the
separate community `hermes-mobile` adapter, whose listener is unrelated.
Do not substitute it for the official connector.

The pinned core reads a live catalog and merges it with the bundled
fallback. Its default-plugin machinery admits `default: true` entries
from the official/verified tiers, subject to compatibility and the user's
lazy-install policy. This permits the official connector to arrive through
the current live catalog on 0.23.6; a successful core update alone cannot
prove installation when the catalog is unavailable or cached differently.

The public catalog observed during this audit names the official
`NousResearch/hermes-official-plugins` connector at
`104633dfa7e0f3a8e9fe20462ddc7dd3f16c0060`, version `2.0.4`, with
`requires_hermes: >=0.23.6`, `tier: official` and `default: true`.
Parent integration must reconcile that pin with the accepted catalog and
plugin candidate. This Podman patch installs no connector manually.

The source tests exercise default admission, denied lazy installs,
previous disable/removal and a failed download. They create no pairing or
device grants. Keep existing plugin installation records, pairing data,
per-profile request queues and user choices through upgrade. A removed or
disabled default is not authorization to reinstall or enable it.

## Existing Podman port arrangement

The Quadlet publishes the authenticated dashboard at container port
`9119`, the API at `8642`, and the webhook receiver at `8644`. It does not
publish Webapp port `9120`. The pinned dashboard mounts plugin routes at
`/api/plugins/<plugin-name>/` and applies dashboard authentication before
plugin dispatch. CI verifies an anonymous request to the official
connector prefix is refused on that existing dashboard listener.

The official connector's documented dashboard API prefix can therefore
use the existing dashboard transport when an enabled compatible plugin
mounts there. That is a route-hosting assessment, not proof that the
Mobile app's complete connection/authentication/Webapp flow works through
the existing URL. Current Mobile instructions use the gateway Webapp
listener at `9120`. Parent acceptance must test the app's exact endpoints
and existing authentication before deciding whether a separately reviewed
proxy arrangement is needed. This change adds no port, listener, auth
bypass, Nous identity or automatic pairing.

## Separate acceptance records

Server acceptance must record the accepted catalog/plugin SHA, install and
enable state, authenticated status and pairing endpoints on the actual
URL, existing pairing preservation, and the send-only `push` platform.
Use a task-owned routine/webhook delivery to verify submission/result
handling. Verify that unpaired or unconfigured state remains inactive,
that device access starts without grants, and that encrypted-preview
unavailability yields a content-free alert. Use the established connector
implementation; do not alter its cryptography.

Phone acceptance must separately record notification permission, explicit
pairing, an app test notification and observed routine/webhook delivery.
Do not enable Calendar, Health, Contacts, location or other device access
to test notifications. Until the user's app is identified and parent
integration completes those checks, official Mobile delivery is pending.
