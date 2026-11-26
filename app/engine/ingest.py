"""Read the uploaded workbooks. Layouts are found by their header text, not fixed cells,
so another college's files in the same style work too."""
import re
from dataclasses import dataclass, field

import openpyxl


# =========================================================================== file kind detection
def _cells(ws, max_rows=12, max_cols=40):
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_rows), max_col=max_cols):
        for c in row:
            if isinstance(c.value, str):
                yield c.row, c.column, c.value.strip().lower()


def detect_kind(path):
    """-> 'rooms' | 'labs' | 'load' | 'availability' | None"""
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception:
        return None
    score = {"rooms": 0, "labs": 0, "load": 0, "availability": 0}
    for ws in wb.worksheets:
        txt = {v for _, _, v in _cells(ws)}
        joined = " | ".join(txt)
        if any("room" in t for t in txt) and any("capacity" in t for t in txt):
            score["rooms"] += 2
        if "labs name" in joined or ("lab" in joined and "lab assistant" in joined):
            score["labs"] += 3
        if "course" in txt and "programme" in txt and any(t.startswith("sem") for t in txt):
            score["load"] += 3
        if any("faculty" in t for t in txt) and "day" in txt and (
                any(t in ("from", "to", "hour", "hours") or "unavailable" in t or "not available" in t for t in txt)):
            score["availability"] += 4
    wb.close()
    kind = max(score, key=score.get)
    return kind if score[kind] else None


# =========================================================================== rooms
@dataclass
class Room:
    code: str
    cap: int
    kind: str          # "CR" (classroom incl. tutorial rooms) or "LAB"
    pool: str          # CR | computer | physics | extc | mech | chemistry | drawing | other
    floor: str = ""
    style: str = ""    # STEP / FLAT, or department for labs
    restrict: str = "" # "FY" = first-year only
    name: str = ""
    avail: set = field(default_factory=set)   # {(day_idx, slot_idx)}
    enabled: bool = True


def norm_code(s):
    s = re.sub(r"[\s.]+", ".", str(s).strip()).strip(".")
    return s.upper()


def all_slots(cfg):
    return {(d, t) for d in range(len(cfg.days)) for t in range(cfg.slots)}


def _header_row(ws, must, max_rows=15):
    """first row containing all header words in `must`; returns (row, {header_lower: col})"""
    for r in range(1, min(ws.max_row, max_rows) + 1):
        hdr = {}
        for c in range(1, min(ws.max_column, 300) + 1):
            v = ws.cell(r, c).value
            if isinstance(v, str) and v.strip():
                hdr.setdefault(re.sub(r"\s+", " ", v.strip().lower()), c)
        if all(any(m in h for h in hdr) for m in must):
            return r, hdr
    return None, {}


def _col(hdr, *keys):
    for k in keys:
        for h, c in hdr.items():
            if k in h:
                return c
    return None


def read_classrooms(path, cfg, report):
    wb = openpyxl.load_workbook(path, data_only=True)
    rooms = []
    for ws in wb.worksheets:
        r0, hdr = _header_row(ws, ["room", "capacity"])
        if not r0:
            continue
        c_code, c_cap = _col(hdr, "room"), _col(hdr, "capacity")
        c_type, c_floor = _col(hdr, "type"), _col(hdr, "floor")
        for r in range(r0 + 1, ws.max_row + 1):
            code, cap = ws.cell(r, c_code).value, ws.cell(r, c_cap).value
            if not code or not isinstance(cap, (int, float)):
                continue
            rooms.append(Room(norm_code(code), int(cap), "CR", "CR",
                              str(ws.cell(r, c_floor).value or "") if c_floor else "",
                              str(ws.cell(r, c_type).value or "") if c_type else "",
                              name=str(code), avail=all_slots(cfg)))
    if not rooms:
        report.append(("warn", "Rooms", "No classrooms found in the rooms file"))
    report.append(("info", "Rooms", f"{len(rooms)} classrooms read (tutorial rooms used as classrooms too)"))
    return rooms


# =========================================================================== room ownership
def read_room_allocation(path, report):
    """optional sheet with Programme and Room columns: rooms (classrooms or labs) a programme owns.
    One room per row, or several separated by commas / new lines. -> {programme: [room text, ...]}"""
    wb = openpyxl.load_workbook(path, data_only=True)
    out = {}
    for ws in wb.worksheets:
        r0, hdr = _header_row(ws, ["programme", "room"], max_rows=6)
        if not r0 or _col(hdr, "capacity"):
            continue
        cp, cr = _col(hdr, "programme"), _col(hdr, "room")
        for r in range(r0 + 1, ws.max_row + 1):
            prog, rooms = ws.cell(r, cp).value, ws.cell(r, cr).value
            if not prog or not rooms:
                continue
            for x in re.split(r"[,;\n]+", str(rooms)):
                if x.strip():
                    out.setdefault(norm_prog(prog), []).append(x.strip())
        report.append(("info", "Rooms", f"Sheet '{ws.title}': rooms owned by {len(out)} programme(s)"))
    return out


# =========================================================================== labs
LAB_POOL_KEYWORDS = [
    ("physics", "physics"), ("chemistry", "chemistry"), ("drawing", "drawing"),
    ("bee", "extc"), ("electr", "extc"), ("embedded", "extc"), ("digital electronics", "extc"),
    ("communication", "extc"), ("microprocessor", "extc"),
    ("robotics", "mech"), ("ar/vr", "mech"), ("pneumatic", "mech"), ("hydraulic", "mech"),
    ("sensor", "mech"), ("automation", "mech"), ("3d printing", "mech"), ("mechanical", "mech"),
    ("computer", "computer"), ("ai lab", "computer"), ("software", "computer"),
]


def lab_pool_of_name(name, default="computer"):
    n = name.lower()
    return next((p for k, p in LAB_POOL_KEYWORDS if k in n), default)


def _tokens(s):
    s = s.lower().replace("comp ", "computer ").replace("comp.", "computer ")
    s = re.split(r"\(", s)[0]
    return re.findall(r"[a-z]+|\d+", s)


def read_labs(path, cfg, report):
    wb_fmt = openpyxl.load_workbook(path)
    wb = openpyxl.load_workbook(path, data_only=True)
    labs = []
    reserved_codes = {norm_code(x) for x in cfg.reserved_lab_codes}
    reserved_names = []
    for ws in wb.worksheets:
        r0, hdr = _header_row(ws, ["labs name", "capacity"])
        if not r0:
            continue
        # one or more tables side by side, each starting at a "Sr. No." column
        starts = sorted(c for c in range(1, ws.max_column + 1)
                        if isinstance(ws.cell(r0, c).value, str) and ws.cell(r0, c).value.strip().lower().startswith("sr"))
        starts = starts or [1]
        bounds = list(zip(starts, starts[1:] + [ws.max_column + 1]))
        for ti, (a, b) in enumerate(bounds):
            sub = {}
            for c in range(a, b):
                v = ws.cell(r0, c).value
                if isinstance(v, str) and v.strip():
                    sub[v.strip().lower()] = c
            c_name, c_cap = _col(sub, "labs name", "lab name"), _col(sub, "capacity")
            if not c_name or not c_cap:
                continue
            c_floor, c_school = _col(sub, "floor"), _col(sub, "school")
            c_dept, c_new = _col(sub, "department"), _col(sub, "new name")
            table_title = str(ws.cell(r0 - 1, a + 1).value or ws.cell(r0 - 1, a).value or "").lower()
            computer_table = "computer" in table_title or c_new is not None
            for r in range(r0 + 1, ws.max_row + 1):
                name, cap = ws.cell(r, c_name).value, ws.cell(r, c_cap).value
                if not name or not isinstance(cap, (int, float)):
                    continue
                name = str(name).strip()
                school = str(ws.cell(r, c_school).value or "").strip() if c_school else ""
                dept = str(ws.cell(r, c_dept).value or "").strip() if c_dept else ""
                new = ws.cell(r, c_new).value if c_new else None
                code = norm_code(new) if new else re.sub(r"\s*\(\s*", " (", re.sub(
                    r"\s*\(old name.*?\)", "", name)).strip().upper()
                pool = "computer" if computer_table and not lab_pool_of_name(name, "") in ("physics", "extc", "mech") \
                    else lab_pool_of_name(name, "other")
                text = f"{school} {dept} {name}".lower()
                reserved = code in reserved_codes or any(
                    re.search(rf"\b{re.escape(k)}\b", text) for k in cfg.reserved_lab_keywords)
                floor = str(ws.cell(r, c_floor).value or "").strip().title() if c_floor else ""
                if reserved:
                    reserved_names.append(name)
                    report.append(("info", "Labs", f"{code} ({name}, {school or dept}) is reserved "
                                                   f"(School of Commerce / placement): never allocated"))
                    continue
                labs.append(Room(code, int(cap), "LAB", pool, floor, dept, name=name, avail=all_slots(cfg)))
    for code, pool in [("CHEMISTRY LAB (placeholder)", "chemistry"), ("DRAWING HALL (placeholder)", "drawing")]:
        if not any(l.pool == pool for l in labs):
            labs.append(Room(code, 60, "LAB", pool, "?", "placeholder", name=code, avail=all_slots(cfg)))
            report.append(("warn", "Labs", f"No {pool} lab in the lab file: placeholder room '{code}' used"))
    _apply_grids(wb_fmt, labs, cfg, report, reserved_names)
    report.append(("info", "Labs", f"{len(labs)} labs usable"))
    return labs


def _fill_rgb(cell):
    f = cell.fill
    if f is None or f.fill_type != "solid":
        return None
    rgb = f.fgColor.rgb
    return rgb if isinstance(rgb, str) else "THEME"


GREEN = {"FF00FF00", "FF92D050", "FF00B050", "FFC6EFCE"}


def _hour_of(label):
    m = re.match(r"\s*(\d+)\s*(?::\d+)?\s*(am|pm)", str(label).strip().lower())
    if not m:
        return None
    h = int(m.group(1)) % 12
    return h + (12 if m.group(2) == "pm" else 0)


def _floor_of_sheet(title):
    m = re.search(r"(\d+)", title)
    names = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eigh"}
    return names.get(int(m.group(1)), "") if m else ""


def _match_lab(title, sheet_title, labs):
    tt = _tokens(title)
    tnum = [x for x in tt if x.isdigit()]
    words = set(x for x in tt if not x.isdigit())
    best = []
    for l in labs:
        lt = _tokens(l.name)
        lnum = [x for x in lt if x.isdigit()]
        lwords = set(x for x in lt if not x.isdigit())
        if lwords and lwords <= words | {"lab"} and lnum == tnum:
            best.append(l)
    if len(best) == 1:
        return best[0]
    fl = _floor_of_sheet(sheet_title)
    cand = [l for l in labs if fl and fl in l.floor.lower() and
            set(x for x in _tokens(l.name) if not x.isdigit()) <= words | {"lab"}]
    return cand[0] if len(cand) == 1 else None


def _apply_grids(wb, labs, cfg, report, reserved_names=()):
    """weekly colour grids: green = free, anything else = blocked. Labs without a grid stay free."""
    for ws in wb.worksheets:
        merged_fill = {}
        for rng in ws.merged_cells.ranges:
            top = ws.cell(rng.min_row, rng.min_col)
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_fill[(r, c)] = _fill_rgb(top)
        for r in range(2, ws.max_row + 1):
            for c0 in range(1, min(ws.max_column, 60) + 1):
                v = ws.cell(r, c0).value
                if not (isinstance(v, str) and v.strip().lower() == "time"):
                    continue
                title = str(ws.cell(r - 1, c0).value or "").strip()
                if not title:
                    continue
                day_cols = {}
                for c in range(c0 + 1, c0 + 1 + len(cfg.days) + 2):
                    dv = str(ws.cell(r, c).value or "").strip().lower()[:3]
                    for di, dn in enumerate(cfg.days):
                        if dv == dn.lower()[:3]:
                            day_cols[di] = c
                lab = _match_lab(title, ws.title, labs)
                if lab is None:
                    words = {x for x in _tokens(title) if not x.isdigit()}
                    if any(words <= {x for x in _tokens(n) if not x.isdigit()} | {"lab", "capacity"}
                           for n in reserved_names):
                        report.append(("info", "Lab grid", f"Grid '{title}' ({ws.title}) belongs to a reserved lab: "
                                                           f"ignored"))
                    else:
                        report.append(("warn", "Lab grid", f"Grid '{title}' ({ws.title}) not matched to a usable lab"))
                    continue
                if re.search(r"\bfy\b.*only", title.lower()):
                    lab.restrict = "FY"
                free = set()
                rr = r + 1
                while rr <= ws.max_row:
                    hour = _hour_of(ws.cell(rr, c0).value or "")
                    if hour is None:
                        break
                    if cfg.start_hour <= hour < cfg.end_hour:
                        for di, cc in day_cols.items():
                            rgb = merged_fill.get((rr, cc), _fill_rgb(ws.cell(rr, cc)))
                            if rgb in GREEN:
                                free.add((di, hour - cfg.start_hour))
                    rr += 1
                lab.avail = free
                report.append(("info", "Lab grid", f"{lab.code}: {len(free)} free hours/week from its colour grid"
                                                   + (" (first-year only)" if lab.restrict else "")))


# =========================================================================== load allocation
@dataclass
class LoadRow:
    sheet: str
    row: int
    course: str
    programme: str
    sem: int
    th: int
    div: int
    pr: int
    tut: int
    batches: int
    pend_th: object = None
    pend_pr: object = None
    faculty: list = field(default_factory=list)   # [(name, T, P)]
    primary: bool = True     # True when the sheet belongs to the term being generated


PROG_MAP = [
    (r"^b ?tech ai$", "B Tech AI"), (r"^mba ai$", "MBA AI"), (r"cseds", "B Tech CSEDS"),
    (r"mxtc", "B Tech MXTC"), (r"mechanical", "B Tech Mech"),
    (r"bti \(ds\)", "BTI (DS)"), (r"^bti$|intg", "BTI"),
    (r"csbs", "CSBS"), (r"mba", "MBA Tech"), (r"^mca$", "MCA"), (r"^b\.? ?tech\.?$", "B Tech"),
]


def norm_prog(p):
    raw = re.sub(r"\s+", " ", str(p or "")).strip()
    low = raw.lower()
    for pat, name in PROG_MAP:
        if re.search(pat, low):
            return name
    return raw or "?"


def _num(v):
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def clean_fac(n):
    n = re.sub(r"\s+", " ", str(n)).strip()
    return n.replace("Ptof.", "Prof.")


@dataclass
class LoadSheet:
    name: str
    rows: list
    maxload: dict
    desig: dict
    parity: int          # 1 odd, 0 even
    meta: dict = field(default_factory=dict)   # layout (columns/rows) for tools that edit the sheet


def read_load_workbook(path, report, file_label="", structure=None):
    """-> (load sheets, {faculty: extra hours offered}, {(programme, sem): students per division}).
    structure (dict, optional) is filled from a "Course structure" sheet: {programme: {"4": [[course, credits]]}}"""
    wb = openpyxl.load_workbook(path, data_only=True)
    sheets, extra, strength = [], {}, {}
    for ws in wb.worksheets:
        r0, hdr = _header_row(ws, ["course", "programme", "sem", "div"], max_rows=8)
        if r0:
            sh = _read_load_sheet(ws, r0, report)
            if sh and sh.rows:
                sheets.append(sh)
            continue
        # optional "course structure" sheet: Programme | Sem | Course | Credits (this year's syllabus)
        r3, h3 = _header_row(ws, ["programme", "sem", "course", "credit"], max_rows=5)
        if r3:
            cp, cs, cc, cr = _col(h3, "programme"), _col(h3, "sem"), _col(h3, "course"), _col(h3, "credit")
            n = 0
            for r in range(r3 + 1, ws.max_row + 1):
                p, sem, course, cred = (ws.cell(r, c).value for c in (cp, cs, cc, cr))
                sem = _num(sem)
                if p and sem and isinstance(course, str) and course.strip():
                    if structure is not None:
                        structure.setdefault(norm_prog(p), {}).setdefault(str(sem), []).append(
                            [re.sub(r"\s+", " ", course.strip()), _num(cred) or 0])
                    n += 1
            report.append(("info", "Load", f"Sheet '{ws.title}': course structure, {n} courses"))
            continue
        # optional "class strength" sheet: Programme | Sem | Students per division
        r2, h2 = _header_row(ws, ["programme", "sem", "student"], max_rows=5)
        if r2:
            cp, cs, cn = _col(h2, "programme"), _col(h2, "sem"), _col(h2, "student")
            for r in range(r2 + 1, ws.max_row + 1):
                p, sem, n = ws.cell(r, cp).value, _num(ws.cell(r, cs).value), _num(ws.cell(r, cn).value)
                if p and sem and n:
                    strength[(norm_prog(p), sem)] = n
            report.append(("info", "Load", f"Sheet '{ws.title}': students per division for {len(strength)} classes"))
            continue
        # optional "extra hours faculty can take" form (e.g. a Google-form export)
        r1, h1 = _header_row(ws, ["name", "extra hours"], max_rows=3)
        if r1:
            cn, ch = _col(h1, "name"), _col(h1, "extra hours")
            for r in range(r1 + 1, ws.max_row + 1):
                n, h = ws.cell(r, cn).value, ws.cell(r, ch).value
                if n and isinstance(h, (int, float)):
                    extra[str(n).strip()] = int(h)
    return sheets, extra, strength


# =========================================================================== faculty availability
DAY_NAMES = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}


def _clock(v):
    """10 / '10' / '10:00' / '10 am' / '2 pm' / datetime.time -> hour (int) or None"""
    import datetime
    if v is None or v == "":
        return None
    if isinstance(v, datetime.time):
        return v.hour
    if isinstance(v, datetime.datetime):
        return v.hour
    if isinstance(v, (int, float)):
        if 0 < v < 1:                       # Excel time fraction
            return int(round(v * 24))
        return int(v)
    t = str(v).strip().lower()
    m = re.match(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", t)
    if not m:
        return None
    h = int(m.group(1))
    if m.group(3) == "pm" and h < 12:
        h += 12
    if m.group(3) == "am" and h == 12:
        h = 0
    return h


ALL_FACULTY = "*"          # an availability row for "All faculty": a meeting slot nobody teaches in


def read_availability(path, cfg, report, prefer=None):
    """Faculty | Day | From | To [| Type]  -> [(faculty, day, from_hour, to_hour)] of hours the faculty is NOT
    available. Day may be a day name or 'All'; blank From/To means the whole day. Faculty 'All' (or 'All faculty',
    'Everyone') = every faculty member, e.g. a department meeting. Type 'Prefers' marks hours the faculty member
    would like to teach in instead (a wish, not a block); those rows go to `prefer` when it is given."""
    wb = openpyxl.load_workbook(path, data_only=True)
    out = []
    for ws in wb.worksheets:
        r0, hdr = _header_row(ws, ["faculty", "day"], max_rows=6)
        if not r0:
            continue
        cf, cd = _col(hdr, "faculty"), _col(hdr, "day")
        c_from, c_to = _col(hdr, "from", "start"), _col(hdr, "to", "end")
        c_type = _col(hdr, "type")
        for r in range(r0 + 1, ws.max_row + 1):
            name, day = ws.cell(r, cf).value, ws.cell(r, cd).value
            if not name or not day:
                continue
            name = clean_fac(name)
            if name.strip().lower() in ("all", "all faculty", "everyone", "all faculties", "*"):
                name = ALL_FACULTY
            kind = str(ws.cell(r, c_type).value or "").strip().lower() if c_type else ""
            wish = kind.startswith("prefer")
            d = str(day).strip().lower()
            if d in ("all", "every day", "everyday", "daily", "*"):
                days = list(cfg.days)
            else:
                dn = DAY_NAMES.get(d[:3])
                if dn is None:
                    report.append(("warn", "Availability", f"{ws.title} r{r}: unknown day '{day}' for {name}"))
                    continue
                days = [dn]
            a = _clock(ws.cell(r, c_from).value) if c_from else None
            b = _clock(ws.cell(r, c_to).value) if c_to else None
            a = cfg.start_hour if a is None else a
            b = cfg.end_hour if b is None else b
            if b <= a:
                report.append(("warn", "Availability", f"{ws.title} r{r}: {name} 'to' ({b}:00) is not after "
                                                       f"'from' ({a}:00); row ignored"))
                continue
            for dn in days:
                if wish:
                    if prefer is not None and name != ALL_FACULTY:
                        prefer.append((name, dn, a, b))
                else:
                    out.append((name, dn, a, b))
    report.append(("info", "Availability", f"{len(out)} unavailable periods read for "
                                           f"{len({o[0] for o in out})} faculty"))
    if prefer:
        report.append(("info", "Availability", f"{len(prefer)} preferred periods for "
                                               f"{len({o[0] for o in prefer})} faculty"))
    return out


def _read_load_sheet(ws, r0, report):
    hdr_cells = [(c, re.sub(r"\s+", " ", str(ws.cell(r0, c).value)).strip().lower())
                 for c in range(1, ws.max_column + 1) if isinstance(ws.cell(r0, c).value, str)]
    pos = {}
    for c, h in hdr_cells:
        pos.setdefault(h, []).append(c)

    def first(*keys):
        for k in keys:
            for h, cs in pos.items():
                if h == k or h.startswith(k):
                    return cs[0]
        return None

    c_course, c_prog, c_sem = first("course"), first("programme"), first("sem")
    c_th, c_div = first("th"), first("div")
    c_pr, c_tut, c_nb = first("practical"), first("tutorial"), first("no. of batches", "batches")
    # second "Th" header (if any) = pending theory, next column pending practical
    ths = pos.get("th", [])
    c_pend = ths[1] if len(ths) > 1 else None
    if c_pend is None:
        # even-style sheets put the Pending block one row above
        for c in range(c_nb or 1, (c_nb or 1) + 6):
            if str(ws.cell(r0 - 1, c).value or "").strip().lower().startswith("pending") or \
                    str(ws.cell(r0 + 1, c).value or "").strip().lower().startswith("pending"):
                c_pend = c
                break
    # T/P marker row and faculty columns
    tp_row = None
    for r in range(r0 + 1, r0 + 5):
        vals = [str(ws.cell(r, c).value or "").strip().upper() for c in range(1, ws.max_column + 1)]
        pairs = sum(1 for a, b in zip(vals, vals[1:]) if a == "T" and b == "P")
        if vals.count("T") + vals.count("P") > 6 or pairs >= 1:
            tp_row = r
            break
    if tp_row is None:
        report.append(("warn", "Load", f"Sheet '{ws.title}': no T/P faculty columns found"))
        return None
    fac_cols = {}
    for c in range(1, ws.max_column + 1):
        if str(ws.cell(tp_row, c).value or "").strip().upper() == "T":
            name = None
            for rr in range(r0, tp_row):
                v = ws.cell(rr, c).value
                if isinstance(v, str) and v.strip() and len(v.strip()) > 3 and not re.fullmatch(
                        r"(AP|AS|VF|TA|BSH|EXTC|MGMT|COMP|HOD.*|PROFESSOR|ASSO PROF\.?)", v.strip().upper()):
                    name = v
                    break
            if name and "service request" not in name.lower():
                fac_cols[c] = clean_fac(name)
    desig, maxload = {}, {}
    max_row_idx = None
    for r in range(tp_row + 1, tp_row + 4):
        lab = " ".join(str(ws.cell(r, c).value or "") for c in range(1, 4)).lower()
        if "total load" in lab:
            max_row_idx = r
            break
    for c, n in fac_cols.items():
        for rr in range(r0 + 1, tp_row):
            v = ws.cell(rr, c).value
            if isinstance(v, str) and v.strip():
                desig[n] = v.strip()
        if max_row_idx:
            ml = ws.cell(max_row_idx, c).value
            if isinstance(ml, (int, float)):
                maxload[n] = int(ml)
    rows = []
    for r in range(tp_row + 1, ws.max_row + 1):
        course = ws.cell(r, c_course).value
        if not isinstance(course, str) or not course.strip():
            continue
        if re.search(r"total load|allocated load|color code|division pending", course.lower()):
            continue
        g = lambda c: ws.cell(r, c).value if c else None
        sem, div = _num(g(c_sem)), _num(g(c_div))
        th, pr, tut, nb = (_num(g(c)) for c in (c_th, c_pr, c_tut, c_nb))
        fac = []
        for c, name in fac_cols.items():
            t, p = ws.cell(r, c).value, ws.cell(r, c + 1).value
            t = t if isinstance(t, (int, float)) else 0
            p = p if isinstance(p, (int, float)) else 0
            if t or p:
                fac.append((name, int(t), int(p)))
        lr = LoadRow(ws.title, r, re.sub(r"\s+", " ", course.strip()), norm_prog(g(c_prog)), sem or 0,
                     th or 0, div or 0, pr or 0, tut or 0, nb or 0,
                     g(c_pend) if c_pend else None, g(c_pend + 1) if c_pend else None, fac)
        if sem is None or div is None:
            if fac:
                report.append(("warn", "Load", f"{ws.title} r{r} '{lr.course}' ({g(c_prog)}): no hours/divisions; "
                                               f"assignments {fac} not scheduled"))
            continue
        for bad in (lr.pend_th, lr.pend_pr):
            if isinstance(bad, str) and bad.startswith("#"):
                report.append(("warn", "Load", f"{ws.title} r{r} '{lr.course}' ({lr.programme} S{lr.sem}): "
                                               f"broken formula ({bad.rstrip('!')}) in Pending column"))
                break
        rows.append(lr)
    sems = [r.sem for r in rows if r.sem]
    parity = 1 if sum(s % 2 for s in sems) * 2 >= len(sems) else 0
    report.append(("info", "Load", f"Sheet '{ws.title}': {len(rows)} course rows, {len(fac_cols)} faculty, "
                                   f"{'ODD' if parity else 'EVEN'} semesters"))
    meta = {"r0": r0, "tp_row": tp_row, "max_row": max_row_idx, "fac_cols": {n: c for c, n in fac_cols.items()},
            "cols": {"course": c_course, "prog": c_prog, "sem": c_sem, "th": c_th, "div": c_div, "pr": c_pr,
                     "tut": c_tut, "nb": c_nb, "pend": c_pend}}
    return LoadSheet(ws.title, rows, maxload, desig, parity, meta)
