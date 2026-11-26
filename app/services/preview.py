"""Read the current uploads (no solving) to show what the generator will work with."""
import json
import threading
from collections import defaultdict

from ..engine import pipeline
from ..engine.solver import eligible, rooms_by_pool
from . import store

_lock = threading.Lock()
_cache = {}


def builder(db):
    files = store.active_files(db)
    miss = store.missing_kinds(files)
    if miss:
        raise ValueError(f"upload these first: {', '.join(miss)}")
    cfg, ov = store.get_settings(db), store.get_overrides(db)
    key = json.dumps([[f.id for f in files], cfg.to_dict(), ov.to_dict()], sort_keys=True, default=str)
    with _lock:
        if key in _cache:
            return _cache[key]
    b = pipeline.build(store.inputs_from(files), cfg, ov)
    with _lock:
        _cache.clear()
        _cache[key] = b
    return b


def over_map(b):
    return {f: h - allowed for f, mx, h, allowed in b.overloaded()}


def load_check(db, section, key, value):
    """would this fix push anyone above max load + the allowed extra? -> list of messages (empty = fine).
    Only people the fix makes worse count, so old problems in the sheet never block an unrelated fix."""
    try:
        b0 = builder(db)
    except Exception:
        return []                                   # no data yet: nothing to check against
    ov = store.get_overrides(db).to_dict()
    if value is None:
        ov[section].pop(key, None)
    else:
        ov[section][key] = value
    from ..engine.settings import Overrides
    files = store.active_files(db)
    b1 = pipeline.build(store.inputs_from(files), store.get_settings(db), Overrides.from_dict(ov))
    before, cap = over_map(b0), b1.cfg.max_extra_load
    out = []
    for f, mx, h, allowed in b1.overloaded():
        if h - allowed > before.get(f, 0):
            out.append(f"{f} would teach {h} hrs/week; max load {mx} + {cap} extra allows {allowed}")
    return out


def validation(db):
    b = builder(db)
    rbp = rooms_by_pool(b)
    no_room = [s for s in b.sessions if not eligible(s, rbp)]
    cap = b.cfg.max_extra_load
    over = [{"faculty": f, "max_load": mx, "extra": cap, "allowed": allowed, "assigned": h, "over_by": h - allowed}
            for f, mx, h, allowed in b.overloaded()]
    extra_used = [{"faculty": f, "max_load": mx, "assigned": h, "extra": h - mx}
                  for f, d, mx, ex, h in b.load_report() if mx is not None and mx < h <= mx + cap]
    problems = [{"level": l, "area": a, "message": m} for l, a, m in b.report if not (l == "error" and a == "Load")]
    for o in over:
        problems.append({"level": "error", "area": "Load",
                         "message": f"{o['faculty']}: {o['assigned']} hrs/week, but max load {o['max_load']} + "
                                    f"{cap} extra allows {o['allowed']}. Reassign {o['over_by']} hr(s)."})
    for s in no_room:
        problems.append({"level": "error", "area": "Rooms",
                         "message": f"No {s.pool} room holds {s.size} students for {s.course} ({s.group_label})"})
    return {
        "ok": not no_room and not over,
        "can_generate": not over,
        "max_extra_load": cap,
        "faculty_extra_load": extra_used,
        "summary": {"cohorts": len(b.cohorts), "divisions": sum(c.n_div for c in b.cohorts.values()),
                    "sessions": len(b.sessions), "hours": sum(s.dur for s in b.sessions),
                    "tba_hours": sum(s.dur for s in b.sessions if s.tba), "classrooms": len(b.rooms),
                    "labs": len(b.labs), "faculty": len({s.faculty for s in b.sessions if not s.tba}),
                    "faculty_over_max": len(over), "warnings": sum(1 for p in problems if p["level"] != "info")},
        "faculty_over_max": over,
        "problems": problems,
    }


def faculty(db):
    b = builder(db)
    hrs, courses = defaultdict(int), defaultdict(set)
    for s in b.sessions:
        if not s.tba:
            hrs[s.faculty] += s.dur
            courses[s.faculty].add(f"{s.course} ({s.prog} S{s.sem})")
    ov = store.get_overrides(db).faculty
    names = sorted(set(hrs) | set(ov))
    un = b.faculty_unavailable()
    cfg = b.cfg
    sheet = {f for f in un if not (f in ov and ov[f].get("unavailable") is not None)}
    hods = store.hod_flags(db)
    return [{"name": f, "designation": b.desig.get(f, ""), "max_load": b.maxload.get(f),
             "hod": store.is_hod(hods, f, b.desig.get(f, "")), "hod_set_by_admin": f in hods,
             "extra_offered": b.extra_hours(f), "assigned_hours": hrs.get(f, 0), "courses": sorted(courses[f]),
             "allowed": (b.maxload[f] + cfg.max_extra_load) if b.maxload.get(f) is not None else None,
             "unavailable": sorted([cfg.days[d], cfg.start_hour + t] for d, t in un.get(f, ())),
             "unavailable_from_sheet": f in sheet, "override": ov.get(f)} for f in names]


def rooms(db):
    b = builder(db)
    ov = store.get_overrides(db).rooms
    owners = b.room_owners()
    return [{"code": r.code, "name": r.name, "kind": r.kind, "pool": r.pool, "capacity": r.cap, "type": r.style,
             "floor": r.floor, "restrict": r.restrict, "free_hours": len(r.avail), "override": ov.get(r.code),
             "owners": sorted(owners.get(r.code, ()))} for r in b.rooms + b.labs]


def courses(db):
    b = builder(db)
    agg = {}
    for s in b.sessions:
        a = agg.setdefault(s.course_key, {"key": s.course_key, "programme": s.prog, "sem": s.sem, "course": s.course,
                                          "elective": s.elective, "lecture_hrs": 0, "lab_hrs": 0, "tutorial_hrs": 0,
                                          "tba_hrs": 0, "faculty": set(), "source": s.source})
        a[{"TH": "lecture_hrs", "LAB": "lab_hrs", "TUT": "tutorial_hrs"}[s.kind]] += s.dur
        if s.tba:
            a["tba_hrs"] += s.dur
        else:
            a["faculty"].add(s.faculty)
    ov = store.get_overrides(db).courses
    out = []
    for a in sorted(agg.values(), key=lambda a: (a["programme"], a["sem"], a["course"])):
        a["faculty"] = sorted(a["faculty"])
        a["override"] = ov.get(a["key"])
        out.append(a)
    return out


def divisions(db):
    b = builder(db)
    ov = store.get_overrides(db).divisions
    return [{"cohort": c.cid, "programme": c.prog, "sem": c.sem, "divisions": c.n_div, "batches_per_division": c.nb,
             "size": c.size, "override": ov.get(c.cid)} for c in sorted(b.cohorts.values(), key=lambda c: (c.prog, c.sem))]
