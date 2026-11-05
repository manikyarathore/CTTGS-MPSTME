"""Backups of everything: database rows (as JSON, so SQLite and PostgreSQL both work) plus uploaded files and each
run's input copies, stored once per content in one zip. Automatic every TT_BACKUP_HOURS, before every restore,
and on demand. Restoring on another computer works too: file paths are moved to the new data folder."""
import datetime as dt
import hashlib
import io
import json
import logging
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

from sqlalchemy import delete, insert, select, text

from .. import config
from ..db import session as dbs
from ..db.models import Base, Run

log = logging.getLogger("timetable.backup")
_lock = threading.Lock()
NAME = re.compile(r"^backup-\d{8}-\d{6}(-[a-z0-9-]+)?\.zip$")


def folder() -> Path:
    d = config.cfg.home / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _enc(v):
    if isinstance(v, dt.datetime):
        return {"__dt": v.isoformat()}
    return v


def _dec(v):
    if isinstance(v, dict) and set(v) == {"__dt"}:
        return dt.datetime.fromisoformat(v["__dt"])
    return v


def _files_to_keep():
    """uploads and each run's own input copies (Excel exports are rebuilt on demand, so they are left out)"""
    home = config.cfg.home
    out = [p for p in (home / "uploads").glob("*") if p.is_file()]
    out += [p for p in (home / "runs").glob("*/inputs/*") if p.is_file()]
    return out


def make(reason="manual"):
    """-> backup file name"""
    with _lock:
        reason = re.sub(r"[^a-z0-9-]+", "-", reason.lower()).strip("-")[:40] or "manual"
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"backup-{stamp}-{reason}.zip"
        path = folder() / name
        n = 1
        while path.exists():                      # two backups in the same second
            n += 1
            name = f"backup-{stamp}-{reason}-{n}.zip"
            path = folder() / name
        home = config.cfg.home
        data, counts = {}, {}
        with dbs.engine.connect() as conn:
            for t in Base.metadata.sorted_tables:
                rows = [{k: _enc(v) for k, v in r.items()} for r in conn.execute(select(t)).mappings()]
                data[t.name] = rows
                counts[t.name] = len(rows)
        files, blobs = {}, {}
        for p in _files_to_keep():
            b = p.read_bytes()
            h = hashlib.sha256(b).hexdigest()
            files[str(p.relative_to(home))] = h
            blobs[h] = b
        manifest = {"app": "mpstme-timetable", "version": config.VERSION, "created": dt.datetime.now().isoformat(),
                    "reason": reason, "home": str(home), "tables": counts, "files": files}
        tmp = path.with_suffix(".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
            z.writestr("data.json", json.dumps(data, default=str))
            for h, b in blobs.items():
                z.writestr(f"files/{h}", b)
        tmp.rename(path)
        prune()
        log.info("backup written: %s (%d files)", name, len(files))
        return name


def prune():
    keep = max(config.cfg.backup_keep, 1)
    for p in sorted(folder().glob("backup-*.zip"), key=lambda p: p.name, reverse=True)[keep:]:
        p.unlink(missing_ok=True)


def listing():
    out = []
    for p in sorted(folder().glob("backup-*.zip"), key=lambda p: p.name, reverse=True):
        try:
            with zipfile.ZipFile(p) as z:
                m = json.loads(z.read("manifest.json"))
        except Exception:  # noqa
            m = {}
        out.append({"name": p.name, "size": p.stat().st_size, "created": m.get("created"),
                    "reason": m.get("reason", ""), "version": m.get("version"),
                    "runs": (m.get("tables") or {}).get("runs"), "files": len(m.get("files") or {})})
    return out


def path_of(name) -> Path:
    if not NAME.match(name or ""):
        raise ValueError("not a backup name")
    p = folder() / name
    if not p.exists():
        raise FileNotFoundError(name)
    return p


def _check_zip(z):
    names = set(z.namelist())
    if not {"manifest.json", "data.json"} <= names:
        raise ValueError("this is not a timetable backup (manifest.json / data.json missing)")
    m = json.loads(z.read("manifest.json"))
    if m.get("app") != "mpstme-timetable":
        raise ValueError("this is not a timetable backup")
    return m


def restore_bytes(blob: bytes):
    """restore from an uploaded backup zip"""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        _check_zip(z)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    p = folder() / f"backup-{stamp}-uploaded.zip"
    p.write_bytes(blob)
    return restore(p.name)


def restore(name):
    """replaces the database and files with the backup's. A backup of the current state is made first."""
    src = path_of(name)
    with dbs.session_scope() as db:
        if db.scalar(select(Run).where(Run.status.in_(("queued", "running")))):
            raise ValueError("a generation is running — stop it before restoring")
    safety = make("before-restore")
    home = config.cfg.home
    with _lock, zipfile.ZipFile(src) as z:
        m = _check_zip(z)
        data = json.loads(z.read("data.json"))
        old_home = m.get("home", "")
        # files first (all go under the data folder; names are checked so nothing escapes it)
        for rel, h in (m.get("files") or {}).items():
            dst = (home / rel).resolve()
            if not str(dst).startswith(str(home.resolve())):
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(f"files/{h}"))

        def move(p):
            return str(home) + p[len(old_home):] if old_home and isinstance(p, str) and p.startswith(old_home) else p

        tables = {t.name: t for t in Base.metadata.sorted_tables}
        with dbs.engine.begin() as conn:
            for t in reversed(Base.metadata.sorted_tables):
                conn.execute(delete(t))
            for t in Base.metadata.sorted_tables:
                rows = data.get(t.name) or []
                cols = {c.name for c in t.columns}
                clean = []
                for r in rows:
                    r = {k: _dec(v) for k, v in r.items() if k in cols}
                    if t.name == "input_files" and "path" in r:
                        r["path"] = move(r["path"])
                    if t.name == "runs" and isinstance(r.get("files"), list):
                        r["files"] = [{**f, "path": move(f.get("path"))} for f in r["files"]]
                    clean.append(r)
                for i in range(0, len(clean), 500):
                    conn.execute(insert(t), clean[i:i + 500])
            if dbs.engine.dialect.name == "postgresql":       # ids were inserted explicitly: move sequences on
                for name_, t in tables.items():
                    if "id" in t.columns:
                        conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{name_}', 'id'), "
                                          f"COALESCE((SELECT MAX(id) FROM {name_}), 0) + 1, false)"))
    # Excel exports of restored runs are rebuilt when next downloaded
    for d in (home / "runs").glob("*/exports"):
        shutil.rmtree(d, ignore_errors=True)
    from . import preview, runs
    with runs._cache_lock:
        runs._cache.clear()
    with preview._lock:
        preview._cache.clear()
    with dbs.session_scope() as db:
        for r in db.scalars(select(Run)):
            r.exports_stale = True
    log.info("restored %s (safety copy %s)", name, safety)
    return {"restored": name, "safety_backup": safety, "tables": m.get("tables"), "from_version": m.get("version")}


def delete_backup(name):
    path_of(name).unlink()


# ---------------------------------------------------------------- automatic backups
_stop = threading.Event()


def newest_age_hours():
    b = sorted(folder().glob("backup-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    return (time.time() - b[0].stat().st_mtime) / 3600 if b else None


def start_scheduler():
    hours = config.cfg.backup_hours
    if hours <= 0:
        return None
    _stop.clear()

    def loop():
        while not _stop.wait(30):
            try:
                age = newest_age_hours()
                if age is None or age >= hours:
                    with dbs.session_scope() as db:
                        busy = db.scalar(select(Run).where(Run.status == "running"))
                    if not busy:
                        make("auto")
            except Exception:  # noqa
                log.exception("automatic backup failed")
            if _stop.wait(570):              # look again in ten minutes
                break

    t = threading.Thread(target=loop, daemon=True, name="backup")
    t.start()
    return t


def stop_scheduler():
    _stop.set()
