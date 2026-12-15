#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2025-2026 Sinkó Gábor Zoltán / CentralInfraCore
"""Print a path- and content-bound SHA-256 for a Factory job result set.

The manifest is deterministic JSON over every regular file beneath output/
plus the review file. Symlinks and special files are rejected instead of being
silently omitted or followed outside the job boundary.
"""
import hashlib
import json
import os
import stat
import sys


def sha256_file(path):
    """Return the byte size and SHA-256 of a stable regular file."""
    digest = hashlib.sha256()
    size = 0
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"not a regular file: {path}")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
        after = os.fstat(stream.fileno())
        identity = lambda value: (value.st_dev, value.st_ino, value.st_mode,
                                  value.st_size, value.st_mtime_ns, value.st_ctime_ns)
        if identity(before) != identity(after) or size != after.st_size:
            raise ValueError(f"file changed while hashing: {path}")
    return size, digest.hexdigest()


def main(output_dir, review_path):
    """Print the canonical result-manifest digest for an output tree."""
    root = os.path.abspath(output_dir)
    review = os.path.abspath(review_path)
    root_stat = os.lstat(root)
    if not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("output directory must be a real directory, not a symlink or special file")
    entries = []
    def walk_error(error):
        raise error

    for current, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        dirs.sort()
        files.sort()
        for name in dirs:
            path = os.path.join(current, name)
            mode = os.lstat(path).st_mode
            if not stat.S_ISDIR(mode):
                raise ValueError(f"non-directory entry is not allowed: {os.path.relpath(path, root)}")
        for name in files:
            path = os.path.join(current, name)
            mode = os.lstat(path).st_mode
            if not stat.S_ISREG(mode):
                raise ValueError(f"non-regular output is not allowed: {os.path.relpath(path, root)}")
            size, digest = sha256_file(path)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            entries.append({"path": f"output/{rel}", "mode": stat.S_IMODE(mode),
                            "size": size, "sha256": digest})

    mode = os.lstat(review).st_mode
    if not stat.S_ISREG(mode):
        raise ValueError("review.md must be a regular file")
    size, digest = sha256_file(review)
    entries.append({"path": "review.md", "mode": stat.S_IMODE(mode),
                    "size": size, "sha256": digest})
    entries.sort(key=lambda item: item["path"].encode("utf-8"))
    paths = [item["path"] for item in entries]
    if len(paths) != len(set(paths)):
        raise ValueError("duplicate result path")
    payload = json.dumps(
        {"format": "cic-factory-result-manifest/v1", "files": entries},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    print(hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: result-manifest.py OUTPUT_DIR REVIEW_FILE")
    try:
        main(sys.argv[1], sys.argv[2])
    except (OSError, ValueError) as exc:
        print(f"result manifest refused: {exc}", file=sys.stderr)
        raise SystemExit(1)
