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
file. The registry remains a trusted owner selection, not signed remote input.
Descriptors repeat the existing attribution inventory without granting rights
or improving incomplete source/conversion history. Existing source licenses
still govern redistribution; MQ-9/Shahed attribution does not invent a CC-BY
version that is absent from the retained evidence.

Viz validates its supported GLB-2 embedded-only dependency profile and retains
the checked bytes with the registry snapshot. The HTTP route
`/api/viz/presentation/<body-digest>.glb` serves those same bytes to the actual
Three.js `GLTFLoader`; it never reopens a mutable file. Unknown digests return
404, and missing, mismatched or unsupported selected resources fail registry
loading rather than silently selecting another model. URI-bearing images or
buffers and unsupported decoder/other extensions are rejected even when the
body pin is valid. The format check is not mesh decoding: the existing renderer
still owns import, materials, geometry and visual fallbacks, not simulation
truth. The browser test imports all six snapshots with the shipped decoder.

Registry replacement is explicit: a successful load replaces the active
snapshot, failed loading leaves the earlier snapshot installed. Only currently
selected bodies are served; existing responses and frontend-cached meshes are
not retroactively revoked. An explicit `resource_mode: developer_preview`
(also the compatibility default for old registries without that field) retains
legacy locator/discovery behavior without resource-integrity claims. Procedural
visuals have no selected file. This adds no asset store, downloader, packaging
service, generic scene graph or authority over World geometry.
