from pathlib import Path
from typing import Optional

import difflib

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..db.models import InputFile, Run, User
from ..db.session import get_db
from ..engine import export as X, ical
from ..engine.verify import rule_table
from ..services import backup as BK, notify, preview, runs, store
from ..services import auth as A
from ..services.auth import admin_only, any_user, dean_or_admin, hash_password, make_token, verify_password, ROLES

api = APIRouter(prefix="/api")


def bad(e):
    raise HTTPException(400, str(e))


# ======================================================================== meta / auth
@api.get("/health")
def health():
    return {"ok": True, "version": config.VERSION}


@api.get("/info")
def info():
    d = {"version": config.VERSION, "auth": config.cfg.auth}
    if not config.cfg.auth:
        d["home"] = str(config.cfg.home)
    return d


class LoginIn(BaseModel):
    username: str
    password: str


@api.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    if not A.login_allowed(ip):
        raise HTTPException(429, "too many failed logins — wait 10 minutes")
    u = db.scalar(select(User).where(User.username == body.username))
    if not u or not verify_password(body.password, u.password_hash):
        A.login_failed(ip)
        raise HTTPException(401, "wrong username or password")
    A.login_ok(ip)
    return {"access_token": make_token(u), "token_type": "bearer", "role": u.role, "username": u.username,
            "must_change_password": bool(u.must_change_password)}


@api.get("/auth/me")
def me(p=Depends(any_user), db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.username == p.username))
    return {"username": p.username, "role": p.role, "must_change_password": bool(u and u.must_change_password),
            "faculty_name": u.faculty_name if u else None, "division": u.division if u else None}


@api.post("/download-token")
def download_token(p=Depends(any_user), db: Session = Depends(get_db)):
    """short-lived token (10 min) to put in download / calendar links"""
    if not config.cfg.auth:
        return {"token": ""}
    u = db.scalar(select(User).where(User.username == p.username))
    return {"token": make_token(u, scope="download", minutes=10)}


class UserIn(BaseModel):
    username: str
    password: str = Field(min_length=6)
    role: str = "student"
    email: Optional[str] = None
    faculty_name: Optional[str] = Field(None, description="their name in the load sheet (faculty)")
    division: Optional[str] = Field(None, description='their class, e.g. "CSBS S5 Div A" (students)')
    notify: bool = True


class UserPatch(BaseModel):
    role: Optional[str] = None
    email: Optional[str] = None
    faculty_name: Optional[str] = None
    division: Optional[str] = None
    notify: Optional[bool] = None


def user_out(u: User):
    return {"id": u.id, "username": u.username, "role": u.role, "email": u.email, "faculty_name": u.faculty_name,
            "division": u.division, "notify": u.notify is not False}


def _check_email(e):
    if e and not __import__("re").fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e):
        bad(f"'{e}' is not an email address")


@api.get("/users", dependencies=[Depends(admin_only)])
def list_users(db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User))]


@api.post("/users", dependencies=[Depends(admin_only)])
def add_user(body: UserIn, db: Session = Depends(get_db)):
    if body.role not in ROLES:
        bad(f"role must be one of {ROLES}")
    if db.scalar(select(User).where(User.username == body.username)):
        bad("username taken")
    _check_email(body.email)
    u = User(username=body.username, password_hash=hash_password(body.password), role=body.role,
             email=body.email or None, faculty_name=body.faculty_name or None, division=body.division or None,
             notify=body.notify)
    db.add(u)
    db.commit()
    return user_out(u)


@api.patch("/users/{username}", dependencies=[Depends(admin_only)])
def patch_user(username: str, body: UserPatch, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.username == username))
    if not u:
        raise HTTPException(404, "no such user")
    d = body.model_dump(exclude_unset=True)
    if "role" in d:
        if d["role"] not in ROLES:
            bad(f"role must be one of {ROLES}")
        if u.role == "admin" and d["role"] != "admin" and \
                len(list(db.scalars(select(User).where(User.role == "admin")))) == 1:
            bad("cannot remove the last admin")
    _check_email(d.get("email"))
    for k, v in d.items():
        setattr(u, k, v if v != "" else None)
    db.commit()
    return user_out(u)


class PasswordIn(BaseModel):
    password: str = Field(min_length=6)


@api.put("/users/{username}/password")
def set_password(username: str, body: PasswordIn, db: Session = Depends(get_db), p=Depends(any_user)):
    if p.username != username and p.role != "admin":
        raise HTTPException(403, "can only change your own password")
    u = db.scalar(select(User).where(User.username == username))
    if not u:
        raise HTTPException(404, "no such user")
    u.password_hash = hash_password(body.password)
    u.must_change_password = False
    db.commit()
    return {"ok": True}


@api.delete("/users/{username}", dependencies=[Depends(admin_only)])
def del_user(username: str, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.username == username))
    if not u:
        raise HTTPException(404, "no such user")
    if u.role == "admin" and len([x for x in db.scalars(select(User).where(User.role == "admin"))]) == 1:
        bad("cannot delete the last admin")
    db.delete(u)
    db.commit()
    return {"ok": True}


# ======================================================================== uploads
def file_out(f: InputFile):
    return {"id": f.id, "kind": f.kind, "filename": f.filename, "size": f.size, "active": f.active,
            "uploaded_at": iso(f.uploaded_at)}


@api.post("/upload", dependencies=[Depends(admin_only)])
async def upload_many(files: list[UploadFile] = File(...), keep_other_loads: bool = False,
                      db: Session = Depends(get_db)):
    """upload any number of workbooks; each one's kind is detected from its content"""
    out, errors = [], []
    for uf in files:
        try:
            out.append(file_out(store.save_upload(db, uf.filename, await uf.read(), None, keep_other_loads)))
        except ValueError as e:
            errors.append(str(e))
    act = store.active_files(db)
    return {"saved": out, "errors": errors, "active": [file_out(f) for f in act],
            "missing": store.missing_kinds(act)}


@api.post("/upload/{kind}", dependencies=[Depends(admin_only)])
async def upload_kind(kind: str, file: UploadFile = File(...), keep_other_loads: bool = False,
                      db: Session = Depends(get_db)):
    if kind not in store.KINDS:
        bad(f"kind must be one of {store.KINDS}")
    try:
        rec = store.save_upload(db, file.filename, await file.read(), kind, keep_other_loads)
    except ValueError as e:
        bad(e)
    act = store.active_files(db)
    return {"saved": file_out(rec), "active": [file_out(f) for f in act], "missing": store.missing_kinds(act)}


@api.get("/files", dependencies=[Depends(any_user)])
def files(all: bool = False, db: Session = Depends(get_db)):
    q = select(InputFile).order_by(InputFile.id.desc())
    if not all:
        q = q.where(InputFile.active)
    fs = list(db.scalars(q))
    return {"files": [file_out(f) for f in fs], "missing": store.missing_kinds([f for f in fs if f.active])}


@api.post("/files/{fid}/activate", dependencies=[Depends(admin_only)])
def activate(fid: int, db: Session = Depends(get_db)):
    f = db.get(InputFile, fid)
    if not f:
        raise HTTPException(404, "no such file")
    if f.kind != "load":
        for o in db.scalars(select(InputFile).where(InputFile.kind == f.kind, InputFile.active)):
            o.active = False
    f.active = True
    db.commit()
    return file_out(f)


@api.delete("/files/{fid}", dependencies=[Depends(admin_only)])
def deactivate(fid: int, db: Session = Depends(get_db)):
    f = db.get(InputFile, fid)
    if not f:
        raise HTTPException(404, "no such file")
    f.active = False
    db.commit()
    return {"ok": True}


# ======================================================================== data views & fixes
def _check_key(db, section, key, force):
    """refuse fixes for things that do not exist in the uploaded data (typos), unless force=true"""
    if force:
        return
    try:
        b = preview.builder(db)
    except Exception:
        return                                  # no data yet: cannot check
    known = {"courses": {s.course_key for s in b.sessions},
             "faculty": {s.faculty for s in b.sessions if not s.tba} | set(b.maxload),
             "divisions": {c.cid for c in b.cohorts.values()},
             "rooms": {r.code for r in b.rooms + b.labs} | set(store.get_overrides(db).rooms),
             "programme_rooms": {c.prog for c in b.cohorts.values()}}[section]
    if key not in known:
        sug = difflib.get_close_matches(key, list(known), n=1, cutoff=0.6)
        bad(f"'{key}' is not in the uploaded data" + (f" — did you mean '{sug[0]}'?" if sug else "")
            + " (add ?force=true to save it anyway)")


def _guard_load(db, section, key, value):
    """the extra-load limit is never broken by a fix made in the app"""
    msgs = preview.load_check(db, section, key, value)
    if msgs:
        bad("Not saved: " + "; ".join(msgs) + ". Give some of these hours to someone else first.")


def _pv(fn, db):
    try:
        return fn(db)
    except ValueError as e:
        bad(e)


@api.get("/validation-report", dependencies=[Depends(any_user)])
def validation_report(db: Session = Depends(get_db)):
    return _pv(preview.validation, db)


@api.get("/faculty", dependencies=[Depends(any_user)])
def faculty(db: Session = Depends(get_db)):
    return _pv(preview.faculty, db)


class FacultyIn(BaseModel):
    max_load: Optional[int] = None
    unavailable: Optional[list[tuple[str, int]]] = Field(
        None, description='[["Mon", 8], ["Fri", 16]] — day and clock hour. Replaces the availability sheet for this '
                          'person; leave out to keep the sheet\'s hours')


@api.put("/faculty/{name}", dependencies=[Depends(admin_only)])
def put_faculty(name: str, body: FacultyIn, force: bool = False, db: Session = Depends(get_db)):
    _check_key(db, "faculty", name, force)
    st = store.get_settings(db)
    days = st.days
    for d, h in body.unavailable or []:
        if not st.start_hour <= h < st.end_hour:
            bad(f"hour {h} is outside college hours")
        if d not in days:
            bad(f"unknown day {d}")
    val = {k: v for k, v in body.model_dump().items() if v is not None}
    _guard_load(db, "faculty", name, val)
    return store.put_override(db, "faculty", name, val)["faculty"][name]


class HodIn(BaseModel):
    hod: Optional[bool] = Field(None, description="true / false; null goes back to the load sheet's designation")


@api.put("/faculty/{name}/hod", dependencies=[Depends(admin_only)])
def put_hod(name: str, body: HodIn, force: bool = False, db: Session = Depends(get_db)):
    """mark someone as head of department (or not); this never changes the timetable"""
    _check_key(db, "faculty", name, force)
    flags = store.hod_flags(db)
    if body.hod is None:
        flags.pop(name, None)
    else:
        flags[name] = body.hod
    store.put_doc(db, "hod", flags)
    return {"name": name, "hod": store.is_hod(flags, name, preview.builder(db).desig.get(name, "")),
            "set_by_admin": name in flags}


@api.get("/rooms", dependencies=[Depends(any_user)])
def rooms(db: Session = Depends(get_db)):
    return _pv(preview.rooms, db)


class RoomIn(BaseModel):
    cap: Optional[int] = None
    enabled: bool = True


@api.put("/rooms/{code}", dependencies=[Depends(admin_only)])
def put_room(code: str, body: RoomIn, force: bool = False, db: Session = Depends(get_db)):
    _check_key(db, "rooms", code, force)
    return store.put_override(db, "rooms", code, body.model_dump())["rooms"][code]


@api.get("/programme-rooms", dependencies=[Depends(any_user)])
def programme_rooms(db: Session = Depends(get_db)):
    """rooms each programme owns (sheet + fixes). Rooms nobody owns are shared by all programmes."""
    b = _pv(preview.builder, db)
    progs = sorted({c.prog for c in b.cohorts.values()})
    ov = store.get_overrides(db).programme_rooms
    owned = {c for v in b.prog_rooms.values() for c in v}
    return {"programmes": [{"programme": p, "rooms": b.prog_rooms.get(p, []), "from_fix": p in ov} for p in progs],
            "shared": [r.code for r in b.rooms + b.labs if r.code not in owned]}


class ProgRoomsIn(BaseModel):
    rooms: list[str] = Field(description='room codes, e.g. ["E.CR.402", "E.CL.401"]; empty = shared rooms only')


@api.put("/programme-rooms/{programme}", dependencies=[Depends(admin_only)])
def put_programme_rooms(programme: str, body: ProgRoomsIn, force: bool = False, db: Session = Depends(get_db)):
    _check_key(db, "programme_rooms", programme, force)
    try:
        b = preview.builder(db)
        known = {r.code for r in b.rooms + b.labs}
        bad_rooms = [x for x in body.rooms if x not in known]
        if bad_rooms:
            bad(f"not in the room lists: {', '.join(bad_rooms)}")
    except ValueError:
        pass
    return store.put_override(db, "programme_rooms", programme, list(dict.fromkeys(body.rooms)))["programme_rooms"][programme]


@api.get("/courses", dependencies=[Depends(any_user)])
def courses(db: Session = Depends(get_db)):
    return _pv(preview.courses, db)


class CourseIn(BaseModel):
    key: str = Field(description="programme|sem|course, as listed by GET /api/courses")
    faculty: list[tuple[str, int, int]] = Field(description='[["Name", theory_hrs, practical_hrs], ...]')


@api.put("/courses", dependencies=[Depends(admin_only)])
def put_course(body: CourseIn, force: bool = False, db: Session = Depends(get_db)):
    _check_key(db, "courses", body.key, force)
    _guard_load(db, "courses", body.key, {"faculty": [list(x) for x in body.faculty]})
    return store.put_override(db, "courses", body.key, {"faculty": [list(x) for x in body.faculty]})["courses"][body.key]


@api.get("/divisions", dependencies=[Depends(any_user)])
def divisions(db: Session = Depends(get_db)):
    return _pv(preview.divisions, db)


class DivisionIn(BaseModel):
    n_div: Optional[int] = Field(None, ge=1)
    nb: Optional[int] = Field(None, ge=1)
    size: Optional[int] = Field(None, ge=1)


@api.put("/divisions/{cohort}", dependencies=[Depends(admin_only)])
def put_division(cohort: str, body: DivisionIn, force: bool = False, db: Session = Depends(get_db)):
    _check_key(db, "divisions", cohort, force)
    val = {k: v for k, v in body.model_dump().items() if v is not None}
    _guard_load(db, "divisions", cohort, val)
    return store.put_override(db, "divisions", cohort, val)["divisions"][cohort]


@api.get("/overrides", dependencies=[Depends(any_user)])
def overrides(db: Session = Depends(get_db)):
    return store.get_overrides(db).to_dict()


@api.delete("/overrides/{section}/{key}", dependencies=[Depends(admin_only)])
def del_override(section: str, key: str, db: Session = Depends(get_db)):
    try:
        return store.put_override(db, section, key, None)
    except ValueError as e:
        bad(e)


@api.get("/settings", dependencies=[Depends(any_user)])
def get_settings(db: Session = Depends(get_db)):
    return store.get_settings(db).to_dict()


@api.put("/settings", dependencies=[Depends(admin_only)])
def put_settings(patch: dict, db: Session = Depends(get_db)):
    try:
        return store.put_settings(db, patch).to_dict()
    except (ValueError, TypeError) as e:
        bad(e)


@api.post("/settings/reset", dependencies=[Depends(admin_only)])
def reset_settings(db: Session = Depends(get_db)):
    store.put_doc(db, "settings", {})
    return store.get_settings(db).to_dict()


# ======================================================================== runs
def iso(dt):
    """the database hands back naive UTC times; mark them as UTC for browsers"""
    if dt is None:
        return None
    from datetime import timezone
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


def run_out(r: Run, full=False):
    d = {"id": r.id, "status": r.status, "stage": r.stage, "message": r.message, "note": r.note,
         "parent_id": r.parent_id, "created_at": iso(r.created_at),
         "finished_at": iso(r.finished_at), "time_limit": r.time_limit, "trace": r.trace or [],
         "term": (r.settings or {}).get("term"), "stats": r.stats or {}, "scope": r.scope or [],
         "published_at": iso(r.published_at), "published_by": r.published_by,
         "files": [{"kind": f["kind"], "filename": f["filename"]} for f in (r.files or [])]}
    if r.status == "done":
        d["rules"] = rule_table(r.errors or {})
    if full:
        d["problems"] = r.problems or []
        d["report"] = [{"level": x[0], "area": x[1], "message": x[2]} for x in (r.report or [])]
    return d


class GenerateIn(BaseModel):
    time_limit: Optional[int] = Field(None, ge=10, le=7200)
    note: str = ""
    settings: Optional[dict] = Field(None, description="optional settings changes saved before the run")


@api.post("/generate", dependencies=[Depends(admin_only)])
def generate(body: GenerateIn = GenerateIn(), db: Session = Depends(get_db)):
    try:
        if body.settings:
            store.put_settings(db, body.settings)
        r = runs.create_run(db, body.time_limit, body.note)
    except (ValueError, TypeError) as e:
        bad(e)
    return run_out(r)


@api.get("/runs")
def list_runs(limit: int = 20, db: Session = Depends(get_db), p=Depends(any_user)):
    q = select(Run).order_by(Run.id.desc()).limit(limit)
    if viewer_only_published(p):
        q = q.where(Run.published_at.is_not(None))
    return [run_out(r) for r in db.scalars(q)]


def viewer_only_published(p) -> bool:
    """faculty and students see only the published timetable (admins see every run)"""
    return config.cfg.auth and p is not None and p.role != "admin"


def get_run(db, run_id, p=None) -> Run:
    if run_id is None:
        pub = db.scalar(select(Run).where(Run.published_at.is_not(None), Run.status == "done")
                        .order_by(Run.published_at.desc()))
        if viewer_only_published(p):
            if not pub:
                raise HTTPException(404, "no timetable has been published yet")
            return pub
        r = db.scalar(select(Run).where(Run.status == "done").order_by(Run.id.desc()))
        if not r:
            raise HTTPException(404, "no finished timetable yet — upload files and generate first")
        return r
    r = db.get(Run, run_id)
    if not r:
        raise HTTPException(404, f"no run {run_id}")
    if viewer_only_published(p) and r.published_at is None:
        raise HTTPException(403, "this timetable has not been published")
    return r


@api.get("/jobs/{run_id}")
@api.get("/runs/{run_id}")
def job(run_id: int, db: Session = Depends(get_db), p=Depends(any_user)):
    return run_out(get_run(db, run_id, p), full=True)


@api.delete("/runs/{run_id}", dependencies=[Depends(admin_only)])
def delete_run(run_id: int, db: Session = Depends(get_db)):
    r = get_run(db, run_id)
    if r.status in ("queued", "running"):
        bad("cannot delete a run that is in progress — stop it first")
    db.delete(r)
    db.commit()
    runs.delete_run_files(run_id)
    return {"ok": True}


@api.post("/runs/{run_id}/cancel", dependencies=[Depends(admin_only)])
def cancel_run(run_id: int, db: Session = Depends(get_db)):
    """stop a queued or running generation; a running one keeps the best timetable found so far"""
    try:
        return {"ok": True, "message": runs.cancel(db, get_run(db, run_id))}
    except ValueError as e:
        bad(e)


@api.get("/runs/{run_id}/history")
def run_history(run_id: int, db: Session = Depends(get_db), p=Depends(any_user)):
    return runs.history(db, get_run(db, run_id, p))


@api.post("/runs/{run_id}/undo", dependencies=[Depends(admin_only)])
def run_undo(run_id: int, db: Session = Depends(get_db)):
    r = get_run(db, run_id)
    try:
        e, conflicts, stats = runs.undo(db, r)
    except ValueError as ex:
        bad(ex)
    return {"ok": True, "undone": e.id, "sid": e.sid, "conflicts": conflicts, "rules": rule_table(r.errors or {})}


class ResolveIn(BaseModel):
    time_limit: Optional[int] = Field(None, ge=10, le=7200)
    note: str = ""
    only: list[str] = Field(default_factory=list, description='regenerate only these programmes ("CSBS") or '
                                                              'classes ("B Tech S3"); everything else stays put')


@api.post("/runs/{run_id}/resolve", dependencies=[Depends(admin_only)])
def resolve(run_id: int, body: ResolveIn = ResolveIn(), db: Session = Depends(get_db)):
    """new run that keeps every locked session of this run and re-generates the rest (or only `only`)"""
    parent = get_run(db, run_id)
    if parent.status != "done":
        bad("can only re-solve a finished run")
    scope = runs.scope_names(body.only)
    note = body.note or (f"{', '.join(scope)} regenerated from run {run_id}" if scope else f"re-solve of run {run_id}")
    try:
        return run_out(runs.create_run(db, body.time_limit, note, parent=parent, only=scope))
    except ValueError as e:
        bad(e)


@api.get("/runs/{run_id}/scopes", dependencies=[Depends(admin_only)])
def run_scopes(run_id: int, db: Session = Depends(get_db)):
    """programmes and classes in a run (for a partial re-solve)"""
    from ..db.models import Placement
    keys = [k for (k,) in db.execute(select(Placement.skey).where(Placement.run_id == run_id)) if k]
    progs = {}
    for k in keys:
        prog, sem = k.split("|")[:2]
        progs.setdefault(prog, set()).add(int(sem))
    return [{"programme": p, "classes": [f"{p} S{s}" for s in sorted(v)]} for p, v in sorted(progs.items())]


# ======================================================================== publish + email
class PublishIn(BaseModel):
    notify: bool = True
    message: str = Field("", max_length=2000, description="added to the email")
    force: bool = Field(False, description="publish even if some rules are broken")


@api.post("/runs/{run_id}/publish")
def publish(run_id: int, body: PublishIn = PublishIn(), db: Session = Depends(get_db), p=Depends(admin_only)):
    """make this the timetable faculty and students see, and email everyone who has an address"""
    r = get_run(db, run_id)
    if r.status != "done":
        bad(f"run {r.id} is {r.status} — only a finished timetable can be published")
    broken = sum(len(v) for v in (r.errors or {}).values())
    if broken and not body.force:
        bad(f"this timetable breaks {broken} rule(s); fix them or publish with force=true")
    for o in db.scalars(select(Run).where(Run.published_at.is_not(None), Run.id != r.id)):
        o.published_at, o.published_by = None, None
    from ..db.models import now
    r.published_at, r.published_by = now(), p.username
    db.commit()
    queued = skipped = 0
    if body.notify:
        queued, skipped = notify.queue_publish(db, r, runs.timetable_for(db, r), body.message.strip())
    mail = notify.mail_settings(db)
    msg = f"Run {r.id} is now the published timetable."
    if body.notify:
        msg += (f" Sending {queued} email(s)." if queued else
                f" Email is not set up, so {skipped} notification(s) were not sent." if skipped else
                " Nobody has an email address yet (add them on the Users page).")
    return {"ok": True, "message": msg, "queued": queued, "skipped": skipped, "mail_configured": mail["configured"],
            "run": run_out(r)}


@api.post("/runs/{run_id}/unpublish", dependencies=[Depends(admin_only)])
def unpublish(run_id: int, db: Session = Depends(get_db)):
    r = get_run(db, run_id)
    r.published_at, r.published_by = None, None
    db.commit()
    return {"ok": True}


@api.get("/mail", dependencies=[Depends(admin_only)])
def get_mail(db: Session = Depends(get_db)):
    return {**notify.mail_settings(db), "public_url": config.cfg.public_url}


@api.put("/mail", dependencies=[Depends(admin_only)])
def put_mail(patch: dict, db: Session = Depends(get_db)):
    try:
        return notify.put_mail_settings(db, patch)
    except ValueError as e:
        bad(e)


class TestMailIn(BaseModel):
    to: str


@api.post("/mail/test", dependencies=[Depends(admin_only)])
def test_mail(body: TestMailIn, db: Session = Depends(get_db)):
    _check_email(body.to)
    try:
        notify.send_test(db, body.to)
    except ValueError as e:
        bad(e)
    return {"ok": True, "message": f"Test email sent to {body.to}."}


@api.get("/notifications", dependencies=[Depends(admin_only)])
def notifications(limit: int = 100, db: Session = Depends(get_db)):
    return notify.outbox(db, limit)


# ======================================================================== backups
@api.get("/backups", dependencies=[Depends(admin_only)])
def backups():
    return {"backups": BK.listing(), "every_hours": config.cfg.backup_hours, "keep": config.cfg.backup_keep,
            "folder": str(BK.folder()) if not config.cfg.auth else None}


class BackupIn(BaseModel):
    reason: str = "manual"


@api.post("/backups", dependencies=[Depends(admin_only)])
def make_backup(body: BackupIn = BackupIn()):
    name = BK.make(body.reason)
    return next(b for b in BK.listing() if b["name"] == name)


@api.get("/backups/{name}/download", dependencies=[Depends(admin_only)])
def download_backup(name: str):
    try:
        return FileResponse(BK.path_of(name), filename=name, media_type="application/zip")
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "no such backup")


@api.post("/backups/{name}/restore", dependencies=[Depends(admin_only)])
def restore_backup(name: str):
    try:
        return BK.restore(name)
    except FileNotFoundError:
        raise HTTPException(404, "no such backup")
    except ValueError as e:
        bad(e)


@api.post("/backups/restore-upload", dependencies=[Depends(admin_only)])
async def restore_upload(file: UploadFile = File(...)):
    """restore from a backup zip downloaded earlier (e.g. moving to another computer)"""
    try:
        return BK.restore_bytes(await file.read())
    except (ValueError, __import__("zipfile").BadZipFile) as e:
        bad(e)


@api.delete("/backups/{name}", dependencies=[Depends(admin_only)])
def delete_backup(name: str):
    try:
        BK.delete_backup(name)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "no such backup")
    return {"ok": True}


@api.get("/runs/{run_id}/entities")
def entities(run_id: int, db: Session = Depends(get_db), p=Depends(any_user)):
    tt = _tt(db, run_id, p)
    return {"class": tt.divisions(), "lab": tt.rooms(labs=True), "room": tt.rooms(), "faculty": tt.faculty()}


def _tt(db, run_id, p=None):
    try:
        return runs.timetable_for(db, get_run(db, run_id, p))
    except ValueError as e:
        bad(e)


@api.get("/timetable/{kind}")
def timetable(kind: str, key: str = Query(..., description="division id 'CSBS S5|0', lab/room code or faculty name"),
              run_id: Optional[int] = None, db: Session = Depends(get_db), p=Depends(any_user)):
    if kind not in ("class", "lab", "room", "faculty"):
        bad("kind must be class, lab, room or faculty")
    tt = _tt(db, run_id, p)
    try:
        return tt.view(kind, key)
    except (StopIteration, KeyError, ValueError):
        raise HTTPException(404, f"no {kind} '{key}'")


@api.get("/faculty-status")
def faculty_status(run_id: Optional[int] = None, day: Optional[str] = None, hour: Optional[int] = None,
                   db: Session = Depends(get_db), p=Depends(dean_or_admin)):
    """every teacher's status at one day and hour (busy / free / unavailable), plus each one's week grid.
    The dean sees the published timetable only; the admin can pick any run."""
    tt = _tt(db, run_id, p)
    cfg, b = tt.cfg, tt.b
    days, nh = list(cfg.days), cfg.end_hour - cfg.start_hour
    if day is not None and day not in days:
        bad(f"day must be one of {days}")
    if hour is not None and not (cfg.start_hour <= hour < cfg.end_hour):
        bad(f"hour must be between {cfg.start_hour} and {cfg.end_hour - 1}")
    d = days.index(day) if day else 0
    h = (hour - cfg.start_hour) if hour is not None else 0
    unav = b.faculty_unavailable()
    names = sorted({s.faculty for s in b.sessions if not s.tba} | set(b.maxload))
    grid = {f: [["free"] * nh for _ in days] for f in names}
    at = {f: {} for f in names}
    for f, cells in unav.items():
        for dd, hh in cells:
            if f in grid and dd < len(days) and hh < nh:
                grid[f][dd][hh] = "unavailable"
    for s in b.sessions:
        if s.tba or s.sid not in tt.place or s.faculty not in grid:
            continue
        dd, hh = tt.place[s.sid]
        for k in range(hh, min(hh + s.dur, nh)):
            grid[s.faculty][dd][k] = "busy"
            at[s.faculty][(dd, k)] = {"course": s.course, "kind": s.kind, "group": f"{s.prog} S{s.sem} {s.group_label}".strip(),
                                      "room": tt.room_of.get(s.sid), "from": cfg.start_hour + hh,
                                      "until": cfg.start_hour + hh + s.dur}
    hods = store.hod_flags(db)
    out = []
    for f in names:
        row = grid[f]
        nxt = next(((cfg.start_hour + k, at[f][(d, k)]) for k in range(h + 1, nh) if (d, k) in at[f]), None)
        out.append({"name": f, "designation": b.desig.get(f, ""), "hod": store.is_hod(hods, f, b.desig.get(f, "")),
                    "status": row[d][h], "now": at[f].get((d, h)),
                    "next": {"hour": nxt[0], **nxt[1]} if nxt else None,
                    "free_today": row[d].count("free"), "busy_today": row[d].count("busy"),
                    "week_hours": sum(r.count("busy") for r in row), "grid": row})
    counts = {k: sum(1 for x in out if x["status"] == k) for k in ("free", "busy", "unavailable")}
    r = get_run(db, run_id, p)
    return {"run_id": r.id, "published": r.published_at is not None, "days": days, "start_hour": cfg.start_hour,
            "end_hour": cfg.end_hour, "day": days[d], "hour": cfg.start_hour + h, "counts": counts, "faculty": out}


@api.get("/sessions")
def sessions_list(run_id: Optional[int] = None, db: Session = Depends(get_db), p=Depends(any_user)):
    tt = _tt(db, run_id, p)
    out = []
    for s in tt.b.sessions:
        d = s.to_dict()
        if s.sid in tt.place:
            day, h = tt.place[s.sid]
            d.update(day=tt.cfg.days[day], hour=tt.cfg.start_hour + h, room=tt.room_of.get(s.sid),
                     locked=s.sid in tt.locked)
        out.append(d)
    return out


class MoveIn(BaseModel):
    day: Optional[str] = Field(None, description="Mon..Sat")
    hour: Optional[int] = Field(None, description="clock hour to start, e.g. 14")
    room: Optional[str] = None
    locked: Optional[bool] = None


@api.patch("/placement/{run_id}/{sid}", dependencies=[Depends(admin_only)])
def patch_placement(run_id: int, sid: int, body: MoveIn, db: Session = Depends(get_db), p=Depends(admin_only)):
    """move and/or lock a session; impossible moves are refused, clashes are saved but reported"""
    r = get_run(db, run_id)
    try:
        conflicts, stats = runs.move(db, r, sid, body.day, body.hour, body.room, body.locked, user=p.username)
    except (ValueError, KeyError) as e:
        bad(e)
    return {"ok": not conflicts, "conflicts": conflicts, "rules": rule_table(r.errors or {}), "stats": stats}


class LockIn(BaseModel):
    sids: list[int]
    locked: bool = True


@api.post("/runs/{run_id}/lock", dependencies=[Depends(admin_only)])
def lock_sessions(run_id: int, body: LockIn, db: Session = Depends(get_db), p=Depends(admin_only)):
    """lock or unlock many sessions at once, e.g. a whole class before re-solving the others"""
    return {"changed": runs.lock_many(db, get_run(db, run_id), body.sids, body.locked, user=p.username)}


@api.get("/runs/{run_id}/free-slots/{sid}", dependencies=[Depends(admin_only)])
def free_slots(run_id: int, sid: int, db: Session = Depends(get_db)):
    """where this session could move without any clash (for highlighting while dragging)"""
    try:
        return {"sid": sid, "slots": runs.free_slots(db, get_run(db, run_id), sid)}
    except ValueError as e:
        bad(e)


@api.get("/conflicts")
def conflicts(run_id: Optional[int] = None, db: Session = Depends(get_db), p=Depends(any_user)):
    r = get_run(db, run_id, p)
    return {"run_id": r.id, "rules": rule_table(r.errors or {}),
            "violations": [{"rule": k, **e} for k, v in (r.errors or {}).items() for e in v]}


@api.get("/export")
def export_file(kind: str = "all", run_id: Optional[int] = None, db: Session = Depends(get_db), p=Depends(any_user)):
    r = get_run(db, run_id, p)
    if r.status != "done":
        bad(f"run {r.id} is {r.status}")
    if kind not in list(X.FILES) + ["all"]:
        bad(f"kind must be one of {list(X.FILES) + ['all']}")
    out = runs.ensure_exports(db, r)
    name = "timetables.zip" if kind == "all" else X.FILES[kind]
    path = Path(out) / name
    dl = f"run{r.id}_{name}"
    return FileResponse(path, filename=dl, media_type="application/zip" if kind == "all" else
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@api.get("/ical")
def ical_feed(kind: str, key: str, run_id: Optional[int] = None, db: Session = Depends(get_db), p=Depends(any_user)):
    """weekly-repeating calendar (.ics) for a class, faculty member, lab or room"""
    tt = _tt(db, run_id, p)
    try:
        v = tt.view(kind, key)
    except (StopIteration, KeyError, ValueError):
        raise HTTPException(404, f"no {kind} '{key}'")
    import copy
    cfg = copy.copy(tt.cfg)                 # calendar dates come from the current settings
    now_cfg = store.get_settings(db)
    cfg.term_start = now_cfg.term_start or cfg.term_start
    cfg.term_weeks = now_cfg.term_weeks
    try:
        body = ical.build(v, cfg, v["title"])
    except ValueError as e:
        bad(e)
    fn = "".join(c if c.isalnum() else "_" for c in v["title"].split("—")[-1].strip()) + ".ics"
    return Response(body, media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{fn}"'})
