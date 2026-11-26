"""Independent checker: re-tests every rule on a finished (or hand-edited) timetable
without using anything from the solver model."""
from collections import defaultdict

RULES = [  # (code, what it checks, error key)
    ("R1", "No faculty takes 3 theory lectures in a row (labs break the run)", "R1 3 theory lectures in a row"),
    ("R2", "No class has more than 5 hours in a row (then at least 1 hr break)", "R2 more than 5 hours in a row"),
    ("R3", "Labs are 2-hour blocks only", "R3 lab not a 2-hour block"),
    ("R4", "Tutorials are 1 hour", "R4 tutorial length"),
    ("R5", "Everything starts at 8am or later and ends by closing time", "R5 outside college hours"),
    ("R6a", "No student group in two places at once", "student clash"),
    ("R6b", "Elective option: own lecture and lab never overlap", "elective option clash"),
    ("R6c", "No faculty in two places at once", "faculty clash"),
    ("R6d", "No room double-booked", "room double-booked"),
    ("R6e", "Faculty only in their available hours (and nobody in a meeting slot)", "faculty unavailable"),
    ("R7a", "Room capacity at least the group size", "room too small"),
    ("R7b", "Right room type (classroom / correct lab; a small elective lecture may use a lab)", "wrong room type"),
    ("R7c", "Programmes use only their own rooms or shared ones", "room of another programme"),
    ("R8", "Reserved (School of Commerce) labs never used", "reserved lab used"),
    ("R8b", "Labs used only in free (green) grid slots", "room used outside its free hours"),
    ("F1", "Faculty within the maximum teaching hours a day and in college at most 8 hours a day (settable)",
     "faculty over daily maximum"),
    ("F2", "No faculty above max load + the allowed extra hours (2 by default)", "faculty over max load"),
    ("L1", "Every class (all its batches together) gets a free hour in the break window, when one is set",
     "no lunch hour"),
    ("S1", "Same course at most 2 lecture hours a day per group (labs once)", "same course twice in a day"),
    ("S2", "Every session placed and given a room", "no room"),
]


def check(b, place, room_of):
    cfg = b.cfg
    S = b.sessions
    ND = len(cfg.days)
    errs = defaultdict(list)
    room_by = {r.code: r for r in b.rooms + b.labs}
    reserved = {c.upper() for c in cfg.reserved_lab_codes}
    unavail = b.faculty_unavailable()
    owner_of = b.room_owners() if hasattr(b, "room_owners") else {}

    def slots(s):
        d, h = place[s.sid]
        return [(d, h + k) for k in range(s.dur)]

    def where(sl):
        return f"{cfg.days[sl[0]]} {sl[1] + cfg.start_hour}:00"

    for s in S:
        if s.sid not in place:
            errs["no room"].append({"sid": s.sid, "msg": f"{s.course} ({s.group_label}) not placed"})
    S = [s for s in S if s.sid in place]
    for s in S:
        d, h = place[s.sid]
        if h < 0 or h + s.dur > cfg.slots or d >= ND:
            errs["R5 outside college hours"].append({"sid": s.sid, "msg": f"{s.course} at {where((d, h))}"})
        if s.kind == "LAB" and (s.dur != cfg.lab_hours or (h + cfg.start_hour) not in cfg.lab_starts):
            errs["R3 lab not a 2-hour block"].append({"sid": s.sid, "msg": f"{s.course} lab at {where((d, h))}"})
        if s.kind == "TUT" and s.dur != 1:
            errs["R4 tutorial length"].append({"sid": s.sid, "msg": s.course})
        bad = unavail.get(s.faculty, set())
        if any(sl in bad for sl in slots(s)):
            errs["faculty unavailable"].append({"sid": s.sid, "msg": f"{s.faculty} unavailable {where((d, h))}"})

    act = defaultdict(lambda: defaultdict(set))
    for s in S:
        for sl in slots(s):
            for u in s.units:
                act[u][sl].add(("S", s.sid))
            for k in s.keys:
                for u in b.basket_units[k]:
                    act[u][sl].add(("K", k))
    for u, m in act.items():
        for sl, a in m.items():
            if len(a) > 1:
                sids = [x[1] for x in a if x[0] == "S"]
                errs["student clash"].append({"sid": sids[0] if sids else None, "sids": sids,
                                              "msg": f"{u[0]} Div {chr(65 + u[1])}-B{u[2] + 1} has {len(a)} "
                                                     f"things at {where(sl)}"})
        for d in range(ND):
            run = 0
            for t in range(cfg.slots):
                run = run + 1 if m.get((d, t)) else 0
                if run > cfg.max_consec_hours_class:
                    errs["R2 more than 5 hours in a row"].append(
                        {"msg": f"{u[0]} Div {chr(65 + u[1])}-B{u[2] + 1}: {run} hours in a row up to "
                                f"{where((d, t))}"})
    ch = defaultdict(lambda: defaultdict(list))
    for s in S:
        for c in s.chunks:
            for sl in slots(s):
                ch[c][sl].append(s.sid)
    for m in ch.values():
        for sl, l in m.items():
            if len(l) > 1:
                errs["elective option clash"].append({"sid": l[0], "sids": l,
                                                      "msg": f"{b.sessions[l[0]].course}: same students twice at "
                                                             f"{where(sl)}"})

    theory = ("TH", "TUT") if cfg.tutorial_counts_as_theory else ("TH",)
    fac = defaultdict(lambda: defaultdict(list))
    for s in S:
        for sl in slots(s):
            fac[s.faculty][sl].append(s)
    for f, m in fac.items():
        for sl, l in m.items():
            if len(l) > 1:
                errs["faculty clash"].append({"sid": l[0].sid, "sids": [x.sid for x in l],
                                              "msg": f"{f} has {len(l)} sessions at {where(sl)}"})
        for d in range(ND):
            run = 0
            for t in range(cfg.slots):
                run = run + 1 if any(x.kind in theory for x in m.get((d, t), [])) else 0
                if run > cfg.max_consec_theory_faculty:
                    errs["R1 3 theory lectures in a row"].append({"msg": f"{f}: {run} theory hours in a row up to "
                                                                         f"{where((d, t))}"})

    span = getattr(cfg, "faculty_max_day_span", 0)
    for f, m in fac.items():
        if f.startswith("TBA"):
            continue
        for d in range(ND):
            busy = [t for t in range(cfg.slots) if m.get((d, t))]
            if cfg.faculty_max_hours_per_day and len(busy) > cfg.faculty_max_hours_per_day:
                errs["faculty over daily maximum"].append(
                    {"msg": f"{f} teaches {len(busy)} hrs on {cfg.days[d]} (max {cfg.faculty_max_hours_per_day})"})
            if span and busy and busy[-1] - busy[0] + 1 > span:
                errs["faculty over daily maximum"].append(
                    {"msg": f"{f} is in college {busy[-1] - busy[0] + 1} hrs on {cfg.days[d]} "
                            f"({busy[0] + cfg.start_hour}:00-{busy[-1] + 1 + cfg.start_hour}:00, max {span})"})
    for s in S:                                    # meeting slots ("All faculty" rows): nobody teaches
        hit = [sl for sl in slots(s) if sl in getattr(b, "meeting", set())]
        if hit:
            errs["faculty unavailable"].append({"sid": s.sid, "msg": f"{s.course} during the meeting at {where(hit[0])}"})
    for f, mx, h, allowed in b.overloaded():
        errs["faculty over max load"].append({"msg": f"{f}: {h} hrs/week, max load {mx} + {cfg.max_extra_load} "
                                                     f"extra = {allowed}"})
    lunch = [h - cfg.start_hour for h in cfg.lunch_hours if cfg.start_hour <= h < cfg.end_hour]
    if lunch:
        divs = defaultdict(list)
        for u in act:
            divs[(u[0], u[1])].append(u)
        for (cid, dv), us in divs.items():
            for d in range(ND):
                if all(any(act[u].get((d, t)) for u in us) for t in lunch):
                    errs["no lunch hour"].append({"msg": f"{cid} Div {chr(65 + dv)} has no common free hour between "
                                                         f"{lunch[0] + cfg.start_hour}:00 and "
                                                         f"{lunch[-1] + 1 + cfg.start_hour}:00 on {cfg.days[d]}"})

    rm = defaultdict(lambda: defaultdict(list))
    for s in S:
        r = room_of.get(s.sid)
        if r is None or r not in room_by:
            errs["no room"].append({"sid": s.sid, "msg": f"{s.course} ({s.group_label}) has no room"})
            continue
        room = room_by[r]
        if room.cap + (getattr(cfg, "lab_extra_seats", 0) if s.kind == "LAB" else 0) < s.size:
            errs["room too small"].append({"sid": s.sid, "msg": f"{r} holds {room.cap}, group is {s.size}"})
        lab_lecture = (s.kind == "TH" and s.elective and room.kind == "LAB"
                       and getattr(cfg, "elective_theory_in_labs", False))
        if ((s.kind == "LAB") != (room.kind == "LAB") and not lab_lecture) or \
                (s.kind == "LAB" and room.pool != s.pool) or (room.restrict and room.restrict != s.restrict):
            errs["wrong room type"].append({"sid": s.sid, "msg": f"{s.course} {s.kind} in {r}"})
        owners = owner_of.get(r)
        if owners and s.prog not in owners:
            errs["room of another programme"].append({"sid": s.sid, "msg": f"{s.course} ({s.prog}) in {r}, which "
                                                                         f"belongs to {', '.join(sorted(owners))}"})
        if r.upper() in reserved:
            errs["reserved lab used"].append({"sid": s.sid, "msg": r})
        for sl in slots(s):
            rm[r][sl].append(s.sid)
            if sl not in room.avail:
                errs["room used outside its free hours"].append({"sid": s.sid, "msg": f"{r} is not free at {where(sl)}"})
    for r, m in rm.items():
        for sl, l in m.items():
            if len(l) > 1:
                errs["room double-booked"].append({"sid": l[0], "sids": l, "msg": f"{r} at {where(sl)}"})

    sp = defaultdict(lambda: defaultdict(list))
    for s in S:
        sp[s.spread_key][place[s.sid][0]].append(s.sid)
    for k, m in sp.items():
        lim = cfg.max_labs_per_day_per_course if k[1] == "LAB" else cfg.max_theory_per_day_per_course
        for d, l in m.items():
            if len(l) > lim:
                errs["same course twice in a day"].append({"sid": l[0], "sids": l,
                                                           "msg": f"{b.sessions[l[0]].course}: {len(l)} on "
                                                                  f"{cfg.days[d]} (max {lim})"})

    sat = cfg.days.index("Sat") if "Sat" in cfg.days else -1
    gaps = 0
    divs = defaultdict(set)
    for u, m in act.items():
        divs[(u[0], u[1])] |= set(m)
    for sl in divs.values():
        for d in range(ND):
            hrs = sorted(t for dd, t in sl if dd == d)
            if hrs:
                gaps += (hrs[-1] - hrs[0] + 1) - len(hrs)
    weekdays = len([d for d in cfg.days if d != "Sat"]) or 1
    stats = {"sessions": len(b.sessions), "hours": sum(s.dur for s in b.sessions),
             "tba_hours": sum(s.dur for s in b.sessions if s.tba),
             "saturday_hours": sum(s.dur for s in S if place[s.sid][0] == sat),
             "division_idle_hours": gaps,
             "classroom_use_pct": round(100 * sum(len(m) for r, m in rm.items() if room_by[r].kind == "CR") /
                                        max(len(b.rooms) * cfg.slots * weekdays, 1), 1),
             "violations": sum(len(v) for v in errs.values())}
    fidle = fsingle = fmax = 0
    for f, m in fac.items():
        if f.startswith("TBA"):
            continue
        for d in range(ND):
            hrs = sorted(t for (dd, t) in m if dd == d)
            if hrs:
                fidle += (hrs[-1] - hrs[0] + 1) - len(hrs)
                fsingle += len(hrs) == 1
                fmax = max(fmax, len(hrs))
    stats.update(faculty_idle_hours=fidle, faculty_single_class_days=fsingle, faculty_max_hours_in_a_day=fmax)
    return dict(errs), stats


def rule_table(errs):
    return [{"rule": code, "check": txt, "violations": len(errs.get(key, [])),
             "result": "PASS" if not errs.get(key) else "FAIL"} for code, txt, key in RULES]
