"""Explain why no timetable exists.

1. Capacity checks with exact numbers (instant): a faculty member, a class, a lab pool or the
   classrooms simply need more hours than the week has.
2. Relaxation probes: switch off one rule group at a time; if the timetable becomes possible,
   that rule (with this data) is the blocker."""
from collections import defaultdict

from . import solver as SV


def capacity_checks(b, locked=None):
    cfg = b.cfg
    ND, NT = len(cfg.days), cfg.slots
    out = []
    unavail = b.faculty_unavailable()
    # faculty
    need = defaultdict(int)
    for s in b.sessions:
        need[s.faculty] += s.dur
    for f, h in need.items():
        cap_day = cfg.faculty_max_hours_per_day if (cfg.faculty_max_hours_per_day and not f.startswith("TBA")) else NT
        bad = unavail.get(f, set())
        usable = sum(min(cap_day, NT - sum(1 for t in range(NT) if (d, t) in bad)) for d in range(ND))
        if h > usable:
            out.append(f"{f} must teach {h} hrs/week but has only {usable} usable hours "
                       f"({ND} days, max {cap_day}/day" + (", minus unavailable hours" if bad else "") + ")")
    # classes (a division batch)
    w = cfg.max_consec_hours_class
    per_day = NT - NT // (w + 1) - (1 if cfg.lunch_hours else 0)
    unit_need = defaultdict(int)
    for s in b.sessions:
        for u in s.units:
            unit_need[u] += s.dur
    chunk_h = defaultdict(int)
    chunk_keys = defaultdict(set)
    for s in b.sessions:
        for c in s.chunks:
            chunk_h[c] += s.dur
            chunk_keys[c] |= set(s.keys)
    key_min = defaultdict(int)
    for c, h in chunk_h.items():
        for k in chunk_keys[c]:
            key_min[k] = max(key_min[k], h)
    for k, units in b.basket_units.items():
        for u in units:
            unit_need[u] += key_min.get(k, 0)
    worst = {}
    for u, h in unit_need.items():
        dv = (u[0], u[1])
        if h > per_day * ND and h > worst.get(dv, (0,))[0]:
            worst[dv] = (h,)
    for (cid, d), (h,) in worst.items():
        out.append(f"{cid} Div {chr(65 + d)} needs {h} hrs/week but at most {per_day * ND} fit "
                   f"({per_day}/day with the {w}-hours-in-a-row rule" + (" and a lunch hour" if cfg.lunch_hours else "")
                   + f", {ND} days)")
    # lab pools and classrooms
    rbp = SV.rooms_by_pool(b)
    starts = SV.lab_starts(cfg)
    pool_need = defaultdict(int)
    for s in b.sessions:
        pool_need[s.pool] += s.dur
    for pool, h in pool_need.items():
        rooms = rbp.get(pool, [])
        if pool == "CR":
            have = len(rooms) * NT * ND
        else:
            have = sum(cfg.lab_hours for r in rooms for d in range(ND) for t in starts if SV.block_free(r, d, t, cfg.lab_hours))
        if h > have:
            what = "classrooms" if pool == "CR" else f"{pool} labs"
            out.append(f"{what}: {h} hrs/week needed but only {have} room-hours are free")
    # owned rooms: each programme's sessions must fit its own rooms plus the shared ones
    if rbp.owned:
        def room_hours(rooms, pool):
            if pool == "CR":
                return len(rooms) * NT * ND
            return sum(cfg.lab_hours for r in rooms for d in range(ND) for t in starts if SV.block_free(r, d, t, cfg.lab_hours))
        need = defaultdict(int)
        for s in b.sessions:
            need[(s.prog, s.pool)] += s.dur
        for (prog, pool), h in sorted(need.items()):
            rooms = [r for r in rbp.get(pool, []) if rbp.allowed(prog, r.code)]
            have = room_hours(rooms, pool)
            if h > have:
                what = "classrooms" if pool == "CR" else f"{pool} labs"
                mine = sum(1 for r in rooms if r.code in rbp.own.get(prog, ()))
                out.append(f"{prog} needs {h} hrs/week in {what} but its {mine} own and {len(rooms) - mine} shared "
                           f"{what} give only {have} room-hours. Give {prog} more rooms.")
    # same course too often for the week
    spread = defaultdict(int)
    for s in b.sessions:
        spread[s.spread_key] += 1
    for key, n in spread.items():
        lim = cfg.max_labs_per_day_per_course if key[1] == "LAB" else cfg.max_theory_per_day_per_course
        if n > lim * ND:
            s = next(x for x in b.sessions if x.spread_key == key)
            out.append(f"{s.course} ({s.group_label}) has {n} {key[1].lower()} sessions but only {lim}/day x {ND} days allowed")
    return out


def probes(b, locked=None, seconds=20, progress=None):
    cfg = b.cfg
    groups = ["R1", "R2", "spread", "rooms", "lab_grid"]
    if cfg.faculty_max_hours_per_day:
        groups.append("faculty_cap")
    if cfg.lunch_hours:
        groups.append("lunch")
    if b.faculty_unavailable():
        groups.append("unavailable")
    if locked:
        groups.append("locks")
    found = []
    for g in groups:
        if progress:
            progress(f"diagnosing: trying without '{SV.RELAXABLE[g]}'")
        st, place, _ = SV.solve(b, time_limit=seconds, locked=locked, relax={g}, optimise=False)
        if place is not None:
            found.append(g)
    return found


def explain(b, locked=None, seconds=20, progress=None):
    msgs = capacity_checks(b, locked)
    found = probes(b, locked, seconds, progress)
    for g in found:
        msgs.append(f"A timetable IS possible if this rule is relaxed: {SV.RELAXABLE[g]}")
    if not msgs:
        msgs.append("No single rule is the blocker within the probe time. Try a longer time limit, allow Saturday, "
                    "add rooms/labs, or unlock some sessions.")
    return msgs
