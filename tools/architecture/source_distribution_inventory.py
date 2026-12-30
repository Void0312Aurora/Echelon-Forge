"""Compare a source archive with an exact Git revision, without extracting it.

This is a distribution inventory, not release approval. An omitted tracked
file or an additional generated file requires a separate disposition.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path, PurePosixPath
from typing import BinaryIO


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def _digest(stream: BinaryIO, algorithm: str, prefix: bytes = b"") -> str:
    digest = hashlib.new(algorithm, prefix)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _relative_parts(name: str) -> tuple[str, ...]:
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or path.as_posix() != name
        or ".." in path.parts
        or "\\" in name
        or ":" in name
    ):
        raise ValueError(f"invalid archive path: {name!r}")
    return path.parts


def _tracked_files(root: Path, commit: str) -> dict[str, tuple[str, bool]]:
    tracked = {}
    for entry in _git(root, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if not entry:
            continue
        metadata, path = entry.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise ValueError(f"unsupported Git tree entry: {path!r} ({mode}, {kind})")
        tracked[path.decode("utf-8")] = (oid, mode == "100755")
    return tracked


def compare_source_distribution(
    root: Path, archive: Path | bytes, revision: str = "HEAD"
) -> dict[str, object]:
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}")
    commit = commit.decode("ascii").strip()
    object_format = _git(root, "rev-parse", "--show-object-format").decode("ascii").strip()
    tracked = _tracked_files(root, commit)

    files = {}
    seen = set()
    directory = None
    # A staging caller retains these same compressed bytes for extraction.
    # The neutral CLI also inventories one read, independent of later path changes.
    data = archive if isinstance(archive, bytes) else archive.read_bytes()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as source:
        for member in source:
            parts = _relative_parts(member.name)
            if directory is None:
                directory = parts[0]
            if directory != parts[0]:
                raise ValueError("source archive has multiple top-level directories")
            if member.name in seen:
                raise ValueError(f"duplicate archive member: {member.name}")
            seen.add(member.name)
            if member.isdir():
                continue
            if len(parts) == 1 or not member.isfile():
                raise ValueError(f"unsupported archive member: {member.name}")
            stream = source.extractfile(member)
            if stream is None:
                raise ValueError(f"missing archive member bytes: {member.name}")
            with stream:
                oid = _digest(stream, object_format, f"blob {member.size}\0".encode("ascii"))
            # Git's executable bit represents owner execution, not an archive
            # that only grants execution to group or other users (e.g. 0641).
            files[PurePosixPath(*parts[1:]).as_posix()] = (oid, bool(member.mode & 0o100))
    if not files:
        raise ValueError("source archive contains no regular files")
    regular_members = {f"{directory}/{file}" for file in files}
    for name in seen:
        if any(parent.as_posix() in regular_members for parent in PurePosixPath(name).parents):
            raise ValueError(f"archive file used as directory: {name}")

    common = tracked.keys() & files.keys()
    return {
        "revision": commit,
        "archive_sha256": hashlib.sha256(data).hexdigest(),
        "tracked_file_count": len(tracked),
        "archive_file_count": len(files),
        "included_tracked_count": len(common),
        "missing_tracked": sorted(tracked.keys() - files.keys()),
        "additional_archive_files": sorted(files.keys() - tracked.keys()),
        "changed_tracked_bytes": sorted(
            file for file in common if tracked[file][0] != files[file][0]
        ),
        "changed_executable_mode": sorted(
            file for file in common if tracked[file][1] != files[file][1]
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--revision", default="HEAD")
    args = parser.parse_args()
    try:
        result = compare_source_distribution(args.root, args.archive, args.revision)
    except (ValueError, OSError, tarfile.TarError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"source distribution inventory failed: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    # Report omissions even when they may be intentional. Inventory success
    # is not a ruling on the distribution or its additional generated files.
    return int(
        bool(
            result["missing_tracked"]
            or result["changed_tracked_bytes"]
            or result["changed_executable_mode"]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
