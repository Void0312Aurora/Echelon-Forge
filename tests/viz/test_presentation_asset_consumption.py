"""Actual Viz registry and HTTP consumption of a pinned immutable GLB selection."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import struct
import zlib

from flask import Flask
import pytest

from examples.viz.app.asset_registry import list_asset_registries, load_asset_registry
from examples.viz.app.presentation_assets import asset_url, register_presentation_route
from python.composition.declarations import DeclarationKey
from python.content.presentation_resource import create_presentation_resource, encode_presentation_resource

ROOT = Path(__file__).resolve().parents[2]


def _glb(**changes):
    document = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{}]}
    document.update(changes)
    payload = json.dumps(document).encode("utf-8")
    payload += b" " * (-len(payload) % 4)
    return struct.pack("<4sIIII", b"glTF", 2, 20 + len(payload), len(payload), 0x4E4F534A) + payload


def _textured_triangle(name, width):
    """One authored mesh and a 1x1 embedded RGBA image, no external files."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"\0\xff\x80\x40\xff")) + chunk(b"IEND", b""))
    binary = struct.pack("<15f", 0, 0, 0, width, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1) + png
    header = _glb(
        nodes=[{"name": name, "mesh": 0}], buffers=[{"byteLength": len(binary)}],
        bufferViews=[{"buffer": 0, "byteLength": 36}, {"buffer": 0, "byteOffset": 36, "byteLength": 24},
                     {"buffer": 0, "byteOffset": 60, "byteLength": len(png)}],
        accessors=[{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                    "min": [0, 0, 0], "max": [width, 1, 0]},
                   {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"}],
        images=[{"bufferView": 2, "mimeType": "image/png"}], textures=[{"source": 0}],
        materials=[{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        meshes=[{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 0}]}],
    )
    binary += b"\0" * (-len(binary) % 4)
    return (header[:8] + struct.pack("<I", len(header) + 8 + len(binary)) + header[12:]
            + struct.pack("<II", len(binary), 0x004E4942) + binary)


def _selection(tmp_path, *, data=None, local_id="selected", source="test-authored"):
    data = _glb() if data is None else data
    resource = create_presentation_resource(
        data, key=DeclarationKey("viz.tests", local_id, "1"), owner_ref="tests.viz",
        media_type="model/gltf-binary", format_version="2.0", source_ref=source,
        license="Apache-2.0",
    )
    descriptor = encode_presentation_resource(resource)
    (tmp_path / "asset.glb").write_bytes(data)
    (tmp_path / "selected.presentation-resource.json").write_bytes(descriptor)
    document = {
        "name": "selected", "resource_mode": "strict",
        "entries": [{"id": "selected", "visual": {
            "asset_path": "asset.glb",
            "resource": {
                "descriptor_path": "selected.presentation-resource.json", "body_path": "asset.glb",
                "descriptor_pin": {"profile": "raw-file-sha256.v1", "digest": hashlib.sha256(descriptor).hexdigest()},
                "key": {"namespace": "viz.tests", "local_id": local_id, "exact_version": "1"},
                "owner_ref": "tests.viz",
            },
        }}],
    }
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path, document, data


def test_strict_registry_cwd_independent_and_http_serves_retained_bytes(tmp_path, monkeypatch):
    registry_path, _, data = _selection(tmp_path)
    other = tmp_path / "other-cwd"
    other.mkdir()
    (other / "asset.glb").write_bytes(b"unrelated")
    first = load_asset_registry(str(registry_path))
    monkeypatch.chdir(other)
    second = load_asset_registry(str(registry_path))
    assert first == second
    selected = next(iter(first.verified_assets.values()))
    assert selected.data == data
    with pytest.raises(TypeError):
        first.verified_assets["not-an-admitted-pin"] = selected
    # Both locator contents may change or disappear after this selection. The
    # actual HTTP owner uses the old immutable selection, not the path again.
    (tmp_path / "asset.glb").write_bytes(b"replaced")
    (tmp_path / "selected.presentation-resource.json").unlink()
    app = Flask(__name__)
    register_presentation_route(app, first.verified_assets.get)
    client = app.test_client()
    response = client.get(asset_url(selected))
    assert response.status_code == 200 and response.data == data
    assert response.content_type == "model/gltf-binary"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get(asset_url(selected), headers={"If-None-Match": response.headers["ETag"]}).status_code == 304
    assert client.get("/api/viz/presentation/" + "0" * 64 + ".glb").status_code == 404
    assert client.get("/api/viz/presentation/not-a-pin.glb").status_code == 404
    with pytest.raises(FileNotFoundError):
        load_asset_registry(str(registry_path))


@pytest.mark.parametrize("change", ["body", "descriptor", "coordinated", "wrong-key", "wrong-owner", "wrong-profile"])
def test_strict_registry_rejects_changed_or_wrong_selection(tmp_path, change):
    path, document, _ = _selection(tmp_path)
    selection = document["entries"][0]["visual"]["resource"]
    if change == "body":
        (tmp_path / "asset.glb").write_bytes(_glb(generator="changed"))
    elif change in ("descriptor", "coordinated"):
        if change == "coordinated":
            _, changed, _ = _selection(tmp_path, data=_glb(generator="changed"))
            assert selection["descriptor_pin"] != changed["entries"][0]["visual"]["resource"]["descriptor_pin"]
        else:
            descriptor = tmp_path / "selected.presentation-resource.json"
            descriptor.write_bytes(descriptor.read_bytes() + b" ")
    elif change == "wrong-key":
        selection["key"]["exact_version"] = "2"
    elif change == "wrong-owner":
        selection["owner_ref"] = "different.owner"
    else:
        selection["descriptor_pin"]["profile"] = "different-profile"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError):
        load_asset_registry(str(path))


@pytest.mark.parametrize("changes", [
    {"buffers": [{"uri": "outside.bin", "byteLength": 12}]},
    {"images": [{"uri": "data:image/png;base64,AAAA"}]},
    {"extensionsUsed": ["KHR_draco_mesh_compression"]},
    {"extensionsRequired": ["unknown.extension"]},
    {"meshes": [{"primitives": [{"extensions": {"KHR_draco_mesh_compression": {"bufferView": 0}}}]}]},
])
def test_strict_registry_rejects_unpinned_transitive_dependency_even_with_valid_pin(tmp_path, changes):
    path, _, _ = _selection(tmp_path, data=_glb(**changes))
    with pytest.raises(ValueError, match="unsupported"):
        load_asset_registry(str(path))


@pytest.mark.parametrize("change", ["escape", "missing", "duplicate", "malformed", "absent-selection"])
def test_strict_registry_refuses_incomplete_or_ambiguous_input(tmp_path, change):
    path, document, _ = _selection(tmp_path)
    visual = document["entries"][0]["visual"]
    if change == "escape":
        visual["resource"]["body_path"] = "../outside.glb"
    elif change == "missing":
        (tmp_path / "asset.glb").unlink()
    elif change == "duplicate":
        document["entries"].append(copy.deepcopy(document["entries"][0]))
    elif change == "malformed":
        document["entries"].append(None)
    else:
        del visual["resource"]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises((ValueError, FileNotFoundError)):
        load_asset_registry(str(path))


def test_preview_mode_retains_legacy_locator_behavior_without_resource_claim(tmp_path):
    path, document, _ = _selection(tmp_path)
    document["resource_mode"] = "developer_preview"
    del document["entries"][0]["visual"]["resource"]
    path.write_text(json.dumps(document), encoding="utf-8")
    result = load_asset_registry(str(path))
    assert result["resource_mode"] == "developer_preview"
    assert not result.verified_assets
    assert not result["entries"][0]["visual"]["asset_path"].startswith("/api/viz/presentation/")


def test_default_registry_selects_real_shipped_bodies_and_does_not_list_descriptors():
    loaded = load_asset_registry()
    assert loaded["resource_mode"] == "strict"
    assert len(loaded.verified_assets) == 6
    assert all(selected.data[:4] == b"glTF" for selected in loaded.verified_assets.values())
    assert all(
        not row["path"].endswith(".presentation-resource.json")
        for row in list_asset_registries([str(ROOT / "examples/viz/assets/registry")])
    )


def test_shipped_profile_uses_owner_registry_with_colliding_cwd(tmp_path, monkeypatch):
    from examples.viz.app.profile_loader import load_viz_profile

    profile = ROOT / "examples/viz/profiles/naval_csg_s0_ford_mirror_replay.json"
    selected = load_viz_profile(str(profile))
    first = load_asset_registry(selected["asset_registry"])
    collision = tmp_path / "examples/viz/assets/registry/default.json"
    collision.parent.mkdir(parents=True)
    collision.write_text('{"resource_mode":"developer_preview","entries":[]}', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    same = load_viz_profile(str(profile))
    second = load_asset_registry(same["asset_registry"])
    assert same["asset_registry"] == selected["asset_registry"]
    assert second["resource_mode"] == "strict" and len(second.verified_assets) == 6
    assert second["snapshot_id"] == first["snapshot_id"]
    assert load_asset_registry("examples/viz/assets/registry/default.json")["resource_mode"] == "strict"
    # Deliberate external/developer selection remains supported, not demotion.
    custom = tmp_path / "custom-profile.json"
    custom.write_text(json.dumps({"scenario": "local.json", "asset_registry": str(collision)}))
    preview = load_viz_profile(str(custom))
    assert load_asset_registry(preview["asset_registry"])["resource_mode"] == "developer_preview"


def test_listed_registries_load_the_file_they_name_from_any_cwd(tmp_path, monkeypatch):
    shipped = list_asset_registries()
    assert "examples/viz/assets/registry/default.json" in [row["path"] for row in shipped]
    collision = tmp_path / "examples/viz/assets/registry/default.json"
    collision.parent.mkdir(parents=True)
    collision.write_text(
        '{"name":"my-local-preview","resource_mode":"developer_preview","entries":[]}', encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    # The shipped list belongs to the repository, not to a same-named local tree.
    assert list_asset_registries() == shipped
    assert list_asset_registries([]) == []
    for row in shipped:
        loaded = load_asset_registry(row["path"])
        assert (loaded["path"], loaded["name"]) == (row["path"], row["name"])
    # A custom root may be relative, but what it advertises is not.
    (custom,) = list_asset_registries(["examples/viz/assets/registry"])
    assert custom["path"] == str(collision)
    monkeypatch.chdir(tmp_path.parent)
    loaded = load_asset_registry(custom["path"])
    assert (loaded["path"], loaded["name"]) == (custom["path"], "my-local-preview")
    assert loaded["resource_mode"] == "developer_preview" and not loaded.verified_assets
    assert custom["path"] not in {row["path"] for row in shipped}


def test_registry_replacement_same_path_name_and_count_has_new_snapshot(tmp_path):
    path, _, _ = _selection(tmp_path)
    first = load_asset_registry(str(path))
    _selection(tmp_path, data=_glb(generator="next exact release"))
    second = load_asset_registry(str(path))
    assert (first["path"], first["name"], len(first["entries"])) == (
        second["path"], second["name"], len(second["entries"]),
    )
    assert first["snapshot_id"] != second["snapshot_id"]
    assert first["entries"][0]["visual"]["asset_path"] != second["entries"][0]["visual"]["asset_path"]


def test_registry_rejects_duplicate_selection_fields(tmp_path):
    path, _, _ = _selection(tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace(
        '"resource_mode": "strict"', '"resource_mode": "strict", "resource_mode": "developer_preview"',
    ), encoding="utf-8")
    with pytest.raises(ValueError):
        load_asset_registry(str(path))


def test_server_lists_the_active_custom_registry_under_its_loaded_path(tmp_path, monkeypatch):
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    from examples.viz.app.server import build_arg_parser, create_app

    monkeypatch.chdir(tmp_path)
    app, _, manager = create_app(build_arg_parser().parse_args([]))
    client = app.test_client()

    def rows():
        return {row["path"]: row["name"] for row in client.get("/api/viz/asset_registries").json["asset_registries"]}

    shipped = rows()
    assert manager.asset_registry["path"] in shipped
    path, _, _ = _selection(tmp_path)
    manager.load_asset_registry_only(str(path))
    active = client.get("/api/viz/assets").json["asset_registry"]
    assert rows() == {**shipped, active["path"]: active["name"]}
    # Selecting the advertised row again loads the same registry.
    manager.load_asset_registry_only(active["path"])
    assert manager.asset_registry["snapshot_id"] == active["snapshot_id"]
    manager.clear_profile_selection()
    assert rows() == shipped


def test_real_server_and_manager_handoff_delivers_same_body_without_native_session(tmp_path):
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    from examples.viz.app.server import build_arg_parser, create_app

    app, _, manager = create_app(build_arg_parser().parse_args([]))
    path, _, data = _selection(tmp_path)
    manager.load_asset_registry_only(str(path))
    selected = next(iter(manager.asset_registry.verified_assets.values()))
    (tmp_path / "asset.glb").write_bytes(b"changed after admission")
    assert app.test_client().get(asset_url(selected)).data == data
    with pytest.raises(ValueError):
        manager.load_asset_registry_only(str(path))
    assert app.test_client().get(asset_url(selected)).data == data
    manager.clear_profile_selection()
    assert app.test_client().get(asset_url(selected)).status_code == 404
    assert manager.session is None


def test_manager_publishes_detached_selection_and_retries_only_after_success(tmp_path):
    from examples.viz.app.server import build_arg_parser, create_app

    app, _, manager = create_app(build_arg_parser().parse_args([]))
    path, _, data = _selection(tmp_path)
    manager.load_asset_registry_only(str(path))
    first = app.test_client().get("/api/viz/assets").json["asset_registry"]
    status = manager.status_payload()["asset_registry"]
    assert status == first
    status["entries"][0]["visual"]["asset_path"] = "unrelated"
    assert manager.status_payload()["asset_registry"] == first
    (tmp_path / "asset.glb").write_bytes(b"wrong")
    with pytest.raises(ValueError):
        manager.load_asset_registry_only(str(path))
    assert manager.status_payload()["asset_registry"] == first
    (tmp_path / "asset.glb").write_bytes(data)
    manager.load_asset_registry_only(str(path))
    second = manager.status_payload()["asset_registry"]
    assert second == {**first, "load_generation": first["load_generation"] + 1}
    assert app.test_client().get("/api/viz/assets").json["asset_registry"] == second


def _raw_pin(path):
    return {"profile": "raw-file-sha256.v1", "digest": hashlib.sha256(path.read_bytes()).hexdigest()}


def test_registry_receipt_is_not_model_identity_and_default_cannot_self_select(tmp_path, monkeypatch):
    from examples.viz.app import asset_registry as owner

    first = load_asset_registry()
    assert first["registry_pin_verified"] is True
    assert first["registry_pin"] == _raw_pin(ROOT / owner.DEFAULT_ASSET_REGISTRY_PATH)
    path, _, _ = _selection(tmp_path)
    original = load_asset_registry(str(path))
    assert original["registry_pin_verified"] is False
    path.write_bytes(path.read_bytes() + b" ")
    changed = load_asset_registry(str(path), expected_pin=owner.parse_registry_pin(_raw_pin(path)))
    assert changed["registry_pin_verified"] is True
    assert changed["registry_pin"] != original["registry_pin"]
    assert changed["snapshot_id"] == original["snapshot_id"]
    substituted = tmp_path / owner.DEFAULT_ASSET_REGISTRY_PATH
    substituted.parent.mkdir(parents=True)
    substituted.write_text('{"resource_mode":"strict","entries":[]}', encoding="utf-8")
    monkeypatch.setattr(owner, "REPO_ROOT", tmp_path)
    with pytest.raises(ValueError, match="registry_pin_mismatch"):
        load_asset_registry()
    with pytest.raises(ValueError, match="registry_pin_mismatch"):
        load_asset_registry(str(substituted), expected_pin=owner.parse_registry_pin(_raw_pin(substituted)))


@pytest.mark.parametrize("pin", [None, "", {}, {"profile": "raw-file-sha256.v1", "digest": "A" * 64},
                                 {"profile": "wrong", "digest": "a" * 64},
                                 {"profile": "raw-file-sha256.v1", "digest": "a" * 64, "extra": True}])
def test_profile_does_not_demote_invalid_explicit_registry_pin(tmp_path, pin):
    from examples.viz.app.profile_loader import load_viz_profile

    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"scenario": "local.json", "asset_registry": "registry.json",
                                   "asset_registry_pin": pin}), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_registry_pin"):
        load_viz_profile(str(profile))


def test_profile_routing_rejects_duplicate_fields_and_shipped_profile_shadow(tmp_path, monkeypatch):
    from examples.viz.app.profile_loader import list_viz_profiles, load_viz_profile

    locator = "examples/viz/profiles/naval_csg_s0_ford_mirror_replay.json"
    collision = tmp_path / locator
    collision.parent.mkdir(parents=True)
    collision.write_text('{"scenario":"a", "asset_registry_pin":null, "asset_registry_pin":{}}', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert locator in {row["path"] for row in list_viz_profiles()}
    assert Path(load_viz_profile(locator)["abs_path"]) == ROOT / locator
    custom = list_viz_profiles([str(collision.parent)])
    assert len(custom) == 1 and custom[0]["path"] == str(collision) and not custom[0]["valid"]
    with pytest.raises(ValueError, match="duplicate"):
        load_viz_profile(str(collision))


def test_pinned_profile_guards_reload_and_first_status_across_replacements(tmp_path, monkeypatch):
    from examples.viz.app.server import build_arg_parser, create_app

    path, _, data = _selection(tmp_path)
    profile = tmp_path / "profile.json"
    choice = {"scenario": "local.json", "asset_registry": path.name, "asset_registry_pin": _raw_pin(path)}
    profile.write_text(json.dumps(choice), encoding="utf-8")
    other = tmp_path / "cwd"
    other.mkdir()
    alternate, _, _ = _selection(other, data=_glb(generator="other"))
    monkeypatch.chdir(other)
    app, socket, manager = create_app(build_arg_parser().parse_args([]))
    starts = []
    monkeypatch.setattr(socket, "start_background_task", lambda fn: starts.append(manager.status_payload()))
    live = manager.load_profile(str(profile))
    active = manager.asset_registry_payload()
    assert active["registry_pin_verified"] is True and active["registry_pin"] == choice["asset_registry_pin"]
    assert starts[0]["asset_registry"] == active
    assert starts[0]["profile"]["asset_registry_pin"] == active["registry_pin"]
    url = active["entries"][0]["visual"]["asset_path"]
    client = app.test_client()
    # A coherent replacement of all three files passes local strict preflight,
    # but cannot change a profile's independent selection through either API.
    _selection(tmp_path, data=_glb(generator="replacement"))
    assert load_asset_registry(str(path))["registry_pin"] != active["registry_pin"]
    for load, ref in [(manager.load_asset_registry_only, alternate), (manager.load_asset_registry_only, path),
                      (manager.load_profile, profile)]:
        with pytest.raises(ValueError, match="registry_pin_mismatch"):
            load(str(ref))
        assert manager.current() is live and not live.stop_requested and len(starts) == 1
        assert manager.asset_registry_payload() == active and client.get(url).data == data
    path.write_text('{"resource_mode":"developer_preview","entries":[]}', encoding="utf-8")
    choice["asset_registry_pin"] = _raw_pin(path)
    profile.write_text(json.dumps(choice), encoding="utf-8")
    with pytest.raises(ValueError, match="pinned_registry_requires_strict"):
        manager.load_profile(str(profile))
    assert manager.current() is live and not live.stop_requested
    manager.load_session("another.json")
    assert starts[-1]["profile"] is None and live.stop_requested
    assert client.get(url).status_code == 404
    manager.load_asset_registry_only(str(path))
    assert not manager.asset_registry["registry_pin_verified"]
    manager.stop_current()


def test_shared_body_preserves_distinct_credits_but_one_key_cannot_change_descriptor(tmp_path):
    path, document, _ = _selection(tmp_path)
    folder = tmp_path / "more"
    folder.mkdir()
    for local_id in ("selected", "alternative"):
        _, other, _ = _selection(folder, local_id=local_id, source="alternate-source")
        second = other["entries"][0]
        second["id"] = "second"
        selection = second["visual"]["resource"]
        selection["descriptor_path"] = "more/" + selection["descriptor_path"]
        document["entries"][1:] = [second]
        path.write_text(json.dumps(document), encoding="utf-8")
        if local_id == "selected":
            with pytest.raises(ValueError, match="conflicting_resource_key"):
                load_asset_registry(str(path))
    loaded = load_asset_registry(str(path))
    assert len(loaded.verified_assets) == 1
    a, b = (row["visual"] for row in loaded["entries"])
    assert a["asset_path"] == b["asset_path"]
    assert a["provenance"] == {"source_ref": "test-authored", "license": "Apache-2.0"}
    assert b["provenance"] == {"source_ref": "alternate-source", "license": "Apache-2.0"}
    assert a["resource_owner_ref"] == b["resource_owner_ref"] == "tests.viz"


def test_status_revision_orders_session_changes_without_reloading_assets(tmp_path, monkeypatch):
    from examples.viz.app.server import build_arg_parser, create_app

    app, socket, manager = create_app(build_arg_parser().parse_args([]))
    monkeypatch.setattr(socket, "start_background_task", lambda fn: None)
    client = socket.test_client(app)
    try:
        manager.load_session("local.json")
        before = manager.status_payload()
        client.get_received()
        manager.pause_current()
        full, session_event = client.get_received()
        assert (full["name"], session_event["name"]) == ("viz_app_status", "viz_session_status")
        paused = full["args"][0]
        assert paused["session"]["paused"] and not before["session"]["paused"]
        assert session_event["args"][0] == {**paused["session"], "status_revision": paused["status_revision"]}
        with pytest.raises(FileNotFoundError):
            manager.load_asset_registry_only(str(tmp_path / "absent.json"))
        manager.stop_current()
        stopped = app.test_client().get("/api/viz/status").json
        assert stopped["session"] is None
        assert before["status_revision"] < paused["status_revision"] < stopped["status_revision"]
        assert before["asset_registry"] == paused["asset_registry"] == stopped["asset_registry"]
    finally:
        client.disconnect()
