"""The staged maintenance publisher preserves outputs on synchronous I/O errors."""

import os
from pathlib import Path

import pytest

from tools.maintenance import artifact_publication as publication
from tools.maintenance import runtime_composition_artifacts as cli


def _assert_no_staging(directory):
    assert not list(directory.rglob(".runtime-artifacts-*"))


def _symlink(link, target, *, directory=False):
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available on this host")


def test_new_output_root_installed_under_missing_ancestors(tmp_path):
    root = tmp_path / "first" / "second" / "out"
    publication.publish_products(root, {"a.json": b"a", "nested/b.json": b"b"})
    assert (root / "a.json").read_bytes() == b"a"
    assert (root / "nested/b.json").read_bytes() == b"b"
    _assert_no_staging(tmp_path)


def test_existing_outputs_keep_unrelated_and_unchanged_files(tmp_path):
    root = tmp_path / "out"
    root.mkdir()
    (root / "old").write_bytes(b"old")
    (root / "unrelated").write_bytes(b"unrelated")
    (root / "unchanged").write_bytes(b"same")
    old_stat = (root / "unchanged").stat()
    publication.publish_products(root, {"old": b"new", "sub/new": b"fresh", "unchanged": b"same"})
    assert (root / "old").read_bytes() == b"new"
    assert (root / "sub/new").read_bytes() == b"fresh"
    assert (root / "unchanged").stat().st_mtime_ns == old_stat.st_mtime_ns
    assert (root / "unrelated").read_bytes() == b"unrelated"
    _assert_no_staging(tmp_path)


@pytest.mark.parametrize("name", [
    "", ".", "..", "a/../escape", "a//b", "./a", "a/./b", "/absolute",
    "C:/absolute", "a\\b", "a:stream", "a/", "bad\0name",
])
def test_invalid_product_path_rejected_before_any_output(name, tmp_path):
    root = tmp_path / "new" / "out"
    with pytest.raises(ValueError, match="unsafe artifact path"):
        publication.publish_products(root, {"valid": b"valid", name: b"bad"})
    assert list(tmp_path.iterdir()) == []


def test_non_bytes_and_file_parent_conflict_fail_preflight(tmp_path):
    root = tmp_path / "new"
    with pytest.raises(TypeError, match="raw bytes"):
        publication.publish_products(root, {"valid": b"valid", "bad": "not bytes"})
    with pytest.raises(ValueError, match="conflicts with a parent path"):
        publication.publish_products(root, {"path": b"a", "path/file": b"b"})
    assert not root.exists()
    _assert_no_staging(tmp_path)


def test_root_rejects_traversal_and_existing_file_ancestor(tmp_path):
    with pytest.raises(ValueError, match="must not contain"):
        publication.publish_products(tmp_path / "missing" / ".." / "out", {"a": b"a"})
    (tmp_path / "file").write_bytes(b"unchanged")
    with pytest.raises(ValueError, match="not a real directory"):
        publication.publish_products(tmp_path / "file" / "out", {"a": b"a"})
    assert (tmp_path / "file").read_bytes() == b"unchanged"
    _assert_no_staging(tmp_path)


def test_symlink_ancestor_of_output_root_fails_preflight(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    _symlink(tmp_path / "alias", real, directory=True)
    with pytest.raises(ValueError, match="not a real directory"):
        publication.publish_products(tmp_path / "alias" / "new" / "out", {"a": b"a"})
    assert not list(real.iterdir())
    _assert_no_staging(tmp_path)


@pytest.mark.parametrize("dangling", [False, True])
def test_link_destination_is_not_followed(tmp_path, dangling):
    root = tmp_path / "out"
    root.mkdir()
    target = tmp_path / "original"
    if not dangling:
        target.write_bytes(b"old")
    _symlink(root / "link", target)
    with pytest.raises(ValueError, match="not a regular file"):
        publication.publish_products(root, {"valid": b"valid", "link": b"bad"})
    assert (root / "link").is_symlink()
    assert not (root / "valid").exists()
    assert not target.exists() if dangling else target.read_bytes() == b"old"
    _assert_no_staging(tmp_path)


def test_symlink_directory_inside_existing_root_fails_preflight(tmp_path):
    root = tmp_path / "out"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    _symlink(root / "alias", outside, directory=True)
    with pytest.raises(ValueError, match="not a real directory"):
        publication.publish_products(root, {"valid": b"valid", "alias/bad": b"bad"})
    assert not (root / "valid").exists()
    assert not list(outside.iterdir())
    _assert_no_staging(tmp_path)


def test_existing_directory_cannot_be_replaced_by_artifact(tmp_path):
    root = tmp_path / "out"
    (root / "existing").mkdir(parents=True)
    with pytest.raises(ValueError, match="not a regular file"):
        publication.publish_products(root, {"valid": b"valid", "existing": b"bad"})
    assert (root / "existing").is_dir()
    assert not (root / "valid").exists()
    _assert_no_staging(tmp_path)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO is POSIX-specific")
def test_fifo_cannot_be_read_or_replaced_as_regular_file(tmp_path):
    os.mkfifo(tmp_path / "fifo")
    with pytest.raises(ValueError, match="not a regular file"):
        publication.publish_products(tmp_path, {"fifo": b"bad"})
    _assert_no_staging(tmp_path)


def test_stage_write_failure_never_mutates_output_tree(tmp_path, monkeypatch):
    root = tmp_path / "missing" / "out"
    write = Path.write_bytes

    def fail_second(self, data):
        if self.name == "second":
            raise OSError("injected staged write failure")
        return write(self, data)

    monkeypatch.setattr(Path, "write_bytes", fail_second)
    with pytest.raises(OSError, match="injected staged write failure"):
        publication.publish_products(root, {"first": b"first", "second": b"second"})
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("fault", ["short", "different", "extra"])
def test_staging_must_match_the_entire_selected_body_before_install(tmp_path, monkeypatch, existing, fault):
    root = tmp_path / "products"
    if existing:
        root.mkdir()
        (root / "first").write_bytes(b"prior")
    write = Path.write_bytes
    body = b"a" * (1024 * 1024) + b"b"

    def damaged(path, raw):
        if path.name != "second":
            return write(path, raw)
        if fault == "short":
            return write(path, raw[:-1])
        write(path, raw[:-1] + b"c" if fault == "different" else raw + b"c")
        return len(raw)

    monkeypatch.setattr(Path, "write_bytes", damaged)
    with pytest.raises(OSError, match="staged artifact.*second"):
        publication.publish_products(root, {"first": b"new", "nested/second": body})
    if existing:
        assert {p.name: p.read_bytes() for p in root.iterdir()} == {"first": b"prior"}
    else:
        assert not root.exists()
    _assert_no_staging(tmp_path)


def test_publication_uses_one_detached_selection_for_staging_and_replacement(tmp_path, monkeypatch):
    (tmp_path / "second").write_bytes(b"old")
    products = {"first": b"one", "second": b"two"}
    write = Path.write_bytes

    def update_source_selection(path, data):
        if path.name == "first":
            products["second"] = b"old"
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", update_source_selection)
    publication.publish_products(tmp_path, products)
    assert (tmp_path / "first").read_bytes() == b"one"
    assert (tmp_path / "second").read_bytes() == b"two"
    _assert_no_staging(tmp_path)


def test_later_write_cannot_invalidate_an_earlier_staged_product(tmp_path, monkeypatch):
    root = tmp_path / "handoff"
    write = Path.write_bytes

    def alter_first(path, data):
        if path.name == "last":
            write(path.parent / "first", b"unexpected")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", alter_first)
    with pytest.raises(OSError, match="staged artifact.*first"):
        publication.publish_products(root, {"first": b"", "last": b"last"})
    assert not root.exists()
    _assert_no_staging(tmp_path)


@pytest.mark.parametrize("installed", [False, True])
def test_cleanup_error_identifies_which_generation_is_installed(tmp_path, monkeypatch, installed):
    root = tmp_path / "handoff"
    root.mkdir()
    target = root / "record"
    target.write_bytes(b"prior")

    def fail_cleanup(path):
        raise OSError("simulated cleanup failure")

    with monkeypatch.context() as fault:
        fault.setattr(publication.shutil, "rmtree", fail_cleanup)
        if not installed:
            fault.setattr(Path, "write_bytes", lambda path, data: 0)
        outcome = "publication completed" if installed else "outputs restored"
        with pytest.raises(OSError, match=outcome + ".*staging cleanup failed") as error:
            publication.publish_products(root, {"record": b"current"})
    recovery, = root.glob(".runtime-artifacts-*")
    assert str(recovery) in str(error.value)
    assert target.read_bytes() == (b"current" if installed else b"prior")


def test_producer_keeps_executing_source_inventory_separate_from_handoff(tmp_path, monkeypatch, capsys):
    from python.simulation.composition.package_provenance import SOURCE_INVENTORY_PATHS

    source = tmp_path / "source"
    for name in SOURCE_INVENTORY_PATHS:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((cli.REPO_ROOT / name).read_bytes())
    output = source / "out"
    output.mkdir()
    publisher = source / "tools/maintenance/artifact_publication.py"
    target = output / "producer_metadata.json"
    try:
        target.hardlink_to(publisher)
    except OSError:
        pytest.skip("Hard links are unavailable on this filesystem")
    descriptor = cli.RESOURCE_ROOT / "packages/default-compatibility.package.json"
    options = ["produce", "--package", str(descriptor), "--repo-root", str(cli.REPO_ROOT)]
    monkeypatch.setattr(cli, "REPO_ROOT", source)
    assert cli.main([*options, "--out", str(tmp_path / "independent")]) == 0
    capsys.readouterr()
    assert cli.main([*options, "--out", str(output)]) == 1
    report = capsys.readouterr()
    assert not report.out and "alias selected input" in report.err
    assert list(output.iterdir()) == [target] and target.samefile(publisher)


def test_missing_root_final_rename_failure_removes_new_ancestors(tmp_path, monkeypatch):
    root = tmp_path / "first" / "second" / "out"
    replace = os.replace

    def fail_install(source, destination):
        if destination == root:
            raise OSError("injected root rename failure")
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_install)
    with pytest.raises(OSError, match="injected root rename failure"):
        publication.publish_products(root, {"a": b"a"})
    assert list(tmp_path.iterdir()) == []


def test_missing_root_parent_creation_failure_removes_first_ancestor(tmp_path, monkeypatch):
    root = tmp_path / "first" / "second" / "out"
    mkdir = Path.mkdir

    def fail_directory(self, *args, **kwargs):
        if self == root.parent:
            raise OSError("injected output mkdir failure")
        return mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_directory)
    with pytest.raises(OSError, match="injected output mkdir failure"):
        publication.publish_products(root, {"a": b"a"})
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("failure_kind", ["backup", "install"])
def test_existing_root_partial_failure_restores_old_and_removes_new(tmp_path, monkeypatch, failure_kind):
    root = tmp_path / "out"
    root.mkdir()
    (root / "first").write_bytes(b"original first")
    (root / "last").write_bytes(b"original last")
    (root / "unrelated").write_bytes(b"unrelated")
    replace = os.replace

    def fail_last(source, destination):
        if (failure_kind == "backup" and source == root / "last"
                or failure_kind == "install" and destination == root / "last" and source.parent.name == "stage"):
            raise OSError("injected partial publication failure")
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_last)
    with pytest.raises(OSError, match="injected partial publication failure"):
        publication.publish_products(root, {"first": b"changed", "new/sub/file": b"new", "last": b"changed"})
    assert (root / "first").read_bytes() == b"original first"
    assert (root / "last").read_bytes() == b"original last"
    assert (root / "unrelated").read_bytes() == b"unrelated"
    assert not (root / "new").exists()
    _assert_no_staging(tmp_path)


def test_failed_restoration_preserves_backup_and_restores_other_outputs(tmp_path, monkeypatch):
    root = tmp_path / "out"
    root.mkdir()
    (root / "first").write_bytes(b"original first")
    (root / "last").write_bytes(b"original last")
    replace = os.replace

    def fail_both(source, destination):
        if destination == root / "last" and source.parent.name in {"stage", "backup"}:
            raise OSError(f"injected {source.parent.name} failure")
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_both)
    with pytest.raises(OSError, match="rollback incomplete.*recovery directory retained") as error:
        publication.publish_products(root, {"first": b"changed", "new/file": b"new", "last": b"changed"})
    recoveries = list(root.glob(".runtime-artifacts-*"))
    assert len(recoveries) == 1
    assert str(recoveries[0]) in str(error.value)
    assert (recoveries[0] / "backup/last").read_bytes() == b"original last"
    assert (root / "first").read_bytes() == b"original first"
    assert not (root / "new").exists()


def test_cli_returns_failure_and_does_not_leave_partial_output(tmp_path, monkeypatch, capsys):
    root = tmp_path / "first" / "second" / "out"
    descriptor = cli.RESOURCE_ROOT / "packages/default-compatibility.package.json"
    replace = os.replace

    def fail_install(source, destination):
        if destination == root:
            raise OSError("injected CLI publication failure")
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_install)
    assert cli.main(["produce", "--package", str(descriptor), "--out", str(root)]) == 1
    report = capsys.readouterr()
    assert not report.out
    assert "injected CLI publication failure" in report.err
    assert list(tmp_path.iterdir()) == []


def test_cli_produce_creates_nested_output_root(tmp_path):
    root = tmp_path / "first" / "second" / "out"
    descriptor = cli.RESOURCE_ROOT / "packages/default-compatibility.package.json"
    assert cli.main(["produce", "--package", str(descriptor), "--out", str(root)]) == 0
    assert len(list(root.iterdir())) == 10
    _assert_no_staging(tmp_path)
