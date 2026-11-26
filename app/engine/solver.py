"""CP-SAT model: every session gets a day and a start hour. Rooms are chosen afterwards
(rooms.py); counting constraints here guarantee a room exists in every slot.

Rule groups can be switched off one at a time (`relax`) to find out WHY no timetable exists."""
import os
import threading
import time
from collections import defaultdict

from ortools.sat.python import cp_model

RELAXABLE = {
    "R1": "faculty: no 3 theory lectures in a row",
    "R2": "class: no more than 5 hours in a row",
    "spread": "same course at most once a day",
    "rooms": "enough rooms/labs of the right size in every slot",
    "lab_grid": "labs only in their free (green) slots",
    "faculty_cap": "faculty: maximum hours per day",
    "lunch": "every class gets a lunch hour",
    "unavailable": "faculty unavailable hours",
    "locks": "locked sessions stay where they are",
}


# internal: classes kept inside a morning window; an hour past it costs far more than any other preference,
# so the solver only goes past it when the week cannot fit otherwise
_DAY_END = {("CSBS", 6): 14}
_DAY_END_COST = 1000
# internal: labs of these classes go at this start hour wherever possible
_LAB_START = {("CSBS", 6): 8}
_LAB_START_COST = 40


def past_day_end(s, start_slot, cfg):
    """hours of session s past its class's internal end hour if it starts at start_slot (0 = fine)"""
    end = _DAY_END.get((s.prog, s.sem))
    return 0 if end is None else max(0, min(start_slot + s.dur - (end - cfg.start_hour), s.dur))


def lab_starts(cfg):
    return [h - cfg.start_hour for h in cfg.lab_starts
            if cfg.start_hour <= h and h + cfg.lab_hours <= cfg.end_hour]


def block_free(room, d, t, dur):
    return all((d, t + k) in room.avail for k in range(dur))


class RoomPools(defaultdict):
    """rooms by pool, plus who owns what (programme -> own room codes; everything unowned is shared)"""

    def __init__(self):
        super().__init__(list)
        self.own, self.owned = {}, set()
        self.labs, self.elective_labs, self.lab_extra = [], False, 0

    def allowed(self, prog, code):
        if not self.owned or code not in self.owned:
            return True                      # shared room
        return code in self.own.get(prog, ())


def eligible(s, rooms_by_pool):
    rbp = rooms_by_pool
    ok = rbp.allowed if isinstance(rbp, RoomPools) else (lambda p, c: True)
    rooms = list(rbp.get(s.pool, []))
    if getattr(rbp, "elective_labs", False) and s.kind == "TH" and s.elective:
        rooms += rbp.labs                      # a small elective group may have its lecture in a lab
    extra = getattr(rbp, "lab_extra", 0) if s.kind == "LAB" else 0
    return [r for r in rooms if r.cap + extra >= s.size and (not r.restrict or s.restrict == r.restrict)
            and ok(s.prog, r.code)]


def rooms_by_pool(b):
    out = RoomPools()
    for r in b.rooms + b.labs:
        out[r.pool].append(r)
    own = getattr(b, "prog_rooms", {}) or {}
    out.own = {p: set(v) for p, v in own.items()}
    out.owned = {c for v in own.values() for c in v}
    out.labs = list(b.labs)
    out.elective_labs = bool(getattr(b.cfg, "elective_theory_in_labs", False))
    out.lab_extra = int(getattr(b.cfg, "lab_extra_seats", 0) or 0)
    return out


class Control:
    """lets another thread stop a running solve; the best timetable found so far is kept"""

    def __init__(self):
        self.cancelled = False
        self._solver = None
        self._lock = threading.Lock()

    def attach(self, solver):
        with self._lock:
            self._solver = solver
            if self.cancelled:
                solver.stop_search()

    def cancel(self):
        with self._lock:
            self.cancelled = True
            if self._solver is not None:
                self._solver.stop_search()


class Progress(cp_model.CpSolverSolutionCallback):
    def __init__(self, fn, optimise=True, offset=0):
        super().__init__()
        self.fn, self.t0, self.n, self.optimise, self.offset = fn, time.time(), 0, optimise, offset
        self.best = None
        self.last_gain = None        # time of the last real improvement

    def on_solution_callback(self):
        self.n += 1
        v = self.ObjectiveValue() if self.optimise else 0
        if self.best is None or v < self.best - 1e-6:
            self.best = v
            self.last_gain = time.time()
        if self.fn:
            if self.optimise:
                self.fn(f"solution {self.n}: score {v:.0f} after {time.time() - self.t0 + self.offset:.0f}s")
            else:
                self.fn(f"draft timetable found after {time.time() - self.t0 + self.offset:.0f}s")


def _watchdog(solver, cb, stop_evt, first_solution_timeout, stall_seconds, reason):
    """stops the search when no first answer comes in time, or when answers stop improving"""
    t0 = time.time()
    while not stop_evt.wait(0.5):
        now = time.time()
        if cb.n == 0 and first_solution_timeout and now - t0 > first_solution_timeout:
            reason.append("no timetable found in time")
            solver.stop_search()
            return
        if cb.n and stall_seconds and cb.last_gain and now - cb.last_gain > stall_seconds:
            reason.append(f"no improvement for {stall_seconds}s")
            solver.stop_search()
            return


def solve(b, time_limit=None, locked=None, progress=None, log=False, prev=None, relax=(), control=None,
          optimise=True, hints=None, exclude_days=(), first_solution_timeout=None, stall_seconds=None,
          gap=None, time_offset=0):
    """locked {sid:(day,start)} fixed; prev {sid:(day,start)} previous run (warm start + stay-close objective);
    hints {sid:(day,start)} warm start only; exclude_days: day indexes not to use at all.
    Returns (status, place, info)."""
    cfg = b.cfg
    ND, NT = len(cfg.days), cfg.slots
    SAT = cfg.days.index("Sat") if "Sat" in cfg.days else None
    relax = set(relax)
    locked = {} if "locks" in relax else (locked or {})
    prev = prev or {}
    unavail = {} if "unavailable" in relax else b.faculty_unavailable()
    m = cp_model.CpModel()
    S = b.sessions
    rbp = rooms_by_pool(b)
    problems = []

    def room_ok(r, d, h, dur):
        return r.kind == "CR" or "lab_grid" in relax or block_free(r, d, h, dur)

    # ------------------------------------------------------------------ variables
    x, by_s = {}, defaultdict(list)
    cover = defaultdict(lambda: defaultdict(list))
    elig = {}
    for s in S:
        elig[s.sid] = eligible(s, rbp)
        if not elig[s.sid] and "rooms" not in relax:
            problems.append(f"No room can hold {s.course} ({s.group_label}): {s.size} students, needs a "
                            f"{'classroom' if s.pool == 'CR' else s.pool + ' lab'}")
            continue
        starts = lab_starts(cfg) if s.kind == "LAB" else list(range(NT - s.dur + 1))
        bad = unavail.get(s.faculty, set()) | (set() if "unavailable" in relax else getattr(b, "meeting", set()))
        for d in range(ND):
            if d in exclude_days and not (s.sid in locked and locked[s.sid][0] == d):
                continue
            for h in starts:
                if s.sid in locked and locked[s.sid] != (d, h):
                    continue
                if any((d, h + k) in bad for k in range(s.dur)):
                    continue
                if "rooms" not in relax and not any(room_ok(r, d, h, s.dur) for r in elig[s.sid]):
                    continue
                v = m.NewBoolVar(f"x{s.sid}_{d}_{h}")
                x[s.sid, d, h] = v
                by_s[s.sid].append(((d, h), v))
                for k in range(s.dur):
                    cover[s.sid][(d, h + k)].append(v)
        if not by_s[s.sid]:
            problems.append(f"No allowed time at all for {s.course} ({s.group_label}, {s.faculty})"
                            + (" — its locked slot is not allowed" if s.sid in locked else ""))
    if problems:
        return "INFEASIBLE", None, {"problems": problems, "elig": elig}
    for s in S:
        m.AddExactlyOne(v for _, v in by_s[s.sid])

    def cov(sid, d, t):
        return cover[sid].get((d, t), [])

    def exact_or(terms):
        y = m.NewBoolVar("")
        for v in terms:
            m.AddImplication(v, y)
        m.Add(y <= sum(terms))
        return y

    # ------------------------------------------------------------------ elective baskets
    busy = {}
    key_sessions = defaultdict(list)
    for s in S:
        for k in s.keys:
            key_sessions[k].append(s.sid)
    for k, sids in key_sessions.items():
        for d in range(ND):
            for t in range(NT):
                terms = [v for sid in sids for v in cov(sid, d, t)]
                if terms:
                    busy[k, d, t] = exact_or(terms)

    # ------------------------------------------------------------------ students
    unit_direct, unit_keys = defaultdict(list), defaultdict(list)
    for s in S:
        for u in s.units:
            unit_direct[u].append(s.sid)
    for k, units in b.basket_units.items():
        for u in units:
            unit_keys[u].append(k)
    all_units = set(unit_direct) | set(unit_keys)
    occ = {}
    w2 = cfg.max_consec_hours_class + 1
    lunch = [h - cfg.start_hour for h in cfg.lunch_hours if cfg.start_hour <= h < cfg.end_hour]
    for u in all_units:
        for d in range(ND):
            for t in range(NT):
                terms = [v for sid in unit_direct[u] for v in cov(sid, d, t)]
                terms += [busy[k, d, t] for k in unit_keys[u] if (k, d, t) in busy]
                occ[u, d, t] = terms
                if len(terms) > 1:
                    m.Add(sum(terms) <= 1)
            if "R2" not in relax:
                for t in range(NT - w2 + 1):
                    terms = [v for k in range(w2) for v in occ[u, d, t + k]]
                    if len(terms) > cfg.max_consec_hours_class:
                        m.Add(sum(terms) <= cfg.max_consec_hours_class)

    # break: every division (all its lab batches together) has at least one common free hour in the window
    if lunch and "lunch" not in relax:
        divs = defaultdict(list)
        for u in all_units:
            divs[(u[0], u[1])].append(u)
        for us in divs.values():
            for d in range(ND):
                ys = []
                for t in lunch:
                    terms = list({id(v): v for u in us for v in occ[u, d, t]}.values())
                    if terms:
                        ys.append(terms[0] if len(terms) == 1 else exact_or(terms))
                if len(ys) == len(lunch):
                    m.Add(sum(ys) <= len(lunch) - 1)

    chunk_s = defaultdict(list)
    for s in S:
        for c in s.chunks:
            chunk_s[c].append(s.sid)
    for sids in chunk_s.values():
        if len(sids) > 1:
            for d in range(ND):
                for t in range(NT):
                    terms = [v for sid in sids for v in cov(sid, d, t)]
                    if len(terms) > 1:
                        m.Add(sum(terms) <= 1)

    # ------------------------------------------------------------------ faculty
    fac_s = defaultdict(list)
    for s in S:
        fac_s[s.faculty].append(s)
    theory = ("TH", "TUT") if cfg.tutorial_counts_as_theory else ("TH",)
    w1 = cfg.max_consec_theory_faculty + 1
    obj = []
    for f, ss in fac_s.items():
        real = not ss[0].tba
        for d in range(ND):
            th, allt = {}, {}
            for t in range(NT):
                terms = [v for s in ss for v in cov(s.sid, d, t)]
                allt[t] = terms
                if len(terms) > 1:
                    m.Add(sum(terms) <= 1)
                th[t] = [v for s in ss if s.kind in theory for v in cov(s.sid, d, t)]
            if "R1" not in relax:
                for t in range(NT - w1 + 1):
                    terms = [v for k in range(w1) for v in th[t + k]]
                    if len(terms) > cfg.max_consec_theory_faculty:
                        m.Add(sum(terms) <= cfg.max_consec_theory_faculty)
            # a faculty member is in college at most faculty_max_day_span hours (first class start to last class end)
            span = cfg.faculty_max_day_span
            if real and span and "faculty_cap" not in relax and span < NT:
                for t1 in range(NT):
                    for t2 in range(t1 + span, NT):
                        if allt[t1] and allt[t2]:
                            m.Add(sum(allt[t1]) + sum(allt[t2]) <= 1)
            day_terms = [v for t in range(NT) for v in allt[t]]
            if real and cfg.faculty_max_hours_per_day and "faculty_cap" not in relax \
                    and len(day_terms) > cfg.faculty_max_hours_per_day:
                m.Add(sum(day_terms) <= cfg.faculty_max_hours_per_day)
            # faculty-friendly days (soft): no long idle stretches, no trips for a single hour
            if real and optimise and (cfg.faculty_idle_penalty or cfg.faculty_single_class_penalty):
                ys = [(t, exact_or(allt[t])) for t in range(NT) if allt[t]]
                if len(ys) >= 2:
                    used = exact_or([y for _, y in ys])
                    cnt = sum(y for _, y in ys)
                    if cfg.faculty_single_class_penalty:
                        single = m.NewBoolVar("")
                        m.Add(single >= 2 * used - cnt)
                        obj.append(cfg.faculty_single_class_penalty * single)
                    if cfg.faculty_idle_penalty:
                        first, last = m.NewIntVar(0, NT - 1, ""), m.NewIntVar(0, NT - 1, "")
                        for t, y in ys:
                            m.Add(first <= t).OnlyEnforceIf(y)
                            m.Add(last >= t).OnlyEnforceIf(y)
                        idle = m.NewIntVar(0, NT, "")
                        m.Add(idle >= last - first + 1 - cnt - 1)
                        obj.append(cfg.faculty_idle_penalty * idle)

    # ------------------------------------------------------------------ spread + symmetry breaking
    spread = defaultdict(list)
    for s in S:
        spread[s.spread_key].append(s)
    for key, ss in spread.items():
        lim = cfg.max_labs_per_day_per_course if key[1] == "LAB" else cfg.max_theory_per_day_per_course
        if "spread" not in relax:
            for d in range(ND):
                terms = [v for s in ss for (dd, _), v in by_s[s.sid] if dd == d]
                if len(terms) > lim:
                    m.Add(sum(terms) <= lim)
        if prev or hints:   # symmetry breaking would fight the warm start
            continue
        groups = defaultdict(list)
        for s in ss:
            if s.sid not in locked:
                groups[s.order_key].append(s)
        for g in groups.values():
            if len(g) < 2:
                continue
            dv = {}
            for s in g:
                dv[s.sid] = m.NewIntVar(0, ND - 1, "")
                m.Add(dv[s.sid] == sum(d * v for (d, _), v in by_s[s.sid]))
            for a, c in zip(g, g[1:]):
                if lim == 1 and "spread" not in relax:
                    m.Add(dv[a.sid] < dv[c.sid])
                else:
                    m.Add(dv[a.sid] <= dv[c.sid])

    # ------------------------------------------------------------------ rooms (Hall counting on nested sets)
    if "rooms" not in relax:
        pool_sessions = defaultdict(list)
        for s in S:
            pool_sessions[s.pool].append(s)
        room_of = {r.code: r for r in b.rooms + b.labs}
        # elective lectures that may also use labs share the labs with lab sessions: count them together
        groups = {"*": S} if rbp.elective_labs else pool_sessions
        for pool, ss in groups.items():
            sets = defaultdict(list)
            for s in ss:
                sets[frozenset(r.code for r in elig[s.sid])].append(s)
            for S_set in sets:
                members = [s for E, lst in sets.items() if E <= S_set for s in lst]
                for d in range(ND):
                    for t in range(NT):
                        terms = [v for s in members for v in cov(s.sid, d, t)]
                        if not terms:
                            continue
                        cap = sum(1 for c in S_set if room_of[c].kind == "CR" or "lab_grid" in relax
                                  or (d, t) in room_of[c].avail)
                        if len(terms) > cap:
                            m.Add(sum(terms) <= cap)
        # owned rooms: every programme fills its own rooms first and overflows into the shared ones; the
        # overflow of all programmes plus everyone without rooms of their own must fit the shared rooms
        if rbp.owned:
            for pool, ss in pool_sessions.items():
                rooms_p = rbp[pool]
                for L in sorted({s.size for s in ss}):
                    big = [s for s in ss if s.size >= L and all(r.pool == pool for r in elig[s.sid])]
                    progs = defaultdict(list)
                    for s in big:
                        progs[s.prog if s.prog in rbp.own else None].append(s)
                    if len(progs) < 2 and None in progs:
                        continue
                    for d in range(ND):
                        for t in range(NT):
                            def free(r):
                                return r.cap + (rbp.lab_extra if pool != "CR" else 0) >= L and \
                                    (r.kind == "CR" or "lab_grid" in relax or (d, t) in r.avail)
                            shared = sum(1 for r in rooms_p if r.code not in rbp.owned and free(r))
                            load = [v for s in progs.get(None, []) for v in cov(s.sid, d, t)]
                            over = []
                            for prog, lst in progs.items():
                                if prog is None:
                                    continue
                                terms = [v for s in lst for v in cov(s.sid, d, t)]
                                mine = sum(1 for r in rooms_p if r.code in rbp.own[prog] and free(r))
                                if len(terms) > mine:
                                    o = m.NewIntVar(0, len(terms) - mine, "")
                                    m.Add(o >= sum(terms) - mine)
                                    over.append(o)
                            if over or len(load) > shared:
                                m.Add(sum(load) + sum(over) <= shared)

    # ------------------------------------------------------------------ objective (soft preferences)
    if optimise:
        prefer = b.faculty_prefer() if hasattr(b, "faculty_prefer") else {}
        for (sid, d, h), v in x.items():
            s = S[sid]
            w = (cfg.saturday_penalty * s.dur if d == SAT else 0) + (cfg.late_penalty if h + s.dur > NT - 1 else 0)
            w += _DAY_END_COST * past_day_end(s, h, cfg)
            ls = _LAB_START.get((s.prog, s.sem))
            if ls is not None and s.kind == "LAB" and h != ls - cfg.start_hour:
                w += _LAB_START_COST
            pref = prefer.get(s.faculty)
            if pref and cfg.preferred_hours_penalty:   # hours taught outside the faculty member's preferred hours
                w += cfg.preferred_hours_penalty * sum(1 for k in range(s.dur) if (d, h + k) not in pref)
            if w:
                obj.append(w * v)
        divs = defaultdict(list)
        for u in all_units:
            divs[(u[0], u[1])].append(u)
        for units in divs.values():
            for d in range(ND):
                ys = []
                for t in range(NT):
                    terms = list({id(v): v for u in units for v in occ[u, d, t]}.values())
                    if terms:
                        ys.append((t, exact_or(terms)))
                if len(ys) < 2:
                    continue
                first, last = m.NewIntVar(0, NT - 1, ""), m.NewIntVar(0, NT - 1, "")
                for t, y in ys:
                    m.Add(first <= t).OnlyEnforceIf(y)
                    m.Add(last >= t).OnlyEnforceIf(y)
                idle = m.NewIntVar(0, NT, "")
                m.Add(idle >= last - first + 1 - sum(y for _, y in ys) - 1)
                obj.append(cfg.idle_penalty * idle)
        # re-solve: stay close to the previous timetable
        for sid, pos in prev.items():
            if sid in locked or sid >= len(S):
                continue
            v = x.get((sid,) + tuple(pos))
            if v is not None and cfg.stability_penalty:
                obj.append(cfg.stability_penalty * (1 - v))
        m.Minimize(sum(obj))
    start = {**(hints or {}), **prev}
    for sid, pos in start.items():
        for (dh, v) in by_s.get(sid, []):
            m.AddHint(v, dh == tuple(pos))
    hint_complete = False
    if start and len(start) >= 0.9 * len(S):
        # The solver ignores partial hints, so complete this one: pin every hinted session to its old slot, let
        # propagation fill in all helper variables, then hint the full assignment.
        lits = [x[(sid,) + tuple(pos)] for sid, pos in start.items() if (sid,) + tuple(pos) in x]
        m.AddAssumptions(lits)
        probe = cp_model.CpSolver()
        probe.parameters.max_time_in_seconds = 20.0
        probe.parameters.num_workers = 2    # sessions are pinned, so this only settles the helper variables
        pst = probe.Solve(m)
        m.ClearAssumptions()
        if pst in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            m.ClearHints()
            for i in range(len(m.Proto().variables)):
                v = m.GetIntVarFromProtoIndex(i)
                m.AddHint(v, probe.Value(v))
            hint_complete = True

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit or cfg.solver_time_limit)
    solver.parameters.num_workers = cfg.solver_workers or max(os.cpu_count() or 1, 1)
    solver.parameters.log_search_progress = log
    if optimise and gap:
        solver.parameters.relative_gap_limit = float(gap)
    if not optimise:
        solver.parameters.stop_after_first_solution = True
    if control:
        control.attach(solver)
    cb = Progress(progress, optimise, time_offset)
    stop_evt, reason = threading.Event(), []
    wd = None
    if first_solution_timeout or stall_seconds:
        wd = threading.Thread(target=_watchdog, args=(solver, cb, stop_evt, first_solution_timeout, stall_seconds, reason),
                              daemon=True)
        wd.start()
    t0 = time.time()
    try:
        st = solver.Solve(m, cb)
    finally:
        stop_evt.set()
    status = solver.StatusName(st)
    info = {"status": status, "seconds": round(time.time() - t0, 1), "vars": len(x), "elig": elig,
            "cancelled": bool(control and control.cancelled), "stop_reason": reason[0] if reason else None,
            "hint_complete": hint_complete}
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return status, None, info
    place = {sid: (d, h) for (sid, d, h), v in x.items() if solver.Value(v)}
    if optimise:
        info.update(objective=solver.ObjectiveValue(), bound=solver.BestObjectiveBound())
    if prev:
        info["moved_from_previous"] = sum(1 for sid, p in prev.items() if sid in place and place[sid] != tuple(p))
    return status, place, info
