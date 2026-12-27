"""Portable sanitized SQLite backup & restore for CKA Arena (no API keys)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time
from typing import Any

from app import config, db

EPHEMERAL_TABLES: tuple[str, ...] = (
    "terminal_sessions",
    "command_audit",
    "generation_requests",
    "llm_generations",
)

PERSONAL_TABLES: tuple[str, ...] = (
    "sessions",
    "session_items",
    "check_runs",
    "study_progress",
    "study_activity",
    "archetype_mastery",
    "drill_memory",
    "custom_drill_cards",
    "user_settings",
    "question_feedback",
)

_USAGE_RESET_VALUES: dict[str, Any] = {
    "times_used": 0,
    "last_used_at": None,
    "first_try_pass_count": 0,
    "avg_solve_seconds": None,
    "calibrated_minutes": None,
}

COUNT_QUERIES: tuple[tuple[str, str], ...] = (
    ("published_questions", "SELECT COUNT(*) FROM bank_questions WHERE state = 'published'"),
    ("total_bank_questions", "SELECT COUNT(*) FROM bank_questions"),
    ("study_progress", "SELECT COUNT(*) FROM study_progress"),
    ("study_activity", "SELECT COUNT(*) FROM study_activity"),
    ("archetype_mastery", "SELECT COUNT(*) FROM archetype_mastery"),
    ("sessions", "SELECT COUNT(*) FROM sessions"),
    ("session_items", "SELECT COUNT(*) FROM session_items"),
    ("check_runs", "SELECT COUNT(*) FROM check_runs"),
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_counts(conn: sqlite3.Connection) -> dict[str, int]:
    existing = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    counts: dict[str, int] = {}
    for key, query in COUNT_QUERIES:
        tbl = query.split(" FROM ", 1)[1].split(" ", 1)[0]
        if tbl in existing:
            counts[key] = int(conn.execute(query).fetchone()[0])
        else:
            counts[key] = 0
    return counts


def _cleanup_sidecars(db_file: Path) -> None:
    for suffix in ("-wal", "-shm"):
        side = Path(f"{db_file}{suffix}")
        if side.exists():
            try:
                side.unlink()
            except OSError:
                pass


def create_backup(
    src_path: Path | None = None,
    dst_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Create a clean, portable, single-file SQLite snapshot + manifest.json."""
    src = src_path or db.db_path()
    dst = dst_path or config.BACKUP_DB_PATH
    manifest = manifest_path or config.BACKUP_MANIFEST_PATH

    if not src.is_file():
        raise FileNotFoundError(f"source database not found: {src}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    _cleanup_sidecars(tmp_path)
    if tmp_path.exists():
        tmp_path.unlink()

    try:
        src_conn = sqlite3.connect(src, timeout=15)
        tmp_conn = sqlite3.connect(tmp_path, timeout=15)
        try:
            src_conn.backup(tmp_conn)
        finally:
            src_conn.close()
            tmp_conn.close()

        snap = sqlite3.connect(tmp_path, timeout=15)
        try:
            snap.execute("PRAGMA journal_mode=DELETE")
            tables = {
                r[0]
                for r in snap.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            }
            if "sessions" in tables:
                snap.execute(
                    "UPDATE sessions SET status = 'finished',"
                    " finished_at = COALESCE(finished_at, started_at)"
                    " WHERE status = 'active'"
                )
            for tbl in EPHEMERAL_TABLES:
                if tbl in tables:
                    snap.execute(f'DELETE FROM "{tbl}"')
            snap.commit()
            snap.execute("VACUUM")
            counts = _collect_counts(snap)
        finally:
            snap.close()

        _cleanup_sidecars(tmp_path)
        os.replace(tmp_path, dst)
    finally:
        _cleanup_sidecars(tmp_path)
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    meta = {
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "db_file": dst.name,
        "size_bytes": dst.stat().st_size,
        "sha256": _sha256(dst),
        "ai_keys_included": False,
        "counts": counts,
    }
    manifest.parent.mkdir(parents=True, exist_ok=True)
    tmp_manifest = manifest.with_name(f".{manifest.name}.{os.getpid()}.tmp")
    tmp_manifest.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_manifest, manifest)
    return meta


def restore_backup(
    backup_path: Path | None = None,
    dst_path: Path | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Restore SQLite database from portable backup snapshot."""
    src = backup_path or config.BACKUP_DB_PATH
    dst = dst_path or db.db_path()

    if not src.is_file():
        return {"restored": False, "reason": "backup_not_found", "source": str(src)}
    if dst.exists() and not force:
        return {"restored": False, "reason": "target_exists", "target": str(dst)}

    dst.parent.mkdir(parents=True, exist_ok=True)
    backup_before: str | None = None
    if dst.exists() and force:
        bak = dst.with_name(f"{dst.name}.pre-restore-{int(time.time())}.bak")
        shutil.copy2(dst, bak)
        backup_before = str(bak)
        _cleanup_sidecars(dst)

    tmp_dst = dst.with_name(f".{dst.name}.{os.getpid()}.restore.tmp")
    try:
        shutil.copy2(src, tmp_dst)
        os.replace(tmp_dst, dst)
    finally:
        if tmp_dst.exists():
            try:
                tmp_dst.unlink()
            except OSError:
                pass

    _cleanup_sidecars(dst)
    db._WAL_INITIALIZED.discard(dst)

    if dst.resolve() == db.db_path().resolve():
        db.init_db(auto_restore=False)

    conn = sqlite3.connect(dst, timeout=15)
    try:
        counts = _collect_counts(conn)
    finally:
        conn.close()

    res: dict[str, Any] = {
        "restored": True,
        "source": str(src),
        "target": str(dst),
        "counts": counts,
    }
    if backup_before:
        res["pre_restore_backup"] = backup_before
    return res


def status_report(
    src_path: Path | None = None,
    backup_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Return status of live database vs portable backup snapshot."""
    src = src_path or db.db_path()
    bak = backup_path or config.BACKUP_DB_PATH
    man = manifest_path or config.BACKUP_MANIFEST_PATH

    live_info: dict[str, Any] = {"exists": src.is_file(), "path": str(src)}
    if src.is_file():
        live_info["size_bytes"] = src.stat().st_size
        conn = sqlite3.connect(src, timeout=10)
        try:
            live_info["counts"] = _collect_counts(conn)
        finally:
            conn.close()

    bak_info: dict[str, Any] = {"exists": bak.is_file(), "path": str(bak)}
    if bak.is_file():
        bak_info["size_bytes"] = bak.stat().st_size
        bak_info["sha256"] = _sha256(bak)
        conn = sqlite3.connect(bak, timeout=10)
        try:
            bak_info["counts"] = _collect_counts(conn)
        finally:
            conn.close()

    manifest_data = json.loads(man.read_text(encoding="utf-8")) if man.is_file() else None
    return {"live": live_info, "backup": bak_info, "manifest": manifest_data}


def create_clean_seed_backup(
    dst_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Create a fresh, progress-free portable snapshot seeded strictly from scenarios/seed/*.json."""
    from app import bank, seed

    dst = dst_path or config.BACKUP_DB_PATH
    manifest = manifest_path or config.BACKUP_MANIFEST_PATH
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = dst.parent / f".clean-seed-{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    orig_data_dir = config.DATA_DIR
    try:
        config.DATA_DIR = tmp_dir
        db._WAL_INITIALIZED.clear()
        db.init_db(auto_restore=False)
        for _path, env in seed.load_seeds():
            bank.publish_question(env, source="seed", state="published")
        return create_backup(
            src_path=tmp_dir / "cka_arena.db",
            dst_path=dst,
            manifest_path=manifest,
        )
    finally:
        config.DATA_DIR = orig_data_dir
        db._WAL_INITIALIZED.clear()
        shutil.rmtree(tmp_dir, ignore_errors=True)


def create_published_bank_backup(
    src_path: Path | None = None,
    dst_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Create a clean, progress-free snapshot keeping all published bank_questions only."""
    src = src_path or db.db_path()
    dst = dst_path or config.BACKUP_DB_PATH
    manifest = manifest_path or config.BACKUP_MANIFEST_PATH

    if not src.is_file():
        raise FileNotFoundError(f"source database not found: {src}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    _cleanup_sidecars(tmp_path)
    if tmp_path.exists():
        tmp_path.unlink()

    try:
        src_conn = sqlite3.connect(src, timeout=15)
        tmp_conn = sqlite3.connect(tmp_path, timeout=15)
        try:
            src_conn.backup(tmp_conn)
        finally:
            src_conn.close()
            tmp_conn.close()

        snap = sqlite3.connect(tmp_path, timeout=15)
        try:
            snap.execute("PRAGMA journal_mode=DELETE")
            tables = {
                r[0]
                for r in snap.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            }
            for tbl in EPHEMERAL_TABLES + PERSONAL_TABLES:
                if tbl in tables:
                    snap.execute(f'DELETE FROM "{tbl}"')
            if "bank_questions" in tables:
                snap.execute("DELETE FROM bank_questions WHERE state != 'published'")
                # Deduplicate by envelope.id, preferring source='seed' over source='llm'.
                rows = snap.execute(
                    "SELECT id, source, json_extract(envelope_json, '$.id') AS env_id"
                    " FROM bank_questions"
                    " ORDER BY CASE WHEN source = 'seed' THEN 0 ELSE 1 END, id"
                ).fetchall()
                seen_env_ids: set[str] = set()
                dup_ids: list[str] = []
                for row_id, _src, env_id in rows:
                    key = str(env_id or "").strip()
                    if not key:
                        continue
                    if key in seen_env_ids:
                        dup_ids.append(row_id)
                    else:
                        seen_env_ids.add(key)
                for dup_id in dup_ids:
                    snap.execute("DELETE FROM bank_questions WHERE id = ?", (dup_id,))
                cols = {
                    r[1] for r in snap.execute("PRAGMA table_info(bank_questions)").fetchall()
                }
                updates = [
                    (col, val) for col, val in _USAGE_RESET_VALUES.items() if col in cols
                ]
                if updates:
                    set_sql = ", ".join(f'"{col}" = ?' for col, _ in updates)
                    snap.execute(
                        f"UPDATE bank_questions SET {set_sql}",
                        tuple(val for _, val in updates),
                    )
            snap.commit()
            snap.execute("VACUUM")
            counts = _collect_counts(snap)
        finally:
            snap.close()

        _cleanup_sidecars(tmp_path)
        os.replace(tmp_path, dst)
    finally:
        _cleanup_sidecars(tmp_path)
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    meta = {
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "db_file": dst.name,
        "size_bytes": dst.stat().st_size,
        "sha256": _sha256(dst),
        "ai_keys_included": False,
        "counts": counts,
    }
    manifest.parent.mkdir(parents=True, exist_ok=True)
    tmp_manifest = manifest.with_name(f".{manifest.name}.{os.getpid()}.tmp")
    tmp_manifest.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_manifest, manifest)
    return meta


def sync_bank_from_backup(
    backup_path: Path | None = None,
    dst_path: Path | None = None,
) -> dict[str, Any]:
    """Import missing published bank_questions from backup without overwriting user progress."""
    src = backup_path or config.BACKUP_DB_PATH
    dst = dst_path or db.db_path()

    if not src.is_file():
        return {"synced": False, "reason": "backup_not_found", "imported": 0}
    if not dst.exists():
        res = restore_backup(backup_path=src, dst_path=dst, force=False)
        return {
            "synced": bool(res.get("restored")),
            "restored_full": True,
            "imported": (res.get("counts") or {}).get("published_questions", 0),
            "skipped": 0,
            "counts": res.get("counts") or {},
        }

    if dst.resolve() == db.db_path().resolve():
        db.init_db(auto_restore=False)

    src_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=15)
    src_conn.row_factory = sqlite3.Row
    dst_conn = sqlite3.connect(dst, timeout=15)
    try:
        src_cols = [r[1] for r in src_conn.execute("PRAGMA table_info(bank_questions)").fetchall()]
        dst_cols = [r[1] for r in dst_conn.execute("PRAGMA table_info(bank_questions)").fetchall()]
        shared_cols = [c for c in src_cols if c in dst_cols]
        if not shared_cols:
            return {"synced": False, "reason": "missing_bank_questions_table", "imported": 0}

        existing_ids = {
            r[0] for r in dst_conn.execute("SELECT id FROM bank_questions").fetchall()
        }
        existing_hashes = {
            r[0]
            for r in dst_conn.execute(
                "SELECT envelope_hash FROM bank_questions WHERE envelope_hash IS NOT NULL AND envelope_hash != ''"
            ).fetchall()
        }
        existing_env_ids = {
            r[0]
            for r in dst_conn.execute(
                "SELECT json_extract(envelope_json, '$.id') FROM bank_questions"
                " WHERE json_valid(envelope_json)"
            ).fetchall()
            if r[0]
        }

        select_sql = ", ".join(f'"{c}"' for c in shared_cols)
        rows = src_conn.execute(
            f"SELECT {select_sql}, json_extract(envelope_json, '$.id') AS __env_id"
            " FROM bank_questions WHERE state = 'published'"
            " ORDER BY CASE WHEN source = 'seed' THEN 0 ELSE 1 END, id"
        ).fetchall()

        placeholders = ", ".join("?" for _ in shared_cols)
        insert_sql = f'INSERT INTO bank_questions ({select_sql}) VALUES ({placeholders})'
        imported = 0
        skipped = 0
        for row in rows:
            row_id = row["id"]
            env_hash = row["envelope_hash"] if "envelope_hash" in shared_cols else None
            env_id = str(row["__env_id"] or "").strip()
            if (
                row_id in existing_ids
                or (env_hash and env_hash in existing_hashes)
                or (env_id and env_id in existing_env_ids)
            ):
                skipped += 1
                continue
            values = [
                _USAGE_RESET_VALUES[c] if c in _USAGE_RESET_VALUES else row[c]
                for c in shared_cols
            ]
            dst_conn.execute(insert_sql, values)
            existing_ids.add(row_id)
            if env_hash:
                existing_hashes.add(env_hash)
            if env_id:
                existing_env_ids.add(env_id)
            imported += 1
        dst_conn.commit()
        counts = _collect_counts(dst_conn)
    finally:
        src_conn.close()
        dst_conn.close()

    return {
        "synced": True,
        "restored_full": False,
        "imported": imported,
        "skipped": skipped,
        "counts": counts,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "status"
    force = "--force" in args
    clean_bank_only = "--clean-bank-only" in args
    published_only = "--published-only" in args

    if cmd == "create":
        if published_only:
            meta = create_published_bank_backup()
        elif clean_bank_only:
            meta = create_clean_seed_backup()
        else:
            meta = create_backup()
        print(json.dumps(meta, indent=2))
        return 0
    if cmd == "restore":
        res = restore_backup(force=force)
        print(json.dumps(res, indent=2))
        return 0 if res.get("restored") else 1
    if cmd == "sync-bank":
        res = sync_bank_from_backup()
        print(json.dumps(res, indent=2))
        return 0 if res.get("synced") else 1
    if cmd == "status":
        print(json.dumps(status_report(), indent=2))
        return 0

    print(
        "usage: python -m app.backup [create [--published-only | --clean-bank-only] | restore [--force] | sync-bank | status]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
