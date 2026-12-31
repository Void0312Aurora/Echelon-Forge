# Static presentation resource (v1)

This Content-owned contract verifies one explicitly selected visual asset's
metadata and raw bytes. Its trusted-descriptor preflight remains available for
authoring/import tools; a strict consumer can additionally pin the selected
descriptor independently. The actual product owns file selection, format validation, import,
rendering, and license/provenance decisions.

## Descriptor

Use a UTF-8 JSON object with precisely these fields. Each nested object is
closed as well; duplicate or missing keys fail validation.

| Object | Fields |
| --- | --- |
| Root | `schema_version` (`ef.presentation-resource.v1`), `key`, `owner_ref`, `content`, `compatibility`, `provenance` |
| `key` | `namespace`, `local_id`, `exact_version` |
| `content` | `profile` (`raw-file-sha256.v1`), `digest` (64 lowercase hexadecimal characters), `size_bytes` (positive integer, not boolean) |
| `compatibility` | `media_type`, `format_version` |
| `provenance` | `source_ref`, `license` |

All other fields are nonempty strings without surrounding whitespace or NUL;
text is preserved exactly, without normalization. The exact version is
required. The Content owner reuses Composition's declaration key, declaration
and content pin, plus the raw byte fact operation. Content owns this descriptor
profile and its selection policy, not a shared registry or runtime admission
mechanism.

## Python interface

`parse_presentation_resource(document)` accepts JSON text or UTF-8 bytes and
returns a frozen `PresentationResource`. Its declaration is of kind
`presentation.visual_asset`, has the explicit owner, exact content pin, and
payload ordinal zero.

`verify_presentation_resource(resource, data, *, expected_key,
expected_owner_ref, expected_media_type, expected_format_version)` requires
the caller to supply those expectations independently of the descriptor.
A digest-valid asset with the wrong key, owner, or compatibility is not the
selected resource. The verifier checks the entire immutable byte body and
declared size. Success returns `VerifiedPresentationResource` containing
the resource and the identical byte object, allowing the actual consumer to
use the verified data without fetching it again. Invalid input or mismatch
raises `ValueError`.

`verify_selected_presentation_resource(descriptor_bytes, data, *,
expected_descriptor_pin, expected_key, expected_owner_ref, expected_media_type,
expected_format_version)` checks the independently selected descriptor raw-byte
pin before parsing, then calls the same existing identity/body/compatibility
verifier. A same-key/version reissue of both descriptor and body does not match
the earlier selection. The returned immutable body is used directly rather than
reopening a path. The descriptor pin establishes selected content identity, not
publisher trust, rights or simulation authority. The trusted-descriptor API and
CLI retain their original opt-in semantics and cannot claim this independent
descriptor selection by themselves.

The declared compatibility is only a comparison of exact metadata. It does
not parse or validate a GLB, guarantee renderer compatibility, grant execution
authority, or establish a signature, license validity, or provenance trust.
The source reference is passive text; it never selects a local path or network
resource.

## Command line

Supply trusted, explicitly selected local files and independent expectations:

```sh
python -m python.content.presentation_resource verify \
  --manifest /path/to/lamp.presentation-resource.json \
  --asset /path/to/lamp.glb \
  --namespace reference_room.assets \
  --local-id lamp \
  --version 1 \
  --owner-ref reference_room.art \
  --media-type model/gltf-binary \
  --format-version 2.0
```

On success stdout contains deterministic JSON with status `verified` and the
descriptor fields. On failure the process exits nonzero and reports the error
to stderr. Files are read once from the selected paths; no source reference is
opened. The command verifies content at that read, not a subsequent independent
file load. For a consumer requiring verified immutable bytes, use the Python
return value instead. This module neither replaces nor changes existing
resource loaders, format importers, the EF Kernel, or persistent schemas.

## Owner-side authoring

`create_presentation_resource(data, *, key, owner_ref, media_type,
format_version, source_ref, license)` issues the existing v1 descriptor for
the explicitly selected immutable bytes. It derives the SHA-256 and byte
count; every other declaration is supplied by the author. The author still
owns any source selection, transformation, interpretation or rights decision.

`encode_presentation_resource(resource)` returns deterministic UTF-8 JSON
without a trailing newline. This encodes the existing descriptor; it does not
define a new descriptor digest or replace the body content pin. The original
reader continues to accept valid v1 JSON irrespective of its whitespace or
field order.

Generate a descriptor for a local ordinary visual asset:

```sh
python -m python.content.presentation_resource describe \
  --asset /path/to/lamp.glb \
  --namespace reference_room.assets --local-id lamp --version 1 \
  --owner-ref reference_room.art --media-type model/gltf-binary \
  --format-version 2.0 --source-ref editable-lamp-source --license CC0-1.0 \
  > /path/to/lamp.presentation-resource.json
```

The separate `verify` command above supplies independently selected
expectations and checks the returned descriptor against the selected body.
The authoring command reads the body once and never opens the source reference;
the result is a measurement of the chosen bytes, not proof of their derivation
or provenance trust.

## Actual Viz consumption

The unified Viz product's default asset registry explicitly selects strict
resources for its six shipped GLBs. Registry choices include independent
descriptor pins, exact keys/versions and owners; body and descriptor locators are
resolved from the selected registry, never from a competing current-directory
file. The application pins the shipped `default.json` raw bytes in
`DEFAULT_ASSET_REGISTRY_PIN`. Change that selection explicitly when changing the
registry; the pinned JSON and descriptors use byte-preserving Git attributes.
This is an owner selection, not signed remote input.

A custom Viz profile can select `"asset_registry": "registry.json"` and
`"asset_registry_pin": {"profile": "raw-file-sha256.v1", "digest": "…"}`.
Supply the 64 lowercase hexadecimal digits selected independently by that
profile's owner. A relative pinned locator belongs to the profile directory.
The profile and the asset picker must both satisfy this pin until the profile is
cleared or replaced; developer preview cannot satisfy it. An unpinned custom
strict registry still selects its descriptors exactly but is itself trusted by
the caller. Discovery is not admission. `registry_pin` reports the bytes parsed;
`registry_pin_verified` distinguishes a checked independent choice from a mere
observation. Neither field alone authenticates the author or grants rights.

One exact key cannot select conflicting descriptor bytes in one registry. Two
keys may legitimately select the same GLB. Source and license declarations belong to the
selected entry, not the shared body. The browser does not fetch source references.

The [source-tree credit check](../../tests/viz/test_visual_asset_references.py)
compares each of the six selected GLBs' embedded `asset.extras` with its
descriptor, local attribution and [third-party notice](../../THIRD_PARTY_NOTICES.md#3d-models).
MQ-9 and Shahed use `exact_version: "2"` for the corrected CC-BY-4.0 metadata,
also recorded in the [retired packages](../../examples/viz/web_viz/static/assets/audit_ledger.md).
The schema remains v1. The body digests and URLs are unchanged, but the exact
keys and raw descriptor pins change together. Version 1 readers still accept
their original bytes with the original selections; a mismatched pair fails.
Checked-in descriptor files include a final LF in their raw pin. A license
declaration is neither conversion history nor a release approval.

Viz validates its supported GLB-2 embedded-only dependency profile and retains
the checked bytes with the registry snapshot. The HTTP route
`/api/viz/presentation/<body-digest>.glb` serves those same bytes to the actual
Three.js `GLTFLoader`; it never reopens a mutable file. Unknown digests return
404, and missing, mismatched or unsupported selected resources fail registry
loading rather than silently selecting another model. URI-bearing images or
buffers and unsupported decoder/other extensions are rejected even when the
body pin is valid. The format check is not mesh decoding: the existing renderer
still owns import, materials, geometry and visual fallbacks, not simulation
truth. [Browser tests](../../tests/viz/test_spectator_browser.py) exercise
all six shipped selections through the decoder and actual WebGL draw calls.

Each `viz_app_status` carries a manager-local `status_revision` assigned before
resource discovery. The browser applies only newer snapshots on that connection,
so late status messages cannot roll back the session, profile, geometry or model
selection. The matching `viz_session_status` is a compatibility copy, not another
update. Disconnect resets the ordering for a new manager.

Registry replacement is explicit. A failed server selection leaves the prior
registry and its `load_generation` intact. Each successful selection advances
that manager-local counter, even for identical content. `snapshot_id` describes
the selection excluding the display locator, raw registry receipt and counter. Status and HTTP metadata
are detached from the retained bodies. Clearing a profile restores the default
registry and retires HTTP access to bodies no longer selected; it does not
erase returned bytes from other clients.

For strict entries the [renderer](../../examples/viz/web_viz/static/js/registry-model.js)
uses Fetch integrity with the selected digest, then gives that response buffer
to `GLTFLoader.parseAsync`. Only local blob dependencies for embedded images
are expected. A transport/integrity error, failed embedded image load or missing
mesh leaves a procedural marker and an error in the unit list. This is a local
rendering failure, not a rollback of the server's successful selection. Repeated
status messages do not retry; explicitly reloading the same selection retries
failed/pending bodies while preserving healthy strict models. A changed
selection detaches the prior mesh immediately. Decode completion updates matching
units even when paused. Retired requests cannot populate newer cache entries.
Unit clones own transforms; the selected model owns shared GPU resources.

An explicit `resource_mode: developer_preview`
(also the compatibility default for old registries without that field) retains
legacy locator/discovery behavior without resource-integrity claims. Explicit
reload reads mutable preview locators again. Procedural
visuals have no selected file. This adds no asset store, downloader, packaging
service, generic scene graph or authority over World geometry.
