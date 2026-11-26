"""Generation jobs, stored timetables, manual moves/locks with history + undo, stop, partial re-solve."""
import logging
import shutil
import threading
import time
import traceback
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import select

from .. import config
from ..db.models import Placement, PlacementEdit, Run, now
from ..db.session import session_scope
from ..engine import export, pipeline, verify
from ..engine.rooms import home_rooms
from ..engine.settings import Overrides, Settings
from ..engine.solver import Control, eligible, lab_starts, rooms_by_pool
from ..engine.views import Timetable
from . import store

log = logging.getLogger("timetable")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="solver")
_cache = OrderedDict()            # run_id -> Builder
_cache_lock = threading.Lock()
_controls = {}                    # run_id -> Control (stop button)


class MoveError(ValueError):
    pass


def run_dir(run_id) -> Path:
    d = config.cfg.home / "runs" / str(run_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def delete_run_files(run_id):
    shutil.rmtree(config.cfg.home / "runs" / str(run_id), ignore_errors=True)
    with _cache_lock:
        _cache.pop(run_id, None)


def recover_stale():
    with session_scope() as db:
        for r in db.scalars(select(Run).where(Run.status.in_(("queued", "running")))):
            r.status, r.stage, r.message = "failed", "interrupted", "the app was stopped while this run was in progress"


# ---------------------------------------------------------------- builder cache
_build_locks = {}


def builder_for(run: Run):
    with _cache_lock:
        if run.id in _cache:
            _cache.move_to_end(run.id)
            return _cache[run.id]
        lock = _build_locks.setdefault(run.id, threading.Lock())
    with lock:                      # one build per run, even when the page asks for five things at once
        with _cache_lock:
            if run.id in _cache:
                return _cache[run.id]
        b = pipeline.build(store.inputs_from(run.files), Settings.from_dict(run.settings),
                           Overrides.from_dict(run.overrides))
        with _cache_lock:
            _cache[run.id] = b
            while len(_cache) > 4:
                _cache.popitem(last=False)
    return b


def timetable_for(db, run: Run) -> Timetable:
    if run.status != "done":
        raise ValueError(f"run {run.id} is {run.status}")
    b = builder_for(run)
    pl = list(db.scalars(select(Placement).where(Placement.run_id == run.id)))
    return Timetable(b, {p.sid: (p.day, p.start) for p in pl}, {p.sid: p.room for p in pl}, home_rooms(b),
                     locked={p.sid for p in pl if p.locked})


# ---------------------------------------------------------------- jobs
def overload_message(over, cap):
    return (f"{len(over)} faculty would be above max load + {cap} extra hours, which is never allowed: "
            + "; ".join(f"{f} {h} hrs (max {mx} + {cap} = {allowed})" for f, mx, h, allowed in over[:8])
            + ("…" if len(over) > 8 else "") + ". Reassign those hours on the Data page or in the load sheet.")


def scope_names(only):
    return sorted({str(x).strip() for x in (only or []) if str(x).strip()})


def in_scope(skey, scope):
    """skey 'CSBS|5|Compiler Design|TH|...' belongs to programme 'CSBS' and class 'CSBS S5'"""
    prog, sem = skey.split("|")[:2]
    return prog in scope or f"{prog} S{sem}" in scope


def create_run(db, time_limit=None, note="", parent: Run = None, only=None):
    """only: programmes ('CSBS') and/or classes ('B Tech S3') to regenerate in a partial re-solve; everything
    else of the parent run stays exactly where it is"""
    if parent is None:
        files = store.active_files(db)
        miss = store.missing_kinds(files)
        if miss:
            raise ValueError(f"upload these first: {', '.join(miss)}")
        cfg, ov = store.get_settings(db), store.get_overrides(db)
        errs = cfg.validate()
        if errs:
            raise ValueError("fix these settings first: " + "; ".join(errs))
        from . import preview
        over = preview.builder(db).overloaded()
        if over:
            raise ValueError(overload_message(over, cfg.max_extra_load))
    scope = scope_names(only)
    if scope:
        if parent is None:
            raise ValueError("a partial re-solve needs a finished run to start from")
        keys = [p.skey for p in db.scalars(select(Placement).where(Placement.run_id == parent.id)) if p.skey]
        known = {k.split("|")[0] for k in keys} | {"{} S{}".format(*k.split("|")[:2]) for k in keys}
        unknown = [x for x in scope if x not in known]
        if unknown:
            import difflib
            hints = [difflib.get_close_matches(x, sorted(known), n=1) for x in unknown]
            raise ValueError("not in this timetable: " + ", ".join(
                x + (f" (did you mean '{h[0]}'?)" if h else "") for x, h in zip(unknown, hints)))
    base = Settings.from_dict(parent.settings) if parent else cfg
    run = Run(status="queued", stage="waiting for the solver", note=note, scope=scope or None,
              time_limit=int(time_limit or base.solver_time_limit), parent_id=parent.id if parent else None)
    db.add(run)
    db.flush()
    if parent is None:
        run.files = store.snapshot_files(files, run_dir(run.id))
        run.settings, run.overrides = cfg.to_dict(), ov.to_dict()
    else:
        run.files, run.settings = parent.files, parent.settings
        run.overrides = store.get_overrides(db).to_dict()    # pick up fixes made since the parent run
    db.commit()
    locked, prev, hints = {}, {}, {}
    if parent is None and base.warm_start:
        last = db.scalar(select(Run).where(Run.status == "done", Run.id != run.id).order_by(Run.id.desc()))
        if last is not None:
            for p in db.scalars(select(Placement).where(Placement.run_id == last.id)):
                if p.skey:
                    hints[p.skey] = (p.day, p.start)
    if parent is not None:
        for p in db.scalars(select(Placement).where(Placement.run_id == parent.id)):
            if p.skey:
                prev[p.skey] = (p.day, p.start, p.room)
                if p.locked or (scope and not in_scope(p.skey, scope)):
                    locked[p.skey] = (p.day, p.start, p.room)
    _controls[run.id] = Control()
    _executor.submit(_job, run.id, locked, prev, hints)
    return run


def cancel(db, run: Run):
    if run.status == "queued":
        c = _controls.get(run.id)
        if c:
            c.cancel()
        run.status, run.stage, run.finished_at = "cancelled", "cancelled before it started", now()
        db.commit()
        return "cancelled"
    if run.status == "running":
        c = _controls.get(run.id)
        if not c:
            raise ValueError("this run cannot be stopped")
        c.cancel()
        return "stopping — the best timetable found so far will be kept"
    raise ValueError(f"run {run.id} is already {run.status}")


def _set(run_id, **kw):
    with session_scope() as db:
        r = db.get(Run, run_id)
        for k, v in kw.items():
            setattr(r, k, v)


def _job(run_id, locked_k, prev_k, hints_k=None):
    t0 = time.time()
    last = [0.0]
    control = _controls.get(run_id) or Control()

    trace = []

    def progress(msg):
        import re
        m = re.search(r"score (\d+) after (\d+)s", msg)
        if m and (not trace or trace[-1][1] != int(m.group(1))):
            trace.append([int(m.group(2)), int(m.group(1))])
        if time.time() - last[0] > 1 or not msg.startswith("solution"):
            last[0] = time.time()
            _set(run_id, stage=msg[:200], trace=list(trace[-400:]))

    try:
        with session_scope() as db:
            run = db.get(Run, run_id)
            if run.status == "cancelled" or control.cancelled:
                return
            run.status = "running"
            files, settings, overrides, limit = run.files, run.settings, run.overrides, run.time_limit
        inp = store.inputs_from(files)
        cfg, ov = Settings.from_dict(settings), Overrides.from_dict(overrides)
        progress("reading files and building sessions")
        b = pipeline.build(inp, cfg, ov)
        # map stable keys from the parent run onto this run's session ids
        locked, fixed, prev, prev_rooms, lost = {}, {}, {}, {}, []
        for k, (d, h, room) in locked_k.items():
            s = b.by_skey.get(k)
            if s is None:
                lost.append(k)
                continue
            locked[s.sid] = (d, h)
            if room:
                fixed[s.sid] = room
        for k, (d, h, room) in prev_k.items():
            s = b.by_skey.get(k)
            if s is not None:
                prev[s.sid] = (d, h)
                prev_rooms[s.sid] = room
        hints = {b.by_skey[k].sid: v for k, v in (hints_k or {}).items() if k in b.by_skey}
        over = b.overloaded()
        if over:
            raise pipeline.PipelineError("faculty above the extra-load limit",
                                         [overload_message(over, cfg.max_extra_load)], b.report)
        if lost:
            b.warn("Re-solve", f"{len(lost)} locked session(s) no longer exist after data changes and were dropped: "
                               + "; ".join(k.split("#")[0] for k in lost[:5]))
        tt, errs, stats = pipeline.generate(inp, cfg, ov, locked=locked, fixed_rooms=fixed, progress=progress,
                                            time_limit=limit, b=b, prev=prev or None, prev_rooms=prev_rooms,
                                            control=control, hints=hints or None)
        progress("writing Excel files")
        export.write_all(tt, errs, stats, run_dir(run_id) / "exports")
        with session_scope() as db:
            run = db.get(Run, run_id)
            db.add_all(Placement(run_id=run_id, sid=sid, skey=b.sessions[sid].skey, day=d, start=h,
                                 room=tt.room_of.get(sid), locked=sid in locked) for sid, (d, h) in tt.place.items())
            run.status, run.finished_at = "done", now()
            run.stage = ("stopped by you — best timetable so far kept, " if stats.get("stopped_early") else "done ") + \
                f"in {time.time() - t0:.0f}s"
            run.stats, run.errors, run.report = stats, errs, [list(x) for x in b.report]
            run.exports_stale = False
        with _cache_lock:
            _cache[run_id] = b
    except pipeline.PipelineError as e:
        _set(run_id, status="cancelled" if e.cancelled else "failed", stage="cancelled" if e.cancelled else "failed",
             message=str(e), problems=e.problems, report=[list(x) for x in e.report], finished_at=now())
    except Exception as e:  # noqa
        log.exception("run %s failed", run_id)
        _set(run_id, status="failed", stage="failed", message=f"{type(e).__name__}: {e}",
             problems=[traceback.format_exc(limit=3)], finished_at=now())
    finally:
        _controls.pop(run_id, None)


# ---------------------------------------------------------------- manual edits
def _snap(p):
    return {"day": p.day, "start": p.start, "room": p.room, "locked": p.locked}


def _validate_move(tt, s, day, start, room):
    cfg = tt.cfg
    if not 0 <= day < len(cfg.days):
        raise MoveError(f"day must be one of {', '.join(cfg.days)}")
    if start < 0 or start + s.dur > cfg.slots:
        last = cfg.end_hour - s.dur
        raise MoveError(f"a {s.dur}-hour session must start between {cfg.start_hour}:00 and {last}:00")
    if s.kind == "LAB" and start not in lab_starts(cfg):
        raise MoveError(f"labs are 2-hour blocks starting at {', '.join(f'{h}:00' for h in cfg.lab_starts)}")
    if room is not None:
        ok = {r.code: r for r in eligible(s, rooms_by_pool(tt.b))}
        if room not in ok:
            known = {r.code for r in tt.b.rooms + tt.b.labs}
            if room not in known:
                raise MoveError(f"no room called '{room}'")
            raise MoveError(f"{room} cannot hold this session ({s.size} students, needs "
                            f"{'a classroom' if s.pool == 'CR' else 'a ' + s.pool + ' lab'})")


def move(db, run: Run, sid: int, day=None, hour=None, room=None, locked=None, user=""):
    """day: name or index; hour: clock hour to start (e.g. 14). Impossible moves are refused;
    clashes are allowed but reported (so you can fix them in two steps)."""
    tt = timetable_for(db, run)
    cfg = tt.cfg
    p = db.scalar(select(Placement).where(Placement.run_id == run.id, Placement.sid == sid))
    if p is None:
        raise MoveError(f"session {sid} is not in run {run.id}")
    s = tt.b.sessions[sid]
    before = _snap(p)
    nd = p.day
    if day is not None:
        if isinstance(day, str):
            if day not in cfg.days:
                raise MoveError(f"day must be one of {', '.join(cfg.days)}")
            nd = cfg.days.index(day)
        else:
            nd = int(day)
    ns = p.start if hour is None else int(hour) - cfg.start_hour
    _validate_move(tt, s, nd, ns, room)
    moved = (nd, ns) != (p.day, p.start)
    p.day, p.start = nd, ns
    if room is not None:
        p.room = room
    elif moved:
        p.room = _best_room(tt, s, (nd, ns), sid)
    if locked is not None:
        p.locked = bool(locked)
    elif moved or room is not None:
        p.locked = True              # a hand-placed session stays put on re-solve
    after = _snap(p)
    if after != before:
        db.add(PlacementEdit(run_id=run.id, sid=sid, skey=p.skey, before=before, after=after, username=user))
    return _recheck(db, run, tt, sid, p)


def lock_many(db, run: Run, sids, locked=True, user=""):
    """lock or unlock many sessions at once (e.g. a whole class) so a re-solve keeps them where they are"""
    timetable_for(db, run)                     # refuses runs that are not finished
    want, n = set(int(x) for x in sids), 0
    for p in db.scalars(select(Placement).where(Placement.run_id == run.id, Placement.sid.in_(want))):
        if p.locked != bool(locked):
            before = _snap(p)
            p.locked = bool(locked)
            db.add(PlacementEdit(run_id=run.id, sid=p.sid, skey=p.skey, before=before, after=_snap(p), username=user))
            n += 1
    db.commit()
    return n


def _recheck(db, run, tt, sid, p):
    tt.place[sid] = (p.day, p.start)
    tt.room_of[sid] = p.room
    errs, stats = verify.check(tt.b, tt.place, tt.room_of)
    stats.update({k: run.stats.get(k) for k in ("status", "seconds", "objective") if k in (run.stats or {})})
    stats["edited"] = True
    run.errors, run.stats, run.exports_stale = errs, stats, True
    db.commit()
    mine = {k: [e for e in v if e.get("sid") == sid or sid in (e.get("sids") or [])] for k, v in errs.items()}
    return {k: v for k, v in mine.items() if v}, stats


def undo(db, run: Run):
    e = db.scalar(select(PlacementEdit).where(PlacementEdit.run_id == run.id, PlacementEdit.undone.is_(False))
                  .order_by(PlacementEdit.id.desc()))
    if e is None:
        raise MoveError("nothing to undo")
    tt = timetable_for(db, run)
    p = db.scalar(select(Placement).where(Placement.run_id == run.id, Placement.sid == e.sid))
    p.day, p.start, p.room, p.locked = e.before["day"], e.before["start"], e.before["room"], e.before["locked"]
    e.undone = True
    conflicts, stats = _recheck(db, run, tt, e.sid, p)
    return e, conflicts, stats


def history(db, run: Run):
    b = builder_for(run)
    cfg = b.cfg
    fmt = lambda x: f"{cfg.days[x['day']]} {cfg.start_hour + x['start']}:00 {x['room'] or ''}" + \
        (" (locked)" if x["locked"] else "")
    out = []
    for e in db.scalars(select(PlacementEdit).where(PlacementEdit.run_id == run.id).order_by(PlacementEdit.id.desc())):
        s = b.sessions[e.sid] if e.sid < len(b.sessions) else None
        out.append({"id": e.id, "sid": e.sid, "session": f"{s.course} — {s.group_label}" if s else e.skey,
                    "from": fmt(e.before), "to": fmt(e.after), "user": e.username,
                    "at": (e.at if e.at.tzinfo else e.at.replace(tzinfo=__import__("datetime").timezone.utc)).isoformat(),
                    "undone": e.undone})
    return out


def _best_room(tt, s, slot, sid):
    """keep the current room if still free, else any free eligible room"""
    d, h = slot
    taken = {}
    for x, (dd, hh) in tt.place.items():
        if x == sid:
            continue
        for k in range(tt.b.sessions[x].dur):
            taken.setdefault((dd, hh + k), set()).add(tt.room_of.get(x))
    cand = eligible(s, rooms_by_pool(tt.b))
    cur = tt.room_of.get(sid)
    for r in sorted(cand, key=lambda r: (r.code != cur, r.cap)):
        if all((d, h + k) in r.avail and r.code not in taken.get((d, h + k), ()) for k in range(s.dur)):
            return r.code
    return cur


def ensure_exports(db, run: Run):
    out = run_dir(run.id) / "exports"
    if run.exports_stale or not (out / "timetables.zip").exists():
        tt = timetable_for(db, run)
        export.write_all(tt, run.errors or {}, run.stats or {}, out)
        run.exports_stale = False
        db.commit()
    return out


def free_slots(db, run: Run, sid: int):
    """every start where this session could go with no student, faculty or room clash -> [[day, slot], ...]"""
    from collections import defaultdict
    tt = timetable_for(db, run)
    b, cfg = tt.b, tt.cfg
    if not 0 <= sid < len(b.sessions):
        raise MoveError(f"session {sid} is not in run {run.id}")
    s = b.sessions[sid]
    unit_tok, fac_busy, room_busy = defaultdict(set), set(), defaultdict(set)
    for o in b.sessions:
        if o.sid == sid or o.sid not in tt.place:
            continue
        d, h = tt.place[o.sid]
        for k in range(o.dur):
            sl = (d, h + k)
            for u in o.units:
                unit_tok[(u, sl)].add(("S", o.sid))
            for key in o.keys:
                for u in b.basket_units[key]:
                    unit_tok[(u, sl)].add(("K", key))
            if not o.tba:
                fac_busy.add((o.faculty, sl))
            r = tt.room_of.get(o.sid)
            if r:
                room_busy[sl].add(r)
    mine = [(u, ("S", sid)) for u in s.units] + [(u, ("K", key)) for key in s.keys for u in b.basket_units[key]]
    unav = b.faculty_unavailable().get(s.faculty, set())
    rooms = eligible(s, rooms_by_pool(b))
    starts = lab_starts(cfg) if s.kind == "LAB" else range(0, cfg.slots - s.dur + 1)
    out = []
    for d in range(len(cfg.days)):
        for h in starts:
            sls = [(d, h + k) for k in range(s.dur)]
            ok = True
            for sl in sls:
                if (not s.tba and (s.faculty, sl) in fac_busy) or sl in unav:
                    ok = False
                    break
                for u, tok in mine:
                    have = unit_tok.get((u, sl))
                    if have and (tok[0] == "S" or have - {tok}):
                        ok = False
                        break
                if not ok:
                    break
            if ok and not any(all(sl in r.avail and r.code not in room_busy[sl] for sl in sls) for r in rooms):
                ok = False
            if ok:
                out.append([d, h])
    return out
