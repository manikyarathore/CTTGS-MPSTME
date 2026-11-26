"""Clean the load data and turn every course into schedulable sessions.

Model
-----
* Cohort  = (programme, sem) with `n_div` divisions, each split into `nb` lab batches.
* Unit    = one (cohort, division, batch): the atom of student time. A lecture occupies every
            unit of its division(s); a lab or tutorial occupies one batch.
* Elective options of one basket run in parallel (a student takes one option). An elective
  session marks its basket busy; a busy basket occupies every unit of the cohort. Students of
  another programme merged into an option ("(54 + 44(M))") sit after the host students, so only
  the sections/batches they are really in block their own cohort.
"""
import difflib
import re
from collections import defaultdict
from dataclasses import dataclass, field

from . import ingest as I
from .settings import Inputs, Overrides, Settings, is_hod

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}


@dataclass
class Cohort:
    prog: str
    sem: int
    n_div: int
    nb: int
    size: int
    sheet_div: int = 0        # what the load sheet implies (before overrides)
    sheet_nb: int = 0

    @property
    def cid(self):
        return f"{self.prog} S{self.sem}"

    def units(self):
        return [(self.cid, d, b) for d in range(self.n_div) for b in range(self.nb)]

    def batch_size(self, b):
        """students in lab batch b of a division: 61 in 2 batches -> 31 and 30"""
        base, extra = divmod(self.size, max(self.nb, 1))
        return max(base + (1 if b < extra else 0), 1)

    def div_name(self, d):
        return f"{self.cid} Div {chr(65 + d)}"


@dataclass
class Session:
    sid: int
    course: str
    prog: str
    sem: int
    kind: str                 # TH | LAB | TUT
    dur: int
    faculty: str
    size: int
    pool: str                 # CR or a lab pool
    group_label: str
    units: list = field(default_factory=list)
    keys: list = field(default_factory=list)
    chunks: list = field(default_factory=list)
    spread_key: tuple = None
    order_key: tuple = None
    home_div: tuple = None
    restrict: str = ""
    elective: str = ""
    tba: bool = False
    source: str = ""
    skey: str = ""            # stable identity across rebuilds (locks, history, re-solve)

    @property
    def course_key(self):
        return f"{self.prog}|{self.sem}|{self.course}"

    def to_dict(self):
        return {"sid": self.sid, "course": self.course, "prog": self.prog, "sem": self.sem, "kind": self.kind,
                "dur": self.dur, "faculty": self.faculty, "size": self.size, "pool": self.pool,
                "group": self.group_label, "elective": self.elective, "tba": self.tba, "source": self.source,
                "divisions": sorted({f"{u[0]} Div {chr(65 + u[1])}" for u in self.units}), "skey": self.skey}


# --------------------------------------------------------------------------- name helpers
def norm_name(s):
    s = s.lower().replace("&", " and ")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"^\s*\d+\s*", " ", s)
    s = re.sub(r"^\s*(de|oe|elective)\s*[- ]*\s*([ivx]+|\d+(,\d+)*)\b", " ", s)
    s = re.sub(r"[^a-z ]", " ", s)
    s = re.sub(r"\bmanaget\b", "management", s)
    return re.sub(r"\s+", " ", s).strip()


def elective_label(course):
    m = re.match(r"\s*(DE|OE|Elective|Department Elective|Open Elective)\s*[- ]*\s*([IVXivx]+|\d+(?:,\d+)*)\b",
                 course)
    if not m:
        return None
    kind = "OE" if m.group(1) in ("OE", "Open Elective") else "DE"
    num = m.group(2).lower()
    if "," in num:
        return f"{kind}-{num}"
    n = ROMAN.get(num) or (int(num) if num.isdigit() else None)
    return f"{kind}-{n}" if n else None


def strip_elective(course):
    return re.sub(r"^\s*(DE|OE|Elective)\s*[- ]*\s*([IVXivx]+|\d+(,\d+)*)\b\s*[-:]?\s*", "", course).strip() or course


def pretty_label(lab):
    if not lab:
        return ""
    k, n = lab.split("-", 1)
    rom = {v: k2.upper() for k2, v in ROMAN.items()}
    base = n.split("#")[0]
    part = ("#" + n.split("#")[1]) if "#" in n else ""
    return f"{k}-{rom.get(int(base), base) if base.isdigit() else base}{part}"


def parse_counts(course, tags=None):
    """'(36 + 43(M) + 13 (MCA))' -> (36, [('MBA Tech', 43), ('MCA', 13)]); '(105)' -> (105, [])"""
    tags = tags or {"M": "MBA Tech", "MCA": "MCA", "CSBS": "CSBS"}
    m = re.search(r"\(([\d\s+()A-Za-z]+)\)\s*$", course)
    if not m or not re.search(r"\d", m.group(1)):
        return None, []
    host, guests = None, []
    for p in (p.strip() for p in m.group(1).split("+")):
        mm = re.match(r"(\d+)\s*(?:\((\w+)\))?", p)
        if not mm:
            continue
        n, tag = int(mm.group(1)), (mm.group(2) or "")
        if not tag:
            host = n
        else:
            guests.append((tags.get(tag, tags.get(tag.upper(), tag)), n))
    return host, guests


def clean_course(course):
    return re.sub(r"\s*\([\d\s+()A-Za-z]*\d[\d\s+()A-Za-z]*\)\s*$", "", course).strip()


def lab_pool(course):
    n = course.lower()
    if "physics" in n:
        return "physics"
    if "chemistry" in n:
        return "chemistry"
    if "graphics" in n or "drawing" in n:
        return "drawing"
    if "manufacturing" in n:
        return "mech"
    if any(k in n for k in ["electrical", "electronics", "digital logic", "hardware", "microprocessor"]):
        return "extc"
    return "computer"


def fac_key(name):
    s = re.sub(r"\b(dr|prof|mr|ms|mrs)\b\.?", " ", name.lower())
    return [t for t in re.sub(r"[^a-z ]", " ", s).split() if len(t) > 1]


def same_person(a, b):
    ka, kb = fac_key(a), fac_key(b)
    return bool(ka and kb and (set(ka) <= set(kb) or set(kb) <= set(ka)) and ka[0] == kb[0])


def canon_faculty(name, known):
    for kn in known:
        if same_person(name, kn):
            return kn
    return name


# --------------------------------------------------------------------------- builder
class Builder:
    def __init__(self, inputs: Inputs, cfg: Settings = None, overrides: Overrides = None):
        self.cfg = cfg or Settings()
        self.ov = overrides or Overrides()
        self.report = []
        if not inputs.rooms or not inputs.labs or not inputs.loads:
            missing = [k for k, v in (("rooms", inputs.rooms), ("labs", inputs.labs), ("load", inputs.loads)) if not v]
            raise ValueError(f"missing input file(s): {', '.join(missing)}")
        self.rooms = I.read_classrooms(inputs.rooms, self.cfg, self.report)
        self.labs = I.read_labs(inputs.labs, self.cfg, self.report)
        self._apply_room_overrides()
        raw = {}
        for path in (inputs.rooms, inputs.labs):
            for prog, rooms in I.read_room_allocation(path, self.report).items():
                raw.setdefault(prog, []).extend(rooms)
        raw.update({k: list(v) for k, v in self.ov.programme_rooms.items()})
        self.prog_rooms = self._resolve_rooms(raw)
        sheets, self.extra, self.strength = [], {}, {}
        self.sheet_structure = {}
        for p in inputs.loads:
            sh, ex, st = I.read_load_workbook(p, self.report, structure=self.sheet_structure)
            sheets += sh
            self.extra.update(ex)
            self.strength.update(st)
        self.prefer_rows = []
        self.avail_rows = I.read_availability(inputs.availability, self.cfg, self.report, self.prefer_rows) \
            if getattr(inputs, "availability", None) else []
        # "All faculty" rows (e.g. a department meeting): nobody teaches then, so no session goes there
        self.meeting = set()
        for name, day, a, b in [x for x in self.avail_rows if x[0] == I.ALL_FACULTY]:
            if day in self.cfg.days:
                self.meeting |= {(self.cfg.days.index(day), h - self.cfg.start_hour)
                                 for h in range(max(a, self.cfg.start_hour), min(b, self.cfg.end_hour))}
        self.avail_rows = [x for x in self.avail_rows if x[0] != I.ALL_FACULTY]
        if self.meeting:
            self.info("Availability", "No classes for anyone at " + ", ".join(
                f"{self.cfg.days[d]} {t + self.cfg.start_hour}:00" for d, t in sorted(self.meeting)))
        self._unavail = None
        if not sheets:
            raise ValueError("no load-allocation sheet found (needs Course / Programme / Sem. / Div columns)")
        par = self.cfg.sem_parity
        prim = [s for s in sheets if s.parity == par]
        if not prim:
            raise ValueError(f"no load sheet for the {self.cfg.term} term in the uploaded files")
        self.primary_rows, self.secondary_rows = [], []
        self.maxload, self.desig = {}, {}
        for s in prim + [s for s in sheets if s.parity != par]:
            is_p = s.parity == par
            for r in s.rows:
                r.primary = is_p and (r.sem % 2 == par)
                if not is_p:
                    r.faculty = [(canon_faculty(n, list(self.maxload)), t, p) for n, t, p in r.faculty]
                (self.primary_rows if r.primary else self.secondary_rows).append(r)
            for n, v in s.maxload.items():
                cn = canon_faculty(n, list(self.maxload)) if not is_p else n
                self.maxload.setdefault(cn, v)
                self.desig.setdefault(cn, s.desig.get(n, ""))
            for n, v in s.desig.items():                  # a designation without a maximum load still counts
                if v and n not in s.maxload:
                    self.desig.setdefault(canon_faculty(n, list(self.maxload) + list(self.desig)) if not is_p
                                          else n, v)
        for f, o in self.ov.faculty.items():
            if o.get("max_load") is not None:
                self.maxload[f] = int(o["max_load"])
        self.info("Load", f"Term {self.cfg.term}: primary sheet(s) {', '.join(s.name for s in prim)}; "
                          f"{len(self.primary_rows)} course rows")
        self.sessions, self.cohorts = [], {}
        self.chunk_count = 0
        self.basket_units, self.basket_names = {}, {}

    # ----------------------------------------------------------------- utilities
    def warn(self, area, msg):
        self.report.append(("warn", area, msg))

    def info(self, area, msg):
        self.report.append(("info", area, msg))

    @staticmethod
    def hours(r):
        return r.th * max(r.div, 1) + (r.pr + r.tut) * r.batches

    @staticmethod
    def assign_pool(faculty, idx):
        return [[f[0], f[idx]] for f in faculty if f[idx] > 0]

    @staticmethod
    def take(pool, hrs):
        for p in pool:
            if p[1] >= hrs:
                p[1] -= hrs
                return p[0]
        for p in pool:
            if p[1] > 0:
                p[1] -= hrs
                return p[0]
        return None

    def new_sid(self):
        return len(self.sessions)

    def _apply_room_overrides(self):
        for r in self.rooms + self.labs:
            o = self.ov.rooms.get(r.code)
            if o:
                if o.get("cap") is not None:
                    r.cap = int(o["cap"])
                if o.get("enabled") is False:
                    r.enabled = False
        off = [r.code for r in self.rooms + self.labs if not r.enabled]
        if off:
            self.info("Rooms", f"disabled by override: {', '.join(off)}")
        self.rooms = [r for r in self.rooms if r.enabled]
        self.labs = [r for r in self.labs if r.enabled]

    def _resolve_rooms(self, raw):
        """room texts -> room codes. A programme with a list may use its own rooms and the shared ones
        (rooms nobody owns); a programme without a list uses only shared rooms."""
        by_code = {r.code: r.code for r in self.rooms + self.labs}
        by_name = {r.name.strip().upper(): r.code for r in self.rooms + self.labs}
        out = {}
        for prog, rooms in raw.items():
            codes = []
            for x in rooms:
                c = by_code.get(I.norm_code(x)) or by_code.get(x.strip().upper()) or by_name.get(x.strip().upper())
                if c is None:
                    sug = difflib.get_close_matches(I.norm_code(x), list(by_code), n=1, cutoff=0.6)
                    self.warn("Rooms", f"{prog}: room '{x}' is not in the classroom or lab list"
                                       + (f" — did you mean '{sug[0]}'?" if sug else "") + "; ignored")
                elif c not in codes:
                    codes.append(c)
            if codes:
                out[prog] = codes
        if out:
            owned = {c for v in out.values() for c in v}
            shared = [r.code for r in self.rooms + self.labs if r.code not in owned]
            for prog, codes in out.items():
                n_cr = sum(1 for r in self.rooms if r.code in codes)
                self.info("Rooms", f"{prog} owns {n_cr} classroom(s) and {len(codes) - n_cr} lab(s): {', '.join(codes)}")
            self.info("Rooms", f"{len(shared)} rooms are shared (owned by no programme): any programme may use them")
        return out

    def room_owners(self):
        """{room code: {programmes}} for owned rooms"""
        out = defaultdict(set)
        for p, codes in self.prog_rooms.items():
            for c in codes:
                out[c].add(p)
        return out

    def _course_override(self, prog, sem, course, faculty):
        o = self.ov.courses.get(f"{prog}|{sem}|{course}")
        if o and "faculty" in o:
            return [(str(n), int(t), int(p)) for n, t, p in o["faculty"]]
        return faculty

    # ----------------------------------------------------------------- cohorts
    def build_cohorts(self, rows):
        by = defaultdict(list)
        for r in rows:
            by[(r.programme, r.sem)].append(r)
        for (prog, sem), rs in by.items():
            core = [r for r in rs if not elective_label(r.course) and self.hours(r) > 0]
            base = core or rs
            n_div = max([r.div for r in base if r.div] or [1])
            nb = max([round(r.batches / r.div) for r in base if r.div and r.batches] or [2])
            co = Cohort(prog, sem, n_div, max(nb, 1), self.strength.get((prog, sem), self.cfg.default_division_size),
                        n_div, max(nb, 1))
            o = self.ov.divisions.get(co.cid, {})
            co.n_div = int(o.get("n_div", co.n_div))
            co.nb = int(o.get("nb", co.nb))
            co.size = int(o.get("size", co.size))
            self.cohorts[(prog, sem)] = co

    # ----------------------------------------------------------------- core rows
    def add_core(self, r, course=None, src=None):
        cfg = self.cfg
        co = self.cohorts[(r.programme, r.sem)]
        course = course or clean_course(r.course)
        faculty = self._course_override(co.prog, co.sem, course, r.faculty)
        units = co.units()
        nU = len(units)
        tpool, ppool = self.assign_pool(faculty, 1), self.assign_pool(faculty, 2)
        tba = f"TBA · {course} ({co.cid})"
        # sections/batches follow the cohort when its divisions or batches are overridden
        sd, sb = co.sheet_div or co.n_div, (co.sheet_div or co.n_div) * (co.sheet_nb or co.nb)
        rd = max(r.div, 1)
        S = co.n_div if rd >= sd else max(1, min(co.n_div, round(rd * co.n_div / sd)))
        B = 0
        if r.batches:
            B = co.n_div * co.nb if r.batches >= sb else max(1, round(r.batches * co.n_div * co.nb / sb))
        src = src or f"{r.sheet} r{r.row}"
        rid = (r.sheet, r.row, co.cid, course)
        for k in range(S if r.th else 0):
            divs = list(range(k * co.n_div // S, (k + 1) * co.n_div // S)) or [min(k, co.n_div - 1)]
            us = [u for u in units if u[1] in divs]
            label = co.div_name(divs[0]) if len(divs) == 1 else f"{co.cid} Div " + "+".join(chr(65 + d) for d in divs)
            for _ in range(r.th):
                f = self.take(tpool, 1)
                self.sessions.append(Session(
                    self.new_sid(), course, co.prog, co.sem, "TH", 1, f or tba, co.size * len(divs), "CR", label,
                    units=us, spread_key=(rid, "TH", k), order_key=(rid, "TH", k, f or tba),
                    home_div=(co.cid, divs[0]) if len(divs) == 1 else None, tba=f is None, source=src))
        for kind, per in (("LAB", r.pr), ("TUT", r.tut)):
            if not per or not B:
                continue
            for j in range(B):
                us = units[j * nU // B:(j + 1) * nU // B] or [units[min(j, nU - 1)]]
                label = f"{co.cid} " + ", ".join(f"Div {chr(65 + u[1])}-B{u[2] + 1}" for u in us)
                if kind == "LAB":
                    n = -(-per // cfg.lab_hours)
                    if per % cfg.lab_hours and j == 0:
                        self.warn("Load", f"{src} '{course}': {per} practical hrs not a multiple of "
                                          f"{cfg.lab_hours}, rounded up to {n * cfg.lab_hours}")
                    for _ in range(n):
                        f = self.take(ppool, cfg.lab_hours)
                        self.sessions.append(Session(
                            self.new_sid(), course, co.prog, co.sem, "LAB", cfg.lab_hours, f or tba,
                            sum(co.batch_size(u[2]) for u in us), lab_pool(course), label, units=us,
                            spread_key=(rid, "LAB", j),
                            order_key=(rid, "LAB", j, f or tba), restrict=self.fy(co, course),
                            tba=f is None, source=src))
                else:
                    for _ in range(per):
                        f = self.take(ppool, 1)
                        self.sessions.append(Session(
                            self.new_sid(), course, co.prog, co.sem, "TUT", 1, f or tba,
                            sum(co.batch_size(u[2]) for u in us), "CR",
                            label, units=us, spread_key=(rid, "TUT", j), order_key=(rid, "TUT", j, f or tba),
                            tba=f is None, source=src))

    @staticmethod
    def fy(co, course):
        return "FY" if "physics" in course.lower() and co.sem <= 2 else ""

    # ----------------------------------------------------------------- electives
    def add_basket(self, options, host_key, guests_of):
        cfg = self.cfg
        hco = self.cohorts[host_key[:2]]
        for r in options:
            course = strip_elective(clean_course(r.course))
            faculty = self._course_override(hco.prog, hco.sem, course, r.faculty)
            host_count, _ = parse_counts(r.course, cfg.guest_tags)
            if host_count is None:
                host_count = max(hco.size * hco.n_div // max(len(options), 1), 10)
            segs = [(host_key, host_count)] + guests_of.get((r.sheet, r.row), [])
            total = sum(c for _, c in segs)
            bounds, acc = [], 0
            for key, c in segs:
                bounds.append((key, acc, acc + c))
                acc += c
            S, B = max(r.div, 1), r.batches or 0
            cuts = {total * k / S for k in range(S + 1)}
            if B:
                cuts |= {total * j / B for j in range(B + 1)}
            cuts = sorted(cuts)
            chunk_ids = []
            for a, b in zip(cuts, cuts[1:]):
                chunk_ids.append((a, b, self.chunk_count))
                self.chunk_count += 1

            def keys_for(a, b):
                return [k for k, x, y in bounds if min(b, y) - max(a, x) > 1e-9]

            def chunks_for(a, b):
                return [cid for x, y, cid in chunk_ids if min(b, y) - max(a, x) > 1e-9]

            tpool, ppool = self.assign_pool(faculty, 1), self.assign_pool(faculty, 2)
            tba = f"TBA · {course} ({hco.cid})"
            label_e = pretty_label(host_key[2] if "#" in host_key[2] else elective_label(r.course))
            rid = (r.sheet, r.row, "E", hco.cid)
            src = f"{r.sheet} r{r.row}"
            for k in range(S if r.th else 0):
                a, b = total * k / S, total * (k + 1) / S
                grp = f"{course} sec {k + 1}" if S > 1 else course
                for _ in range(r.th):
                    f = self.take(tpool, 1)
                    self.sessions.append(Session(
                        self.new_sid(), course, hco.prog, hco.sem, "TH", 1, f or tba, max(int(round(b - a)), 1),
                        "CR", f"{grp} [{self.who(keys_for(a, b))}]", keys=keys_for(a, b), chunks=chunks_for(a, b),
                        spread_key=(rid, "TH", k), order_key=(rid, "TH", k, f or tba), elective=label_e,
                        tba=f is None, source=src))
            for kind, per in (("LAB", r.pr), ("TUT", r.tut)):
                if not per or not B:
                    continue
                for j in range(B):
                    a, b = total * j / B, total * (j + 1) / B
                    n = -(-per // cfg.lab_hours) if kind == "LAB" else per
                    for _ in range(n):
                        f = self.take(ppool, cfg.lab_hours if kind == "LAB" else 1)
                        self.sessions.append(Session(
                            self.new_sid(), course, hco.prog, hco.sem, kind, cfg.lab_hours if kind == "LAB" else 1,
                            f or tba, max(int(round(b - a)), 1), lab_pool(course) if kind == "LAB" else "CR",
                            f"{course} {'lab' if kind == 'LAB' else 'tut'} grp {j + 1} [{self.who(keys_for(a, b))}]",
                            keys=keys_for(a, b), chunks=chunks_for(a, b), spread_key=(rid, kind, j),
                            order_key=(rid, kind, j, f or tba), elective=label_e, tba=f is None, source=src,
                            restrict=self.fy(hco, course) if kind == "LAB" else ""))

    @staticmethod
    def who(keys):
        return " + ".join(f"{k[0][1:-1]}" if k[0].startswith("(") else f"{k[0]} S{k[1]}" for k in keys)

    def register_key(self, key):
        co = self.cohorts.get(key[:2])
        if co is None:
            return False
        self.basket_units[key] = co.units()
        self.basket_names[key] = f"{co.cid} {key[2]}"
        return True

    # ----------------------------------------------------------------- curriculum-driven programmes
    def curriculum_rows(self, prog, structure):
        cfg = self.cfg
        cands = [r for r in self.primary_rows + self.secondary_rows if r.programme == prog]
        out_core, out_elec, used = [], [], set()
        sems = sorted(int(s) for s in structure if int(s) % 2 == cfg.sem_parity)
        for sem in sems:
            for name, credits in structure[str(sem)]:
                lab = elective_label(name)
                if lab:
                    num = lab.split("-")[1]
                    opts = [r for r in cands if elective_label(r.course) == f"DE-{num}" and self.hours(r) > 0
                            and not any(k in r.course.lower() for k in cfg.unscheduled_keywords)]
                    opts = [r for r in opts if r.primary] or opts
                    if not opts:
                        th, pr = cfg.hours_from_credits(credits)
                        opts = [I.LoadRow("credit rule", 0, name, prog, sem, th, 1, pr, 0, 2)]
                        self.warn(prog, f"Sem {sem} {name}: no options in any sheet; one TBA slot from credits "
                                        f"({th} Th + {pr} Pr)")
                    new = []
                    for r in opts:
                        new.append(I.LoadRow(r.sheet, r.row, r.course, prog, sem, r.th, r.div or 1, r.pr, r.tut,
                                             r.batches, r.pend_th, r.pend_pr, r.faculty))
                        used.add((r.sheet, r.row))
                    out_elec.append((sem, f"DE-{num}", new))
                    self.info(prog, f"Sem {sem} {name}: options " +
                              "; ".join(f"{clean_course(r.course)} [{r.sheet} r{r.row}]" for r in opts))
                    continue
                key = norm_name(cfg.course_aliases.get(name.lower(), name))
                best = None
                for pref in (lambda r: r.primary and r.sem == sem, lambda r: r.primary, lambda r: True):
                    for r in cands:
                        if not pref(r) or self.hours(r) == 0 or elective_label(r.course):
                            continue
                        rn = norm_name(r.course)
                        if rn == key or (len(key) > 8 and (key in rn or rn in key)) or \
                                difflib.SequenceMatcher(None, rn, key).ratio() >= 0.92:
                            best = r
                            break
                    if best:
                        break
                if best:
                    used.add((best.sheet, best.row))
                    out_core.append(I.LoadRow(best.sheet, best.row, name, prog, sem, best.th, best.div or 1, best.pr,
                                              best.tut, best.batches or 2, best.pend_th, best.pend_pr, best.faculty))
                    if not best.primary or best.sem != sem:
                        self.info(prog, f"Sem {sem} {name}: hours/faculty from {best.sheet} r{best.row} "
                                        f"('{best.course}', sem {best.sem})")
                    continue
                if credits == 0 or any(k in name.lower() for k in cfg.unscheduled_keywords):
                    self.info(prog, f"Sem {sem} {name}: project/0-credit course with no hours: not on the grid")
                    continue
                th, pr = cfg.hours_from_credits(credits)
                out_core.append(I.LoadRow("credit rule", 0, name, prog, sem, th, 1, pr, 0, 2))
                self.warn(prog, f"Sem {sem} {name}: in no load sheet; {credits} credits -> {th} Th + "
                                f"{pr // cfg.lab_hours} lab/batch, faculty TBA")
        for r in cands:
            if r.primary and (r.sheet, r.row) not in used and self.hours(r) > 0:
                self.info(prog, f"{r.sheet} r{r.row} '{r.course}' (sem {r.sem}) is not in the curriculum: dropped")
        return out_core, out_elec

    # ----------------------------------------------------------------- main
    def build(self):
        cfg = self.cfg
        cur_core, cur_elec = [], []
        # a "Course structure" sheet in the load file replaces the built-in curriculum for the semesters it lists
        curricula = {p: dict(st) for p, st in cfg.curricula.items()}
        for prog, sems in self.sheet_structure.items():   # the file's structure is complete for that programme
            curricula[prog] = dict(sems)
            self.info(prog, f"Course structure from the load file: semester(s) {', '.join(sorted(sems, key=int))}")
        for prog, structure in curricula.items():
            c, e = self.curriculum_rows(prog, structure)
            cur_core += c
            cur_elec += [(prog, sem, lab, rows) for sem, lab, rows in e]
        cur_progs = set(curricula)
        others = [r for r in self.primary_rows if r.programme not in cur_progs]
        self.build_cohorts(others + cur_core + [r for *_, rs in cur_elec for r in rs])
        for co in self.cohorts.values():
            self.info("Cohort", f"{co.cid}: {co.n_div} division(s) x {co.nb} lab batches, {co.size} students/division")

        guest_rows = {}
        for r in others:
            if elective_label(r.course) and not r.faculty and r.pend_th == 0 and r.pend_pr == 0 \
                    and not parse_counts(r.course, cfg.guest_tags)[1]:
                guest_rows[(r.sheet, r.row)] = r

        baskets = defaultdict(list)
        for r in others:
            lab = elective_label(r.course)
            if not lab or (r.sheet, r.row) in guest_rows:
                continue
            if self.hours(r) == 0:
                if r.faculty:
                    self.warn("Load", f"{r.sheet} r{r.row} '{r.course}' ({r.programme} S{r.sem}): hours blank/X, "
                                      f"assignment {r.faculty} not scheduled")
                continue
            baskets[(r.programme, r.sem, lab)].append(r)

        split = {}
        for key, rows in list(baskets.items()):
            if "," in key[2]:
                tracks = defaultdict(list)
                for r in rows:
                    tracks[parse_counts(r.course, cfg.guest_tags)[0]].append(r)
                tl = sorted(tracks.values(), key=len, reverse=True)
                n = len(tl[0])
                for i in range(n):
                    split[(key[0], key[1], f"{key[2]}#{i + 1}")] = [t[i] for t in tl if i < len(t)]
                del baskets[key]
                self.info("Elective", f"{key[0]} S{key[1]} {key[2]}: students take {n} options; paired into "
                                      f"{n} parallel slots by student track")
        baskets.update(split)

        guests_of = defaultdict(list)
        for key, rows in baskets.items():
            for r in rows:
                for gprog, cnt in parse_counts(r.course, cfg.guest_tags)[1]:
                    if gprog in cur_progs:
                        self.warn("Elective", f"'{r.course}': {cnt} {gprog} students merged under the old "
                                              f"curriculum; {gprog} follows its course structure now, seats kept")
                        guests_of[(r.sheet, r.row)].append(((f"({gprog} seats)", 0, "-"), cnt))
                        continue
                    nm = norm_name(r.course)
                    match = [g for g in guest_rows.values() if g.programme == gprog and norm_name(g.course) == nm]
                    match.sort(key=lambda g: g.sem != r.sem)
                    if match:
                        g = match[0]
                        gkey = (g.programme, g.sem, elective_label(g.course))
                        guest_rows.pop((g.sheet, g.row))
                    else:
                        gkey = (gprog, r.sem, key[2])
                    guests_of[(r.sheet, r.row)].append((gkey, cnt))
        for g in guest_rows.values():
            self.warn("Elective", f"{g.sheet} r{g.row} '{g.course}' ({g.programme} S{g.sem}): no faculty, nothing "
                                  f"pending, no host row: not scheduled")

        for r in others:
            if elective_label(r.course) or self.hours(r) == 0:
                if not elective_label(r.course) and r.faculty and self.hours(r) == 0:
                    self.warn("Load", f"{r.sheet} r{r.row} '{r.course}': faculty assigned but 0 hours")
                continue
            self.add_core(r)
        for r in cur_core:
            self.add_core(r, course=r.course, src=f"{r.sheet} r{r.row}" if r.row else "credit rule")

        for key, rows in baskets.items():
            self.register_key(key)
            for r in rows:
                for gkey, _ in guests_of.get((r.sheet, r.row), []):
                    if not gkey[0].startswith("(") and gkey not in self.basket_units and not self.register_key(gkey):
                        self.warn("Elective", f"guest cohort {gkey[0]} S{gkey[1]} not found")
            self.add_basket(rows, key, {k: [(g, c) for g, c in v if g in self.basket_units or g[0].startswith("(")]
                                        for k, v in guests_of.items()})
        for prog, sem, lab, rows in cur_elec:
            key = (prog, sem, lab)
            self.register_key(key)
            self.add_basket(rows, key, {})
        for s in self.sessions:
            s.keys = [k for k in s.keys if k in self.basket_units]
        seen = defaultdict(int)
        for s in self.sessions:
            base = f"{s.course_key}|{s.kind}|{s.group_label}"
            seen[base] += 1
            s.skey = f"{base}#{seen[base]}"
        self.by_skey = {s.skey: s for s in self.sessions}
        # a placeholder lab (chemistry / drawing missing from the labs file) only matters if a session needs it
        need = {s.pool for s in self.sessions}
        unused = {r.code for r in self.labs if r.style == "placeholder" and r.pool not in need}
        if unused:
            self.labs = [r for r in self.labs if r.code not in unused]
            self.report[:] = [x for x in self.report if not (x[1] == "Labs" and any(f"'{c}'" in x[2] for c in unused))]
        self.check_overrides()
        self.faculty_unavailable()
        self.faculty_prefer()
        nomax = [f for f, d, mx, ex, h in self.load_report() if mx is None]
        if nomax:
            self.warn("Load", f"{len(nomax)} faculty have no maximum load in the sheet, so the extra-load limit "
                              f"cannot be checked for them: {', '.join(nomax[:6])}" + ("…" if len(nomax) > 6 else ""))
        for f, mx, h, allowed in self.overloaded():
            self.report.append(("error", "Load", f"{f} is given {h} hrs/week; max load {mx} + at most "
                                                 f"{self.cfg.max_extra_load} extra = {allowed}. Move {h - allowed} "
                                                 f"hr(s) to someone else."))
        self.info("Sessions", f"{len(self.sessions)} sessions, {sum(s.dur for s in self.sessions)} hrs/week, "
                              f"{sum(s.dur for s in self.sessions if s.tba)} hrs with faculty TBA")
        return self

    # ----------------------------------------------------------------- override sanity
    def unknown_overrides(self):
        """[(section, key, suggestion)] for overrides that match nothing in the data"""
        known = {
            "courses": {s.course_key for s in self.sessions},
            "faculty": {s.faculty for s in self.sessions if not s.tba} | set(self.maxload),
            "divisions": {c.cid for c in self.cohorts.values()},
            "rooms": {r.code for r in self.rooms + self.labs} | {r for r, o in self.ov.rooms.items()
                                                                if o.get("enabled") is False},
            "programme_rooms": {c.prog for c in self.cohorts.values()},
        }
        out = []
        for sec, keys in known.items():
            for k in getattr(self.ov, sec):
                if k not in keys:
                    sug = difflib.get_close_matches(k, list(keys), n=1, cutoff=0.6)
                    out.append((sec, k, sug[0] if sug else None))
        return out

    def check_overrides(self):
        for sec, k, sug in self.unknown_overrides():
            self.warn("Overrides", f"{sec} override '{k}' matches nothing in the data and is ignored"
                                   + (f" — did you mean '{sug}'?" if sug else ""))

    # ----------------------------------------------------------------- derived info
    def extra_hours(self, f):
        return next((v for k, v in self.extra.items() if same_person(k, f)), 0)

    def load_report(self):
        load = defaultdict(int)
        for s in self.sessions:
            if not s.tba:
                load[s.faculty] += s.dur
        return [(f, self.desig.get(f, ""), self.maxload.get(f), self.extra_hours(f), h)
                for f, h in sorted(load.items(), key=lambda x: -x[1])]

    def faculty_unavailable(self):
        """{faculty: {(day_idx, slot_idx)}} from the availability sheet plus per-faculty fixes"""
        if self._unavail is not None:
            return self._unavail
        cfg = self.cfg
        out = defaultdict(set)
        known = sorted({s.faculty for s in self.sessions if not s.tba} | set(self.maxload))
        unknown = set()
        for name, day, a, b in self.avail_rows:
            f = next((k for k in known if k == name), None) or next((k for k in known if same_person(name, k)), None)
            if f is None:
                unknown.add(name)
                continue
            if day in cfg.days:
                for h in range(max(a, cfg.start_hour), min(b, cfg.end_hour)):
                    out[f].add((cfg.days.index(day), h - cfg.start_hour))
        for n in sorted(unknown):
            self.warn("Availability", f"'{n}' in the availability sheet matches no faculty in the load sheet: ignored")
        for f, o in self.ov.faculty.items():
            if o.get("unavailable") is not None:      # a fix made in the app replaces the sheet for that person
                out.pop(f, None)
            for day, hour in o.get("unavailable") or []:
                if day in cfg.days and cfg.start_hour <= int(hour) < cfg.end_hour:
                    out[f].add((cfg.days.index(day), int(hour) - cfg.start_hour))
        # heads of department are kept free on one day of the week (default Wednesday)
        if cfg.hod_free_day in cfg.days:
            d = cfg.days.index(cfg.hod_free_day)
            hods = [f for f in known if is_hod(getattr(self.ov, "hod", {}) or {}, f, self.desig.get(f, ""))]
            for f in hods:
                out[f] |= {(d, t) for t in range(cfg.slots)}
            if hods:
                self.info("HOD", f"No classes on {cfg.hod_free_day} for {len(hods)} HOD(s): {', '.join(hods)}")
        for f in known:                                    # everyone is in the meeting
            if self.meeting:
                out[f] |= self.meeting
        self._unavail = {f: v for f, v in out.items() if v}
        return self._unavail

    def faculty_prefer(self):
        """{faculty: {(day_idx, slot_idx)}} hours a faculty member would like to teach in (a soft wish)"""
        if getattr(self, "_prefer", None) is not None:
            return self._prefer
        cfg, out = self.cfg, defaultdict(set)
        known = sorted({s.faculty for s in self.sessions if not s.tba} | set(self.maxload))
        for name, day, a, b in self.prefer_rows:
            f = next((k for k in known if k == name), None) or next((k for k in known if same_person(name, k)), None)
            if f is None:
                self.warn("Availability", f"'{name}' (preferred hours) matches no faculty in the load sheet: ignored")
                continue
            if day in cfg.days:
                out[f] |= {(cfg.days.index(day), h - cfg.start_hour)
                           for h in range(max(a, cfg.start_hour), min(b, cfg.end_hour))}
        self._prefer = dict(out)
        return self._prefer

    def overloaded(self):
        """faculty given more than max load + the allowed extra: [(faculty, max_load, assigned, allowed)]"""
        cap = self.cfg.max_extra_load
        return [(f, mx, h, mx + cap) for f, d, mx, ex, h in self.load_report() if mx is not None and h > mx + cap]


def build(inputs, cfg=None, overrides=None):
    return Builder(inputs, cfg, overrides).build()
