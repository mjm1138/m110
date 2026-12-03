"""**Pooled snapshots** — files stored once, addressed by content.

    <destination>/M110-Backups/<store-name>/
        objects/ab/cd/abcdef…        every file, once, named by sha256 of contents
        snapshots/<ts>.json.gz       one self-contained manifest per backup
        latest/                      browsable tree of the newest backup (if links work)
        latest-manifest.json.gz  INDEX.tsv  restore.py  README.txt
        state.json                   a summary cache — nothing depends on it

Why this and not the tape-era full/incremental chain: a chain buys restores that
need every link intact, retention that can't drop a full until its dependents
expire, and a corruption blast radius spanning days. Content addressing gives
incrementals **by construction** with no chain state at all — every snapshot is
independently restorable, retention is "drop a manifest, then sweep objects no
manifest references", and the store is self-validating because an object's name
*is* its checksum.

It also makes dedup the *application's* job (does this hash already exist?)
rather than the *filesystem's* (hardlink to the previous snapshot), which is the
whole point: it works on a share that can't hardlink (issue #92), and on object
storage that has no such concept at all (#93).

**The invariant everything rests on: a manifest exists ⇒ every object it names
exists.** The manifest is written last, after every object is confirmed stored.
A consequence worth knowing: an interrupted first backup **resumes for free** —
the objects it did store are content-addressed, so the next run simply finds them.
"""
from __future__ import annotations

import logging
import os
import platform
from datetime import datetime
from pathlib import Path

from .. import config
from . import recovery
from .backends import LocalBackend, backend_for
from .contain import is_sha256, split_safe
from .destination import backup_root_key, parse_destination, store_backup_root
from .errors import BackupDestinationError, BackupError
from .hashcache import HashCache, hash_file
from .mirrored import store_version
from .options import (BackupOptions, SnapshotInfo, SnapshotRef, TIMESTAMP_FMT)
from .scope import DEFAULT_SCOPE, iter_source_files

_log = logging.getLogger("m110")

FORMAT = "pooled"
FORMAT_VERSION = 2
SNAPSHOT_PREFIX = "snapshots/"
SNAPSHOT_SUFFIX = ".json.gz"
OBJECT_PREFIX = "objects/"
STATE_KEY = "state.json"
LATEST_SIDECAR_KEY = "latest/.m110-latest.json"


def object_key(sha: str) -> str:
    """`objects/ab/cd/abcdef…` — two levels of sharding so no directory grows to
    a million entries. Irrelevant to object stores, harmless there."""
    return f"{OBJECT_PREFIX}{sha[:2]}/{sha[2:4]}/{sha}"


def manifest_key(timestamp: str) -> str:
    return f"{SNAPSHOT_PREFIX}{timestamp}{SNAPSHOT_SUFFIX}"


def is_pooled_ref(ref) -> bool:
    """True for a reference that names a pooled snapshot manifest."""
    if isinstance(ref, (SnapshotInfo, SnapshotRef)):
        return True
    p = Path(ref)
    return p.name.endswith(SNAPSHOT_SUFFIX) and p.parent.name == "snapshots"


def store_root_for_ref(ref) -> Path:
    """The local store-backup root holding this snapshot. Local references only —
    a snapshot on object storage has no such path; use `_resolve`."""
    return Path(ref).parent.parent


def _resolve(ref):
    """`(backend, manifest_key)` for a snapshot reference.

    Accepts a `SnapshotInfo`, a `SnapshotRef`, or a filesystem path to a manifest.
    **The path form is what every existing caller passes**, and it resolves exactly
    as it always has — a `LocalBackend` rooted two levels above the manifest — which
    is what let the format become destination-agnostic without an API break.
    """
    if isinstance(ref, SnapshotInfo):
        ref = ref.ref if ref.ref is not None else ref.path
    if isinstance(ref, SnapshotRef):
        return backend_for(ref.destination, ref.store_name), ref.key
    if ref is None:
        raise BackupError("Snapshot has no reference (no path and no ref).")
    p = Path(ref)
    return LocalBackend(p.parent.parent), f"{SNAPSHOT_PREFIX}{p.name}"


# ── listing ─────────────────────────────────────────────────────────────────

def _json_bytes(payload: dict) -> bytes:
    import json as _json
    return _json.dumps(payload, indent=1, sort_keys=True).encode("utf-8")


_ABSENT = (KeyError, FileNotFoundError)      # every backend's "no such key"


def _get_or_none(backend, key: str) -> bytes | None:
    """`backend.get_bytes`, with only a real not-found meaning absent (None).
    Anything else — a dropped share, a refused or expired credential — raises
    `BackupDestinationError`: unreadable is not absent (R-BACKUP-PUBLISH-6)."""
    try:
        return backend.get_bytes(key)
    except _ABSENT:
        return None
    except BackupError:
        raise
    except Exception as exc:
        raise BackupDestinationError(f"Couldn't read {key}: {exc}") from exc


def _read_state(backend) -> dict:
    """`state.json`, a summary cache. Absent → ``{}``; damaged content → ``{}``
    (logged — the manifests are the truth, and the next write repairs it); a read
    that *fails* raises `BackupDestinationError`, so no writer rebuilds the cache
    from nothing after a transient error."""
    blob = _get_or_none(backend, STATE_KEY)
    if blob is None:
        return {}
    try:
        state = recovery.read_gzip_json(blob)
    except Exception as exc:                  # noqa: BLE001 — any decode failure
        _log.warning("Backup state cache %s is damaged; ignoring it: %s", STATE_KEY, exc)
        return {}
    return state if isinstance(state, dict) else {}


def read_manifest(ref) -> dict | None:
    """The manifest for one pooled snapshot (accepts a path, ref or SnapshotInfo).
    ``None`` only when there is no manifest; a failed read raises
    `BackupDestinationError` and a damaged one `BackupError`."""
    backend, key = _resolve(ref)
    blob = _get_or_none(backend, key)
    if blob is None:
        return None
    try:
        manifest = recovery.read_gzip_json(blob)
    except Exception as exc:                  # noqa: BLE001 — any decode failure
        raise BackupError(f"Snapshot manifest {key} is damaged: {exc}") from exc
    if not isinstance(manifest, dict):
        raise BackupError(f"Snapshot manifest {key} is damaged.")
    return manifest


def list_snapshots(destination, store_name: str | None = None) -> list[SnapshotInfo]:
    """Pooled snapshots at this destination, newest first.

    Enumerates `snapshots/` **through the backend** and fills the summary fields
    from `state.json` — a *cache*, never the source of truth, so a half-written
    state file can't make a real snapshot invisible. A snapshot the cache doesn't
    know about costs one manifest read."""
    dest = parse_destination(destination)
    backend = backend_for(dest, store_name)
    try:
        cached = (_read_state(backend).get("snapshots") or {})
    except BackupError as exc:                # only a cache: read the manifests
        _log.warning("Backup state cache unreadable; listing from manifests: %s", exc)
        cached = {}
    # Only a local destination has a filesystem path to hand back; a snapshot in a
    # bucket is reachable through its ref alone.
    local_snap_dir = (store_backup_root(dest, store_name) / "snapshots"
                      if dest.is_local else None)
    out: list[SnapshotInfo] = []
    for key, _size, _mtime in backend.list_keys(SNAPSHOT_PREFIX.rstrip("/")):
        name = key.rsplit("/", 1)[-1]
        if not name.endswith(SNAPSHOT_SUFFIX):
            continue
        ts = name[: -len(SNAPSHOT_SUFFIX)]
        try:
            created = datetime.strptime(ts, TIMESTAMP_FMT)
        except ValueError:
            continue
        ref = SnapshotRef(destination=str(dest), key=key, store_name=store_name)
        meta = cached.get(ts)
        if meta is None:
            try:
                meta = read_manifest(ref) or {}
            except BackupError as exc:        # a listing shows it; verify says why
                _log.warning("Snapshot %s: %s", ts, exc)
                meta = {}
        out.append(SnapshotInfo(
            path=(local_snap_dir / name) if local_snap_dir is not None else None,
            timestamp=ts, created=created,
            file_count=int(meta.get("file_count", 0)),
            total_bytes=int(meta.get("total_bytes", 0)),
            store_version=meta.get("store_version"),
            hardlinks=bool(meta.get("hardlinks", False)),
            format=FORMAT, ref=ref, scope=meta.get("scope"),
        ))
    out.sort(key=lambda s: s.created, reverse=True)
    return out


def snapshot_files(ref) -> dict[str, dict]:
    return (read_manifest(ref) or {}).get("files", {})


def manifest_files_strict(ref) -> dict[str, dict]:
    """The `files` map of one manifest, **raising** if it can't be read or parsed.

    `read_manifest` swallows every error (fine for display: a listing shouldn't
    die on one bad file). The object sweep must never use it: an unreadable
    manifest would mark nothing, and the objects only it references would be
    deleted (R-BACKUP-PUBLISH-1)."""
    backend, key = _resolve(ref)
    manifest = recovery.read_gzip_json(backend.get_bytes(key))
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict):
        raise BackupError(f"Snapshot manifest {key} has no file list.")
    return files


def delete_snapshot(snap: SnapshotInfo) -> None:
    """Drop the manifest. The objects it referenced are freed by the sweep, which
    is where "does anything else still need this?" is answered."""
    try:
        backend, key = _resolve(snap)
        backend.delete(key)
    except Exception:
        pass


# ── create ──────────────────────────────────────────────────────────────────

def create_snapshot(options: BackupOptions, should_cancel=None, progress=None) -> dict:
    cancelled = should_cancel or (lambda: False)
    src_root = config.DATA_ROOT
    if not src_root.is_dir():
        raise BackupError(f"Data store not found: {src_root}")
    dest = parse_destination(options.destination)
    if dest.is_local:
        try:
            dest.path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise BackupDestinationError(
                f"Can't write to destination: {dest.describe()} ({e})")
        if not os.access(dest.path, os.W_OK):
            raise BackupDestinationError(
                f"Destination is not writable: {dest.describe()}")

    backend = backend_for(dest)
    backend.ensure_root()       # a remote backend's reachability check lives here
    caps = backend.capabilities()
    known = backend.object_sizes()          # one enumeration, not one probe per file

    ts = datetime.now().strftime(TIMESTAMP_FMT)
    scope = options.scope or DEFAULT_SCOPE
    rels = iter_source_files(src_root, scope)
    total = len(rels)
    files_meta: dict[str, dict] = {}
    total_bytes = objects_new = bytes_new = 0

    cache = HashCache()
    # Hashing stays on this thread — it is local-disk-bound and the hash cache is
    # not thread-safe. Only the *uploads* fan out, and only where the backend says
    # they may: at parallel_puts == 1 this is byte-for-byte the old serial loop.
    pool = _upload_pool(caps)
    futures: list = []
    try:
        for i, rel in enumerate(rels, 1):
            if cancelled():
                # Objects already stored are content-addressed, so the next run
                # finds and reuses them: an interrupted first sync resumes free.
                return {"cancelled": True}
            src = src_root / rel
            try:
                st = src.stat()
            except OSError:
                continue                    # vanished mid-run — skip
            sha = cache.sha256(src, st)
            stored = known.get(sha)
            if stored is not None and stored != st.st_size:
                # An object's size is a function of its bytes, so this can only
                # mean our cached hash is stale (or the stored object is damaged).
                # Rehash from source; a cache that lies must not survive contact.
                cache.forget(src)
                sha = hash_file(src)
                cache.remember(src, st, sha)
                stored = known.get(sha)
            if stored is None:
                if pool is None:
                    backend.put_file(object_key(sha), src, size=st.st_size)
                else:
                    futures.append(pool.submit(backend.put_file, object_key(sha),
                                               src, size=st.st_size))
                known[sha] = st.st_size     # in flight counts as stored: a second
                objects_new += 1            # file with these bytes must not re-upload
                bytes_new += st.st_size
            files_meta[rel] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": sha}
            total_bytes += st.st_size
            if progress:
                progress(i, total)
        cache.flush()
        cache.sweep()
        # Every object stored before the manifest is written, in both modes —
        # this is the line that keeps "a manifest exists ⇒ every object it names
        # exists" true once uploads run concurrently.
        _drain(futures)
    finally:
        cache.close()
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)

    manifest = {
        "format": FORMAT_VERSION,
        "timestamp": ts,
        "created": datetime.now().isoformat(timespec="seconds"),
        "source_root": str(src_root),
        "store_name": src_root.name,
        "store_version": store_version(src_root),
        "app_version": _app_version(),
        "host": platform.node(),
        "scope": scope,
        "hardlinks": bool(caps.hardlinks),
        "file_count": len(files_meta),
        "total_bytes": total_bytes,
        "bytes_new": bytes_new,
        "objects_new": objects_new,
        "objects_referenced": len({m["sha256"] for m in files_meta.values()}),
        "files": files_meta,
    }
    blob = recovery.gzip_json(manifest)
    # Written LAST, and only once every object above is stored — the invariant
    # that makes retention a refcount instead of a dependency graph.
    backend.put_bytes(manifest_key(ts), blob)

    recovery.write_recovery(backend, manifest, blob)
    linked = _relink_latest(backend, manifest) if caps.hardlinks else 0
    _write_state(backend, manifest, known)

    from .retention import apply_retention
    retention = apply_retention(dest, keep=options.retention_keep,
                                min_free_gb=options.min_free_gb)
    return {
        "snapshot": _snapshot_location(dest, manifest_key(ts)),
        "timestamp": ts, "file_count": len(files_meta), "total_bytes": total_bytes,
        "bytes_new": bytes_new, "objects_new": objects_new, "linked": linked,
        "hardlinks": bool(caps.hardlinks), "pruned": retention.get("pruned", 0),
        "swept": retention.get("swept", 0), "format": FORMAT, "scope": scope,
    }


def _snapshot_location(dest, key: str) -> str:
    """Where the snapshot landed, in whatever notation names it — a filesystem
    path locally, an `s3://` URI in a bucket. Display only."""
    if dest.is_local:
        return str(store_backup_root(dest) / key)
    return f"s3://{dest.bucket}/{backup_root_key(dest)}/{key}"


def _upload_pool(caps):
    """A bounded upload pool, or None when the backend wants serial writes.

    Throughput to object storage is latency-bound rather than bandwidth-bound, so
    a serial loop leaves most of the link idle; `Capabilities.parallel_puts` is
    how a backend says how wide it is safe to go."""
    width = max(1, int(getattr(caps, "parallel_puts", 1) or 1))
    if width <= 1:
        return None
    from concurrent.futures import ThreadPoolExecutor
    return ThreadPoolExecutor(max_workers=width, thread_name_prefix="m110-backup")


def _drain(futures: list) -> None:
    """Wait for every queued upload, re-raising the first failure."""
    if not futures:
        return
    from concurrent.futures import FIRST_EXCEPTION, wait
    done, pending = wait(futures, return_when=FIRST_EXCEPTION)
    for f in done:
        f.result()          # re-raise the first failure, if there was one
    for f in pending:
        f.result()          # otherwise wait the stragglers out


def _app_version() -> str | None:
    try:
        from importlib.metadata import version
        return version("m110")
    except Exception:
        return None


def _relink_latest(backend, manifest: dict) -> int:      # noqa: C901
    """Refresh the browsable `latest/` tree **by diff**, not by rebuild.

    A sidecar records which snapshot `latest/` currently mirrors; we compare that
    manifest to the new one and touch only what changed. Rebuilding from scratch
    would mean one link per file per night — the exact per-file round-trip cost
    the pooled format exists to avoid on a network share."""
    import json as _json

    new_files = manifest.get("files", {})
    prior_files: dict[str, dict] = {}
    try:
        sidecar = _json.loads(backend.get_bytes(LATEST_SIDECAR_KEY).decode("utf-8"))
        prior = recovery.read_gzip_json(
            backend.get_bytes(manifest_key(sidecar["timestamp"])))
        prior_files = prior.get("files", {})
    except Exception:
        prior_files = {}        # unknown → rebuild from scratch, still correct

    linked = 0
    for rel in set(prior_files) - set(new_files):
        backend.unlink_rel(rel)
    for rel, meta in new_files.items():
        if prior_files.get(rel, {}).get("sha256") == meta["sha256"]:
            continue
        if not backend.link(object_key(meta["sha256"]), rel):
            # Linking stopped working part-way (a remount, a full disk). A
            # partial tree would be a lie about what the newest backup contains.
            backend.drop_latest()
            return 0
        linked += 1
    backend.put_bytes(LATEST_SIDECAR_KEY,
                      _json.dumps({"timestamp": manifest["timestamp"]},
                                  indent=1).encode("utf-8"))
    return linked


def _write_state(backend, manifest: dict, known: dict[str, int]) -> None:
    try:
        state = _read_state(backend)
    except BackupError as exc:
        # Don't rebuild the cache from nothing; the snapshot itself is written,
        # and list_snapshots reads manifests the cache doesn't know.
        _log.warning("Backup state cache not updated: %s", exc)
        return
    snaps = state.get("snapshots") or {}
    snaps[manifest["timestamp"]] = {
        "file_count": manifest["file_count"],
        "total_bytes": manifest["total_bytes"],
        "store_version": manifest.get("store_version"),
        "scope": manifest.get("scope"),
        "hardlinks": manifest.get("hardlinks"),
    }
    state.update({
        "format": FORMAT_VERSION,
        "store_name": manifest.get("store_name"),
        "source_root": manifest.get("source_root"),
        "host": manifest.get("host"),
        "updated": datetime.now().isoformat(timespec="seconds"),
        "hardlinks": manifest.get("hardlinks"),
        "object_count": len(known),
        "object_bytes": sum(known.values()),
        "snapshots": snaps,
    })
    # Plain JSON: it's small, and "a summary you can read" is the point.
    backend.put_bytes(STATE_KEY,
                      _json_bytes(state))


def forget_snapshots(destination: Path, timestamps, store_name: str | None = None) -> None:
    """Drop pruned snapshots from the state cache."""
    backend = backend_for(destination, store_name)
    try:
        state = _read_state(backend)
    except BackupError as exc:      # a stale entry is harmless; listing is by LIST
        _log.warning("Backup state cache not updated: %s", exc)
        return
    snaps = state.get("snapshots") or {}
    for ts in timestamps:
        snaps.pop(ts, None)
    if not state:
        return
    state["snapshots"] = snaps
    state["updated"] = datetime.now().isoformat(timespec="seconds")
    # Plain JSON: it's small, and "a summary you can read" is the point.
    backend.put_bytes(STATE_KEY,
                      _json_bytes(state))


# ── verify ──────────────────────────────────────────────────────────────────

def verify(ref, should_cancel=None, progress=None, deep: bool | None = None) -> dict:
    """Check that every object this snapshot names is present and still hashes to
    its own name.

    Stronger than the mirrored equivalent by construction: there the manifest's
    sha is inherited across hardlinked generations and only ever re-read here,
    whereas an object's *name* is its checksum, so the store validates itself.

    **Two depths, because re-hashing has a price on object storage.** A deep
    verify reads every object back; over the internet that is a full download of
    the backup, with the egress bill to match, for a button the user may press
    idly. So `deep` defaults to the destination's `cheap_list` capability — full
    hashing on a local destination (unchanged behaviour), presence-and-size from
    one LIST on a bucket. The result says which ran; callers must report it rather
    than claim a check they didn't make. Pass `deep=True` to force the full read.
    """
    cancelled = should_cancel or (lambda: False)
    manifest = read_manifest(ref)
    if manifest is None:
        raise BackupError(f"No manifest at: {ref}")
    backend, _key = _resolve(ref)
    if deep is None:
        deep = backend.capabilities().cheap_list
    sizes = None if deep else backend.object_sizes()
    files = manifest.get("files", {})
    total = len(files)
    missing: list[str] = []
    mismatched: list[str] = []
    seen: dict[str, str] = {}       # sha → "ok" | "bad" | "missing"
    for i, (rel, meta) in enumerate(sorted(files.items()), 1):
        if cancelled():
            return {"cancelled": True}
        sha = meta.get("sha256", "")
        status = seen.get(sha)
        if status is None:
            status = (_verify_deep(backend, sha) if deep
                      else _verify_shallow(sizes, sha, meta.get("size")))
            seen[sha] = status      # dedup: shared content is checked once
        if status == "missing":
            missing.append(rel)
        elif status == "bad":
            mismatched.append(rel)
        if progress:
            progress(i, total)
    return {"ok": not mismatched and not missing, "checked": total,
            "mismatched": mismatched, "missing": missing, "deep": bool(deep)}


def _verify_deep(backend, sha: str) -> str:
    """"missing" only for a real not-found; a failed read raises."""
    import hashlib
    data = _get_or_none(backend, object_key(sha))
    if data is None:
        return "missing"
    return "ok" if hashlib.sha256(data).hexdigest() == sha else "bad"


def _verify_shallow(sizes: dict[str, int], sha: str, expected_size) -> str:
    """Presence and size, from the single enumeration `object_sizes()` already
    did. A size is a function of the bytes, so a wrong size proves damage — a
    right one doesn't prove health, which is why the result reports its depth."""
    stored = sizes.get(sha)
    if stored is None:
        return "missing"
    if expected_size is not None and stored != expected_size:
        return "bad"
    return "ok"


# ── restore ─────────────────────────────────────────────────────────────────

def _expand_relpaths(ref, relpaths: list[str]) -> list[str]:
    files = snapshot_files(ref)
    out: list[str] = []
    for rel in relpaths:
        rel = rel.rstrip("/")
        if rel in files:
            out.append(rel)
        else:
            prefix = rel + "/"
            out.extend(f for f in files if f.startswith(prefix))
    return sorted(set(out))


def preview_restore(ref, relpaths: list[str], dest_dir: Path) -> dict:
    """`refused` lists manifest paths that would land outside `dest_dir`; they
    are in neither other list, and `restore` will not write them."""
    files, refused = split_safe(_expand_relpaths(ref, relpaths))
    creates, overwrites = [], []
    for rel in files:
        (overwrites if (Path(dest_dir) / rel).exists() else creates).append(rel)
    return {"creates": creates, "overwrites": overwrites, "files": files,
            "refused": refused}


def restore(ref, relpaths: list[str], dest_dir: Path, *, overwrite: bool = False,
            should_cancel=None, progress=None) -> dict:
    """Restore `relpaths` (files or folders) from one snapshot into `dest_dir`.
    `skipped` counts files left alone because they exist; `missing` lists files
    whose object isn't in the backup. An unreadable manifest or object raises
    (`BackupDestinationError`) rather than reading as absent (R-BACKUP-PUBLISH-6).

    The manifest is data read from the destination, so its paths are checked
    before anything is written (`contain`, R-BACKUP-PUBLISH-8): one that is
    absolute or climbs out with `..` is never joined to `dest_dir`; it is listed
    in `refused` and the rest of the restore goes ahead. An entry whose object
    name isn't a SHA-256 is `missing`: it names nothing in the pool."""
    cancelled = should_cancel or (lambda: False)
    manifest = read_manifest(ref)
    if manifest is None:
        raise BackupError(f"No manifest at: {ref}")
    meta_by_rel = manifest.get("files", {})
    backend, _key = _resolve(ref)
    dest_dir = Path(dest_dir)
    files, refused = split_safe(_expand_relpaths(ref, relpaths))
    total = len(files)
    written = skipped = 0
    missing: list[str] = []
    for i, rel in enumerate(files, 1):
        if cancelled():
            return {"cancelled": True, "written": written, "skipped": skipped,
                    "missing": missing, "refused": refused}
        dst = dest_dir / rel
        if dst.exists() and not overwrite:
            skipped += 1
        else:
            meta = meta_by_rel.get(rel, {})
            sha = meta.get("sha256", "")
            if not is_sha256(sha):
                missing.append(rel)           # no such object can exist in the pool
                if progress:
                    progress(i, total)
                continue
            key = object_key(sha)
            try:
                backend.get_file(key, dst)
            except _ABSENT:
                missing.append(rel)           # not "existing": the backup lacks it
                if progress:
                    progress(i, total)
                continue
            except BackupError:
                raise
            except OSError as exc:
                raise BackupDestinationError(f"Couldn't restore {rel}: {exc}") from exc
            # Restore the file's own capture-time mtime: an object's timestamp is
            # when it was stored, which says nothing about the frame.
            mtime = meta.get("mtime")
            if mtime:
                try:
                    os.utime(dst, (mtime, mtime))
                except OSError:
                    pass
            written += 1
        if progress:
            progress(i, total)
    return {"written": written, "skipped": skipped, "missing": missing,
            "refused": refused, "total": total}
