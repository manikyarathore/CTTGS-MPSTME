"""RAIDEN app API (/api/m/...): a student's or teacher's own day, one-day class changes, free rooms,
change requests and announcements. Everyone sees the published timetable; the admin makes changes."""
import csv
import io
import re
from collections import defaultdict
from datetime import date as Date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Announcement, ChangeRequest, ClassChange, User
from ..db.session import get_db
from ..services import runs, store
from ..services.auth import ROLES, admin_only, any_user, dean_or_admin, hash_password
from .routes import get_run

m = APIRouter(prefix="/api/m", tags=["RAIDEN app"])
KIND_WORD = {"TH": "Lecture", "LAB": "Lab", "TUT": "Tutorial"}


def bad(msg, code=400):
    raise HTTPException(code, msg)


def iso(t):
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).isoformat() if t else None


def _date(s):
    try:
        return Date.fromisoformat(s)
    except (TypeError, ValueError):
        bad(f"'{s}' is not a date (YYYY-MM-DD)")


def _tt(db, p):
    try:
        return runs.timetable_for(db, get_run(db, None, p))
    except ValueError as e:
        bad(str(e))


def _me(db, p) -> User:
    u = db.scalar(select(User).where(User.username == p.username))
    if not u:
        bad("user no longer exists", 401)
    return u


def _day_index(tt, d: Date):
    name = d.strftime("%a")[:3]
    return tt.cfg.days.index(name) if name in tt.cfg.days else None


def _floors(tt):
    return {r.code: r.floor for r in tt.b.rooms + tt.b.labs}


def _division_id(tt, div):
    """accept 'CSBS S6|0' or the name 'CSBS S6 Div A'"""
    if not div:
        return None
    ids = {d["id"]: d for d in tt.divisions()}
    if div in ids:
        return div
    for d in ids.values():
        if d["name"].lower() == div.lower():
            return d["id"]
    return None


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _elective_match(s, electives):
    if not electives:
        return True
    hay = _norm(s.course) + " " + _norm(s.group_label)
    return any(_norm(e) and _norm(e) in hay for e in electives)


# ------------------------------------------------------------------ whose classes
def _session_units(tt, s):
    """(cid, div, batch) units a session occupies; an elective lecture occupies every division of its semester"""
    if s.units:
        return s.units
    out = []
    for co in tt.b.cohorts.values():
        if any(k[:2] == (co.prog, co.sem) for k in s.keys):
            out += [(co.cid, d, b) for d in range(co.n_div) for b in range(co.nb)]
    return out


def _base_sessions(tt, who):
    """sessions (with their weekly day and start slot) that belong to `who`:
    {"division": id, "batch": n, "electives": [...]} | {"faculty": name} | {"room": code}"""
    b = tt.b
    out = []
    if who.get("division"):
        cid, dv = who["division"].rsplit("|", 1)
        dv = int(dv)
        co = next(c for c in b.cohorts.values() if c.cid == cid)
        batch = who.get("batch")
        for s in b.sessions:
            if s.sid not in tt.place:
                continue
            mine = [u for u in s.units if u[0] == cid and u[1] == dv]
            if s.elective:
                if any(k[:2] == (co.prog, co.sem) for k in s.keys) or mine:
                    if _elective_match(s, who.get("electives")) and \
                            (s.kind == "TH" or not batch or not mine or any(u[2] == batch - 1 for u in mine)):
                        out.append(s)
                continue
            if not mine:
                continue
            if s.kind != "TH" and batch and not any(u[2] == batch - 1 for u in mine):
                continue
            out.append(s)
    elif who.get("faculty"):
        out = [s for s in b.sessions if s.sid in tt.place and s.faculty == who["faculty"]]
    elif who.get("room"):
        out = [s for s in b.sessions if s.sid in tt.place and tt.room_of.get(s.sid) == who["room"]]
    return out


def _who(db, tt, p, division=None, batch=None, faculty=None, room=None):
    if p.role in ("admin", "dean", "faculty") and (division or faculty or room):
        if division:
            d = _division_id(tt, division)
            if not d:
                bad(f"no class '{division}'", 404)
            return {"division": d, "batch": batch}
        return {"faculty": faculty} if faculty else {"room": room}
    u = _me(db, p)
    if u.role == "faculty" or (u.faculty_name and u.role != "student"):
        if not u.faculty_name:
            bad("your account has no faculty name — ask the admin to set it", 409)
        return {"faculty": u.faculty_name}
    if u.role == "student":
        d = _division_id(tt, u.division)
        if not d:
            bad("your account has no class — ask the admin to set it", 409)
        return {"division": d, "batch": u.batch, "electives": u.electives or []}
    bad("pick a class, teacher or room", 400)


def _changes(db, d0: Date, d1: Date):
    return list(db.scalars(select(ClassChange).where(ClassChange.date >= d0.isoformat(), ClassChange.date <= d1.isoformat())
                           .order_by(ClassChange.date, ClassChange.hour)))


def _extra_for(c, who):
    if who.get("division"):
        return c.division == who["division"] and (not c.batch or not who.get("batch") or c.batch == who["batch"])
    if who.get("faculty"):
        return c.faculty == who["faculty"]
    if who.get("room"):
        return c.room == who["room"]
    return False


def _item(tt, s, d, floors, status="normal", room=None, change=None):
    _, h = tt.place[s.sid]
    room = room or tt.room_of.get(s.sid)
    start = tt.cfg.start_hour + h
    return {"key": s.skey, "date": d.isoformat(), "course": s.course, "type": s.kind, "kind": "EL" if s.elective else s.kind,
            "kind_word": KIND_WORD.get(s.kind, s.kind), "faculty": "TBA" if s.tba else s.faculty, "room": room,
            "floor": floors.get(room), "start": start, "end": start + s.dur, "group": s.group_label, "size": s.size,
            "class": f"{s.prog} Sem {s.sem}", "elective": s.elective, "status": status,
            "note": change.note if change else "", "change_id": change.id if change else None}


def schedule(db, tt, who, d0: Date, days: int):
    floors = _floors(tt)
    base = _base_sessions(tt, who)
    ch = _changes(db, d0, d0 + timedelta(days=days - 1))
    out = []
    for i in range(days):
        d = d0 + timedelta(days=i)
        di = _day_index(tt, d)
        todays = [c for c in ch if c.date == d.isoformat()]
        by_key = {(c.skey, c.kind): c for c in todays if c.skey}
        items = []
        if di is not None:
            for s in base:
                if tt.place[s.sid][0] != di:
                    continue
                cancel, mv = by_key.get((s.skey, "cancel")), by_key.get((s.skey, "room"))
                if cancel:
                    items.append(_item(tt, s, d, floors, "cancelled", change=cancel))
                elif mv:
                    items.append(_item(tt, s, d, floors, "room", room=mv.room, change=mv))
                else:
                    items.append(_item(tt, s, d, floors))
        for c in todays:
            if c.kind == "extra" and _extra_for(c, who):
                cname = next((x["name"] for x in tt.divisions() if x["id"] == c.division), c.division)
                items.append({"key": f"extra:{c.id}", "date": d.isoformat(), "course": c.course, "type": c.kind_of_class,
                              "kind": c.kind_of_class, "kind_word": KIND_WORD.get(c.kind_of_class, "Lecture"),
                              "faculty": c.faculty or "TBA", "room": c.room, "floor": floors.get(c.room),
                              "start": c.hour, "end": c.hour + c.dur, "group": f"Batch {c.batch}" if c.batch else "",
                              "class": cname, "elective": "", "status": "extra", "note": c.note, "change_id": c.id, "size": 0})
        items.sort(key=lambda x: (x["start"], x["course"]))
        out.append({"date": d.isoformat(), "day": d.strftime("%a"), "college_day": di is not None, "items": items})
    return out


# ------------------------------------------------------------------ occupancy on one date (clash checks)
def occupancy(db, tt, d: Date):
    """who / what is busy at each clock hour on date d, after that day's changes"""
    di = _day_index(tt, d)
    div, fac, room = defaultdict(set), defaultdict(set), defaultdict(set)
    todays = [c for c in _changes(db, d, d)]
    cancelled = {c.skey for c in todays if c.kind == "cancel"}
    moved = {c.skey: c.room for c in todays if c.kind == "room"}
    if di is not None:
        for s in tt.b.sessions:
            if s.sid not in tt.place or s.skey in cancelled:
                continue
            dd, h = tt.place[s.sid]
            if dd != di:
                continue
            hrs = range(tt.cfg.start_hour + h, tt.cfg.start_hour + h + s.dur)
            for u in _session_units(tt, s):
                for x in hrs:
                    div[f"{u[0]}|{u[1]}"].add((x, u[2]))
            if not s.tba:
                fac[s.faculty].update(hrs)
            r = moved.get(s.skey) or tt.room_of.get(s.sid)
            if r:
                room[r].update(hrs)
    for c in todays:
        if c.kind != "extra":
            continue
        hrs = range(c.hour, c.hour + c.dur)
        co = next((x for x in tt.divisions() if x["id"] == c.division), None)
        for x in hrs:
            for bt in ([c.batch - 1] if c.batch else range(co["batches"] if co else 1)):
                div[c.division].add((x, bt))
        if c.faculty:
            fac[c.faculty].update(hrs)
        if c.room:
            room[c.room].update(hrs)
    return div, fac, room


def _div_busy(div, d, hours, batch=None):
    return any(h == x and (batch is None or b == batch - 1) for (x, b) in div.get(d, ()) for h in hours)


# ================================================================== endpoints
@m.get("/me")
def me(db: Session = Depends(get_db), p=Depends(any_user)):
    u = _me(db, p)
    out = {"username": u.username, "role": u.role, "name": u.display_name or u.faculty_name or u.username,
           "faculty_name": u.faculty_name, "division": u.division, "batch": u.batch, "electives": u.electives or [],
           "must_change_password": bool(u.must_change_password), "published": False}
    try:
        tt = _tt(db, p)
        r = get_run(db, None, p)
        did = _division_id(tt, u.division)
        out.update(published=r.published_at is not None, run_id=r.id, start_hour=tt.cfg.start_hour,
                   end_hour=tt.cfg.end_hour, days=list(tt.cfg.days), published_at=iso(r.published_at),
                   division_id=did, division_name=next((x["name"] for x in tt.divisions() if x["id"] == did), None))
    except HTTPException:
        pass
    return out


@m.get("/schedule")
def get_schedule(start: Optional[str] = None, days: int = Query(7, ge=1, le=31),
                 division: Optional[str] = None, batch: Optional[int] = None, faculty: Optional[str] = None,
                 room: Optional[str] = None, db: Session = Depends(get_db), p=Depends(any_user)):
    """dated classes for you (or, for teachers, the dean and the admin: any class, teacher or room),
    with that day's cancellations, room changes and extra classes applied"""
    tt = _tt(db, p)
    who = _who(db, tt, p, division, batch, faculty, room)
    return {"who": who, "start_hour": tt.cfg.start_hour, "end_hour": tt.cfg.end_hour,
            "days": schedule(db, tt, who, _date(start) if start else Date.today(), days)}


@m.get("/options")
def options(db: Session = Depends(get_db), p=Depends(any_user)):
    """lists for the pickers: classes, teachers, rooms, courses per class"""
    tt = _tt(db, p)
    courses = defaultdict(set)
    electives = defaultdict(set)
    for s in tt.b.sessions:
        for u in _session_units(tt, s):
            courses[f"{u[0]}|{u[1]}"].add(s.course)
            if s.elective:
                electives[f"{u[0]}|{u[1]}"].add(s.course)
    rooms = [{"code": r.code, "capacity": r.cap, "floor": r.floor, "lab": r in tt.b.labs} for r in tt.b.rooms + tt.b.labs]
    return {"divisions": tt.divisions(), "faculty": sorted({s.faculty for s in tt.b.sessions if not s.tba}),
            "rooms": sorted(rooms, key=lambda r: r["code"]),
            "courses": {k: sorted(v) for k, v in courses.items()}, "electives": {k: sorted(v) for k, v in electives.items()},
            "start_hour": tt.cfg.start_hour, "end_hour": tt.cfg.end_hour, "days": list(tt.cfg.days)}


@m.get("/free-rooms")
def free_rooms(date: str, hour: int, dur: int = Query(1, ge=1, le=4), min_seats: int = 0,
               db: Session = Depends(get_db), p=Depends(any_user)):
    if p.role == "student":
        bad("teachers, the dean and the admin only", 403)
    tt = _tt(db, p)
    _, _, room = occupancy(db, tt, _date(date))
    hrs = set(range(hour, hour + dur))
    return [{"code": r.code, "capacity": r.cap, "floor": r.floor, "lab": r in tt.b.labs}
            for r in sorted(tt.b.rooms + tt.b.labs, key=lambda r: (r in tt.b.labs, r.code))
            if not (room.get(r.code, set()) & hrs) and r.cap >= min_seats]


@m.get("/free-hours")
def free_hours(date: str, division: Optional[str] = None, faculty: Optional[str] = None, batch: Optional[int] = None,
               db: Session = Depends(get_db), p=Depends(any_user)):
    """hours on that date when a class (and/or a teacher) has nothing"""
    if p.role == "student":
        bad("teachers, the dean and the admin only", 403)
    tt = _tt(db, p)
    d = _date(date)
    if _day_index(tt, d) is None:
        return {"date": date, "hours": []}
    div, fac, _ = occupancy(db, tt, d)
    did = _division_id(tt, division) if division else None
    if division and not did:
        bad(f"no class '{division}'", 404)
    out = []
    for h in range(tt.cfg.start_hour, tt.cfg.end_hour):
        if did and _div_busy(div, did, [h], batch):
            continue
        if faculty and h in fac.get(faculty, set()):
            continue
        out.append(h)
    return {"date": date, "hours": out}


# ------------------------------------------------------------------ admin: one-day changes
class ChangeIn(BaseModel):
    date: str
    kind: str = Field(description="extra | cancel | room")
    key: Optional[str] = Field(None, description="cancel / room: the class (its key from /schedule)")
    division: Optional[str] = None
    batch: Optional[int] = None
    course: Optional[str] = None
    kind_of_class: str = "TH"
    faculty: Optional[str] = None
    hour: Optional[int] = None
    dur: int = Field(1, ge=1, le=4)
    room: Optional[str] = None
    note: str = ""


def _change_out(tt, c):
    s = next((x for x in tt.b.sessions if x.skey == c.skey), None) if c.skey else None
    return {"id": c.id, "date": c.date, "kind": c.kind, "key": c.skey, "course": c.course or (s.course if s else None),
            "division": c.division, "batch": c.batch, "faculty": c.faculty or (s.faculty if s else None),
            "hour": c.hour if c.hour is not None else (tt.cfg.start_hour + tt.place[s.sid][1] if s and s.sid in tt.place else None),
            "dur": c.dur if c.kind == "extra" else (s.dur if s else 1), "room": c.room or (tt.room_of.get(s.sid) if s else None),
            "group": f"{s.prog} Sem {s.sem} {s.group_label}" if s else
            next((x["name"] for x in tt.divisions() if x["id"] == c.division), c.division or ""),
            "note": c.note, "by": c.created_by, "at": iso(c.created_at)}


@m.get("/changes")
def list_changes(start: Optional[str] = None, days: int = Query(30, ge=1, le=120),
                 db: Session = Depends(get_db), p=Depends(any_user)):
    tt = _tt(db, p)
    d0 = _date(start) if start else Date.today()
    return [_change_out(tt, c) for c in _changes(db, d0, d0 + timedelta(days=days))]


@m.post("/changes")
def add_change(body: ChangeIn, db: Session = Depends(get_db), p=Depends(admin_only)):
    tt = _tt(db, p)
    d = _date(body.date)
    if _day_index(tt, d) is None:
        bad(f"{d.strftime('%A')} is not a college day")
    if body.kind in ("cancel", "room"):
        s = next((x for x in tt.b.sessions if x.skey == body.key), None)
        if not s or s.sid not in tt.place:
            bad("pick a class from that day's timetable")
        if tt.place[s.sid][0] != _day_index(tt, d):
            bad(f"{s.course} is not on {d.strftime('%A')}")
        if db.scalar(select(ClassChange).where(ClassChange.date == body.date, ClassChange.skey == s.skey,
                                               ClassChange.kind.in_(("cancel", "room")))):
            bad("this class already has a change that day — remove it first")
        if body.kind == "room":
            if not body.room:
                bad("pick the new room")
            h = tt.cfg.start_hour + tt.place[s.sid][1]
            _, _, room = occupancy(db, tt, d)
            if room.get(body.room, set()) & set(range(h, h + s.dur)):
                bad(f"{body.room} is not free then")
            r = next((x for x in tt.b.rooms + tt.b.labs if x.code == body.room), None)
            if not r:
                bad(f"no room '{body.room}'")
            if r.cap < s.size:
                bad(f"{body.room} has {r.cap} seats — {s.size} students need a bigger room")
        c = ClassChange(date=body.date, kind=body.kind, skey=s.skey, room=body.room if body.kind == "room" else None,
                        note=body.note, created_by=p.username)
    elif body.kind == "extra":
        did = _division_id(tt, body.division)
        if not did:
            bad("pick the class")
        if not body.course or body.hour is None:
            bad("course and start time are needed")
        if not (tt.cfg.start_hour <= body.hour and body.hour + body.dur <= tt.cfg.end_hour):
            bad(f"classes run {tt.cfg.start_hour}:00 to {tt.cfg.end_hour}:00")
        hrs = list(range(body.hour, body.hour + body.dur))
        div, fac, room = occupancy(db, tt, d)
        if _div_busy(div, did, hrs, body.batch):
            bad("the class already has something then")
        if body.faculty and set(hrs) & fac.get(body.faculty, set()):
            bad(f"{body.faculty} is teaching then")
        if body.room and set(hrs) & room.get(body.room, set()):
            bad(f"{body.room} is not free then")
        c = ClassChange(date=body.date, kind="extra", division=did, batch=body.batch, course=body.course,
                        kind_of_class=body.kind_of_class if body.kind_of_class in KIND_WORD else "TH",
                        faculty=body.faculty, hour=body.hour, dur=body.dur, room=body.room, note=body.note,
                        created_by=p.username)
    else:
        bad("kind must be extra, cancel or room")
    db.add(c)
    db.commit()
    return _change_out(tt, c)


@m.delete("/changes/{cid}")
def del_change(cid: int, db: Session = Depends(get_db), p=Depends(admin_only)):
    c = db.get(ClassChange, cid)
    if not c:
        bad("no such change", 404)
    db.delete(c)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ requests (teacher -> admin)
class RequestIn(BaseModel):
    kind: str = "other"
    date: Optional[str] = None
    key: Optional[str] = None
    text: str = Field(min_length=3, max_length=2000)


class DecideIn(BaseModel):
    status: str
    response: str = ""


def _req_out(r):
    return {"id": r.id, "username": r.username, "faculty": r.faculty, "kind": r.kind, "date": r.date, "key": r.skey,
            "text": r.text, "status": r.status, "response": r.response, "decided_by": r.decided_by,
            "at": iso(r.created_at), "decided_at": iso(r.decided_at)}


@m.get("/requests")
def list_requests(db: Session = Depends(get_db), p=Depends(any_user)):
    q = select(ChangeRequest).order_by(ChangeRequest.id.desc())
    if p.role not in ("admin", "dean"):
        q = q.where(ChangeRequest.username == p.username)
    return [_req_out(r) for r in db.scalars(q.limit(200))]


@m.post("/requests")
def add_request(body: RequestIn, db: Session = Depends(get_db), p=Depends(any_user)):
    if p.role == "student":
        bad("only teachers send change requests", 403)
    if body.date:
        _date(body.date)
    u = _me(db, p)
    r = ChangeRequest(username=p.username, faculty=u.faculty_name or u.display_name or p.username,
                      kind=body.kind if body.kind in ("leave", "move", "swap", "extra", "room", "other") else "other",
                      date=body.date, skey=body.key, text=body.text.strip())
    db.add(r)
    db.commit()
    return _req_out(r)


@m.patch("/requests/{rid}")
def decide(rid: int, body: DecideIn, db: Session = Depends(get_db), p=Depends(dean_or_admin)):
    r = db.get(ChangeRequest, rid)
    if not r:
        bad("no such request", 404)
    if body.status not in ("approved", "rejected", "pending"):
        bad("status must be approved, rejected or pending")
    r.status, r.response, r.decided_by = body.status, body.response.strip(), p.username
    r.decided_at = datetime.now(timezone.utc)
    db.commit()
    return _req_out(r)


# ------------------------------------------------------------------ announcements + feed
class AnnounceIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    body: str = Field("", max_length=4000)
    audience: str = "all"


def _ann_out(a):
    return {"id": a.id, "title": a.title, "body": a.body, "audience": a.audience, "by": a.created_by, "at": iso(a.created_at)}


@m.post("/announcements")
def announce(body: AnnounceIn, db: Session = Depends(get_db), p=Depends(dean_or_admin)):
    a = Announcement(title=body.title.strip(), body=body.body.strip(), audience=body.audience or "all", created_by=p.username)
    db.add(a)
    db.commit()
    return _ann_out(a)


@m.delete("/announcements/{aid}")
def del_announcement(aid: int, db: Session = Depends(get_db), p=Depends(dean_or_admin)):
    a = db.get(Announcement, aid)
    if not a:
        bad("no such announcement", 404)
    db.delete(a)
    db.commit()
    return {"ok": True}


@m.get("/feed")
def feed(db: Session = Depends(get_db), p=Depends(any_user)):
    """newest first: announcements for you, changes to your classes (this week and next), answers to your requests"""
    u = _me(db, p)
    since = datetime.now(timezone.utc) - timedelta(days=30)
    out = []
    try:
        tt = _tt(db, p)
        did = _division_id(tt, u.division)
    except HTTPException:
        tt, did = None, None
    aud = {"all", "students" if u.role == "student" else "faculty"} | ({did} if did else set())
    if u.role in ("admin", "dean"):
        aud |= {"students", "faculty"}
    for a in db.scalars(select(Announcement).where(Announcement.created_at >= since).order_by(Announcement.id.desc())):
        if a.audience in aud or u.role in ("admin", "dean"):
            out.append({"id": f"a{a.id}", "type": "announcement", "title": a.title, "body": a.body, "at": iso(a.created_at),
                        "by": a.created_by, "audience": a.audience, "ann_id": a.id})
    if tt:
        today = Date.today()
        try:
            who = _who(db, tt, p) if u.role in ("student", "faculty") else None
        except HTTPException:
            who = None
        if who:
            for day in schedule(db, tt, who, today - timedelta(days=1), 15):
                for it in day["items"]:
                    if it["status"] == "normal":
                        continue
                    word = {"cancelled": "Cancelled", "room": f"Room changed to {it['room']}", "extra": "Extra class"}[it["status"]]
                    c = db.get(ClassChange, it["change_id"])
                    out.append({"id": f"c{it['change_id']}", "type": "change", "status": it["status"],
                                "title": f"{word}: {it['course']}",
                                "body": f"{datetime.fromisoformat(day['date']).strftime('%a %d %b')} · {it['start']}:00–{it['end']}:00"
                                        + (f" · {it['room']}" if it["room"] else "") + (f" — {it['note']}" if it["note"] else ""),
                                "at": iso(c.created_at) if c else None, "date": day["date"]})
    if u.role in ("faculty", "dean", "admin"):
        q = select(ChangeRequest).where(ChangeRequest.decided_at.is_not(None), ChangeRequest.decided_at >= since)
        if u.role == "faculty":
            q = q.where(ChangeRequest.username == u.username)
        for r in db.scalars(q):
            if u.role == "faculty":
                out.append({"id": f"r{r.id}-{r.status}", "type": "request", "title": f"Request {r.status}: {r.kind}",
                            "body": r.response or r.text, "at": iso(r.decided_at)})
    if u.role in ("admin", "dean"):
        n = len(list(db.scalars(select(ChangeRequest).where(ChangeRequest.status == "pending"))))
        if n:
            out.append({"id": f"pending-{n}", "type": "pending", "title": f"{n} change request{'s' if n > 1 else ''} waiting",
                        "body": "Open Requests to approve or reject.", "at": datetime.now(timezone.utc).isoformat()})
    out.sort(key=lambda x: x.get("at") or "", reverse=True)
    return out


# ------------------------------------------------------------------ profile + accounts
class ProfileIn(BaseModel):
    display_name: Optional[str] = None
    batch: Optional[int] = None
    electives: Optional[list[str]] = None


@m.put("/profile")
def profile(body: ProfileIn, db: Session = Depends(get_db), p=Depends(any_user)):
    u = _me(db, p)
    d = body.model_dump(exclude_unset=True)
    for k, v in d.items():
        setattr(u, k, v)
    db.commit()
    return me(db, p)


ACCOUNT_COLUMNS = ["role", "login", "password", "name", "class", "batch", "electives", "faculty_name"]


def _rows_from_upload(data: bytes, filename: str):
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        rows = [[("" if v is None else str(v).strip()) for v in r] for r in ws.iter_rows(values_only=True)]
    else:
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(data.decode("utf-8-sig")))]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    head = [h.lower().replace(" ", "_") for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:]]


@m.post("/accounts/import")
async def import_accounts(file: UploadFile = File(...), db: Session = Depends(get_db), p=Depends(admin_only)):
    """add or update students / teachers / deans from an Excel or CSV sheet with the columns
    role, login (SAP ID or email), password, name, class, batch, electives (separated by ;), faculty_name"""
    rows = _rows_from_upload(await file.read(), file.filename or "")
    added, updated, errors = 0, 0, []
    for i, r in enumerate(rows, start=2):
        role, login = (r.get("role") or "student").lower(), (r.get("login") or "").strip()
        role = {"teacher": "faculty"}.get(role, role)
        if role not in ROLES or not login:
            errors.append(f"row {i}: needs a role ({', '.join(ROLES)}) and a login")
            continue
        u = db.scalar(select(User).where(User.username == login))
        if not u:
            if len(r.get("password") or "") < 6:
                errors.append(f"row {i}: {login} needs a password of 6+ characters")
                continue
            u = User(username=login, role=role, password_hash="")
            db.add(u)
            added += 1
        else:
            updated += 1
        if r.get("password"):
            u.password_hash = hash_password(r["password"])
        u.role = role
        u.display_name = r.get("name") or u.display_name
        u.division = r.get("class") or u.division
        u.faculty_name = r.get("faculty_name") or u.faculty_name
        if "@" in login and not u.email:
            u.email = login
        if (r.get("batch") or "").strip():
            try:
                u.batch = int(float(r["batch"]))
            except ValueError:
                errors.append(f"row {i}: batch '{r['batch']}' is not a number")
        if r.get("electives"):
            u.electives = [e.strip() for e in re.split(r"[;\n]", r["electives"]) if e.strip()]
    db.commit()
    return {"added": added, "updated": updated, "errors": errors}


@m.get("/accounts")
def list_accounts(db: Session = Depends(get_db), p=Depends(admin_only)):
    return [{"login": u.username, "role": u.role, "name": u.display_name, "class": u.division, "batch": u.batch,
             "electives": u.electives or [], "faculty_name": u.faculty_name} for u in db.scalars(select(User))]


# ------------------------------------------------------------------ RAIDEN without a server (GitHub Pages)
def static_bundle(db, tt, run):
    """everything the app needs to work from one JSON file: the published week, rooms, teachers' availability,
    one-day changes from yesterday on, and recent announcements. Holds no passwords or accounts."""
    b, cfg = tt.b, tt.cfg
    floors = _floors(tt)
    cohort_divs = {}
    for co in b.cohorts.values():
        cohort_divs[(co.prog, co.sem)] = [f"{co.cid}|{d}" for d in range(co.n_div)]
    sessions = []
    for s in b.sessions:
        if s.sid not in tt.place:
            continue
        d, h = tt.place[s.sid]
        divs = defaultdict(set)
        for u in s.units:
            divs[f"{u[0]}|{u[1]}"].add(u[2] + 1)
        el_divs = sorted({x for k in s.keys for x in cohort_divs.get(tuple(k[:2]), [])}) if s.elective else []
        busy = defaultdict(set)                              # who the session keeps busy (for free-hour checks)
        for u in _session_units(tt, s):
            busy[f"{u[0]}|{u[1]}"].add(u[2] + 1)
        sessions.append({"key": s.skey, "course": s.course, "type": s.kind, "elective": s.elective,
                         "faculty": "TBA" if s.tba else s.faculty, "tba": s.tba, "room": tt.room_of.get(s.sid),
                         "day": d, "start": cfg.start_hour + h, "dur": s.dur, "group": s.group_label,
                         "class": f"{s.prog} Sem {s.sem}", "size": s.size,
                         "divs": {k: sorted(v) for k, v in divs.items()}, "el_divs": el_divs,
                         "busy": {k: sorted(v) for k, v in busy.items()}})
    unav = b.faculty_unavailable()
    hods = store.hod_flags(db)
    names = sorted({s.faculty for s in b.sessions if not s.tba} | set(b.maxload))
    faculty = [{"name": f, "designation": b.desig.get(f, ""), "hod": store.is_hod(hods, f, b.desig.get(f, "")),
                "unavailable": sorted([dd, cfg.start_hour + hh] for dd, hh in unav.get(f, ()))} for f in names]
    today = Date.today()
    changes = []
    for c in _changes(db, today - timedelta(days=1), today + timedelta(days=120)):
        s = next((x for x in b.sessions if x.skey == c.skey), None) if c.skey else None
        changes.append({"id": c.id, "date": c.date, "kind": c.kind, "key": c.skey, "division": c.division, "batch": c.batch,
                        "course": c.course or (s.course if s else None), "type": c.kind_of_class, "faculty": c.faculty,
                        "hour": c.hour, "dur": c.dur, "room": c.room, "note": c.note, "at": iso(c.created_at)})
    since = datetime.now(timezone.utc) - timedelta(days=30)
    anns = [_ann_out(a) for a in db.scalars(select(Announcement).where(Announcement.created_at >= since)
                                             .order_by(Announcement.id.desc()))]
    return {"format": 1, "generated_at": datetime.now(timezone.utc).isoformat(), "run_id": run.id,
            "published_at": iso(run.published_at), "days": list(cfg.days), "start_hour": cfg.start_hour,
            "end_hour": cfg.end_hour, "divisions": tt.divisions(),
            "rooms": [{"code": r.code, "capacity": r.cap, "floor": r.floor, "lab": r in b.labs} for r in b.rooms + b.labs],
            "faculty": faculty, "sessions": sessions, "changes": changes, "announcements": anns}


def published_bundle(db):
    from ..db.models import Run
    run = db.scalar(select(Run).where(Run.published_at.is_not(None), Run.status == "done").order_by(Run.published_at.desc()))
    if not run:
        bad("publish a timetable first", 404)
    return static_bundle(db, runs.timetable_for(db, run), run)


@m.get("/export")
def export_bundle(db: Session = Depends(get_db), p=Depends(admin_only)):
    """raiden.json for GitHub Pages (the published timetable + changes + announcements)"""
    from fastapi.responses import JSONResponse
    return JSONResponse(published_bundle(db), headers={"Content-Disposition": 'attachment; filename="raiden.json"'})
