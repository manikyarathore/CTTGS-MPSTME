"""Uploaded files, settings and overrides."""
import hashlib
import re
import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..db.models import KV, InputFile
from ..engine import ingest
from ..engine.settings import Inputs, Overrides, Settings

KINDS = ("rooms", "labs", "load", "availability")
REQUIRED = ("rooms", "labs", "load")          # availability is optional


def save_upload(db: Session, filename, data: bytes, kind=None, keep_other_loads=False):
    if not filename.lower().endswith((".xlsx", ".xlsm")):
        raise ValueError(f"{filename}: only .xlsx / .xlsm files are accepted")
    if len(data) > config.cfg.max_upload_mb * 1024 * 1024:
        raise ValueError(f"{filename}: larger than {config.cfg.max_upload_mb} MB")
    sha = hashlib.sha256(data).hexdigest()
    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(filename).name)
    path = config.cfg.home / "uploads" / f"{sha[:12]}_{safe}"
    path.write_bytes(data)
    detected = ingest.detect_kind(path)
    if kind is None:
        kind = detected
    if kind not in KINDS:
        path.unlink(missing_ok=True)
        raise ValueError(f"{filename}: could not tell what this file is (expected classrooms, labs, "
                         f"load-allocation or faculty availability workbook)")
    if detected and detected != kind:
        path.unlink(missing_ok=True)
        raise ValueError(f"{filename}: looks like a '{detected}' file, not '{kind}'")
    if not (kind == "load" and keep_other_loads):
        for f in db.scalars(select(InputFile).where(InputFile.kind == kind, InputFile.active)):
            f.active = False
    rec = InputFile(kind=kind, filename=filename, path=str(path), sha256=sha, size=len(data), active=True)
    db.add(rec)
    db.commit()
    purge_old_uploads(db)
    return rec


def purge_old_uploads(db, keep=5):
    """runs keep their own copies, so only the newest few inactive uploads per kind are kept on disk"""
    for kind in KINDS:
        old = list(db.scalars(select(InputFile).where(InputFile.kind == kind, InputFile.active.is_(False))
                              .order_by(InputFile.id.desc())))[keep:]
        active_paths = {f.path for f in db.scalars(select(InputFile).where(InputFile.active))}
        for f in old:
            if f.path not in active_paths:
                Path(f.path).unlink(missing_ok=True)
            db.delete(f)
    db.commit()


def active_files(db: Session):
    return list(db.scalars(select(InputFile).where(InputFile.active).order_by(InputFile.kind, InputFile.id)))


def inputs_from(files):
    inp = Inputs()
    for f in files:
        k, p = (f["kind"], f["path"]) if isinstance(f, dict) else (f.kind, f.path)
        if k == "rooms":
            inp.rooms = p
        elif k == "labs":
            inp.labs = p
        elif k == "load":
            inp.loads.append(p)
        elif k == "availability":
            inp.availability = p
    return inp


def missing_kinds(files):
    have = {f["kind"] if isinstance(f, dict) else f.kind for f in files}
    return [k for k in REQUIRED if k not in have]


def snapshot_files(files, run_dir: Path):
    """copy inputs into the run folder so a run can always be rebuilt exactly"""
    d = run_dir / "inputs"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        dst = d / Path(f.path).name
        shutil.copy2(f.path, dst)
        out.append({"kind": f.kind, "filename": f.filename, "path": str(dst)})
    return out


# ---------------------------------------------------------------- settings / overrides
def get_doc(db, key):
    row = db.get(KV, key)
    return dict(row.value) if row else {}


def put_doc(db, key, value):
    row = db.get(KV, key)
    if row:
        row.value = value
    else:
        db.add(KV(key=key, value=value))
    db.commit()


def get_settings(db) -> Settings:
    return Settings.from_dict({**Settings().to_dict(), **get_doc(db, "settings")})


def put_settings(db, patch: dict):
    cur = get_settings(db).to_dict()
    bad = [k for k in patch if k not in cur]
    if bad:
        raise ValueError(f"unknown setting(s): {', '.join(bad)}")
    cur.update(patch)
    s = Settings.from_dict(cur)
    if isinstance(s.term, str):
        s.term = s.term.upper()
    errs = s.validate()
    if errs:
        raise ValueError("; ".join(errs))
    put_doc(db, "settings", s.to_dict())
    return s


def get_overrides(db) -> Overrides:
    ov = Overrides.from_dict(get_doc(db, "overrides"))
    ov.hod = hod_flags(db)              # kept in its own document; rides along so runs see who is HOD
    return ov


def put_override(db, section, key, value):
    ov = get_overrides(db).to_dict()
    ov.pop("hod", None)
    if section not in ov:
        raise ValueError(f"unknown override section {section}")
    if value is None:
        ov[section].pop(key, None)
    else:
        ov[section][key] = value
    put_doc(db, "overrides", ov)
    return ov


def hod_flags(db) -> dict:
    """{faculty name: True/False} set by the admin; anyone not listed falls back to the load sheet's designation"""
    return get_doc(db, "hod") or {}


from ..engine.settings import is_hod, HOD_RE  # noqa: E402,F401  (kept here for older imports)
