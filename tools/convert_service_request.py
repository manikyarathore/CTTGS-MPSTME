"""Convert a department's "Load Distribution and Service Request" sheet (one row per course, faculty names
written in) into the load-allocation workbook the generator reads (one column pair T/P per faculty member).

    python tools/convert_service_request.py SHEET.xlsx OUT.xlsx [--sheet CSBS] [--programme CSBS]
           [--sems IV,VI] [--skip "coursera,design experience,project"]

What it does
  * keeps only the semesters asked for (default: every semester in the sheet)
  * skips courses whose name contains a --skip word (default: Coursera, Design Experience, Project)
  * "X" and "X Lab" rows of the same semester become one course (lectures + lab)
  * lab batches = PRA total / PRA per batch (or 2 when a Batch 2 faculty is named)
  * elective blocks ("Department Elective- III (Choose any one)" + option rows) become DE-III rows; the
    semester's students are shared out between the options and written in brackets, e.g. "(29)"
  * writes three sheets: "Load Allocation", "Class strength" (students per division) and
    "Course structure" (the semester's courses and credits; the generator uses it instead of the built-in
    curriculum for these semesters, so new syllabi work without editing Settings)
  * the "Total load" (maximum load) row is left empty: fill each teacher's maximum load there so the
    "max load + 2" rule can be checked
"""
import argparse
import re
import sys
from collections import OrderedDict, defaultdict

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
TO_ROMAN = {v: k for k, v in ROMAN.items()}


def num(v):
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def sem_of(v):
    if isinstance(v, (int, float)):
        return int(v)
    return ROMAN.get(str(v or "").strip().upper())


def clean(s):
    return re.sub(r"\s+", " ", str(s or "").replace("\xa0", " ")).strip()


def person(s):
    """'Dr.Shubha Puthran' / 'Dr. Shubha Puthran ' -> 'Dr. Shubha Puthran' (one spelling per teacher)"""
    s = clean(s)
    if not s or s.strip(" .-").lower() in ("tba", "tbd", "na", "n/a", "not decided", "to be decided", "to be announced"):
        return ""                         # teacher not decided yet: the course is timetabled with faculty TBA
    s = re.sub(r"^(Dr|Prof|Mr|Ms|Mrs)\.?\s*", lambda m: m.group(1) + ". ", s)
    return re.sub(r"\s+", " ", s).strip()


def header_map(ws):
    for r in range(1, 8):
        cells = {c: clean(ws.cell(r, c).value).lower() for c in range(1, ws.max_column + 1)}
        if any("name of course" in v for v in cells.values()):
            def col(*keys, after=0):
                for c, v in cells.items():
                    if c > after and any(v.startswith(k) for k in keys):
                        return c
                return None
            h = {"row": r, "prog": col("program"), "sem": col("semester"), "div": col("division"),
                 "students": col("no of students", "no. of students"), "course": col("name of course"),
                 "th": col("theory"), "pra": col("pra"), "tut": col("tutorial"), "credits": col("credits"),
                 "batches": col("lab/tut batches", "batches"), "dept": col("department"),
                 "f_th": col("name of faculty \ntheory", "name of faculty theory"),
                 "f_b1": col("name of faculty\nbatch 1", "name of faculty batch 1"),
                 "f_b2": col("name of faculty \nbatch 2", "name of faculty batch 2")}
            for c, v in cells.items():          # faculty columns by their wording
                if "faculty" in v and "theory" in v:
                    h["f_th"] = c
                elif "faculty" in v and "batch 1" in v:
                    h["f_b1"] = c
                elif "faculty" in v and "batch 2" in v:
                    h["f_b2"] = c
            h["pra_total"] = h["pra"] + 1 if h["pra"] else None
            return h
    raise SystemExit("No header row with 'Name of Course' found")


def read(path, sheet, programme, sems, skip):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else next(w for w in wb.worksheets if "instruction" not in w.title.lower())
    h = header_map(ws)
    g = lambda r, k: ws.cell(r, h[k]).value if h.get(k) else None
    courses, students, elective = [], {}, None
    sem = None
    for r in range(h["row"] + 1, ws.max_row + 1):
        name = clean(g(r, "course"))
        if not name:
            continue
        if g(r, "prog"):
            sem = sem_of(g(r, "sem"))
            elective = None
            if num(g(r, "students")):
                students[sem] = num(g(r, "students"))
            m = re.search(r"(department|open)\s*elective\s*[- ]*\s*([IVX]+|\d+)", name, re.I)
            if m:
                elective = ("DE" if m.group(1).lower().startswith("d") else "OE", m.group(2).upper())
                continue
        if sem is None or (sems and sem not in sems):
            continue
        if any(k in name.lower() for k in skip):
            continue
        th, pra, tut = num(g(r, "th")) or 0, num(g(r, "pra")) or 0, num(g(r, "tut")) or 0
        total = num(g(r, "pra_total"))
        b1, b2 = person(g(r, "f_b1")), person(g(r, "f_b2"))
        if elective:
            batches = 1
        elif num(g(r, "batches")):
            batches = num(g(r, "batches"))
        elif pra and total:
            batches = max(total // pra, 1)
        else:
            batches = 2 if b2 else 1
        courses.append({"sem": sem, "name": name, "th": th, "pr": pra, "tut": tut, "batches": batches,
                        "credits": num(g(r, "credits")) or 0, "elective": elective, "row": r,
                        "f_th": person(g(r, "f_th")), "f_b": [b1, b2][:batches] if batches <= 2 else [b1, b2]})
    return merge_labs(courses), students


def merge_labs(courses):
    """'Database Management Systems' + 'Database Management Systems Lab' of one semester -> one course"""
    out, by = [], {}
    for c in courses:
        base = re.sub(r"\s+(lab|laboratory|practical)s?$", "", c["name"], flags=re.I)
        k = (c["sem"], base.lower(), c["elective"])
        if k in by and base != c["name"]:
            t = by[k]
            t["pr"], t["batches"], t["f_b"] = c["pr"], c["batches"], c["f_b"]
            t["credits"] += c["credits"]
            continue
        if base == c["name"] and k in by:
            continue
        c = dict(c, name=base)
        by[k] = c
        out.append(c)
    return out


def write(courses, students, programme, out, hods=()):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Load Allocation"
    # faculty hours: theory to the theory faculty, each lab batch to its own faculty
    load = OrderedDict()
    rows = []
    shares = defaultdict(list)
    for c in courses:
        if c["elective"]:
            shares[(c["sem"], c["elective"])].append(c)
    for (sem, _), opts in shares.items():           # share the semester's students out between the options
        total = students.get(sem)
        if total:
            base, extra = divmod(total, len(opts))
            for i, c in enumerate(opts):
                c["students"] = base + (1 if i < extra else 0)
    for c in courses:
        fac = defaultdict(lambda: [0, 0])
        if c["th"] and c["f_th"]:
            fac[c["f_th"]][0] += c["th"]
        if c["tut"] and c["f_th"]:
            fac[c["f_th"]][1] += c["tut"] * c["batches"]
        for b in range(c["batches"]):
            f = (c["f_b"][b] if b < len(c["f_b"]) else "") or (c["f_b"][0] if c["f_b"] else "")
            if c["pr"] and f:
                fac[f][1] += c["pr"]
        for f in fac:
            load.setdefault(f, None)
        label = c["name"]
        if c["elective"]:
            label = f"{c['elective'][0]}-{c['elective'][1]} {c['name']}" + (f" ({c['students']})" if c.get("students") else "")
        rows.append((c, label, dict(fac)))
    fixed = ["Course", "Programme", "Sem.", "Th", "Div", "Total Th", "Practical", "Tutorial", "No. of Batches",
             "Total Pr/Tut", "Total Load", "Remarks"]
    names = list(load)
    first = len(fixed) + 1
    bold, wrap = Font(bold=True), Alignment(wrap_text=True, vertical="top")
    head = PatternFill("solid", fgColor="DCE6F1")
    ws.cell(1, 1, f"{programme} — load allocation (converted from the department's service request sheet)").font = bold
    for i, t in enumerate(fixed, 1):
        c = ws.cell(2, i, t)
        c.font, c.fill = bold, head
    for k, n in enumerate(names):
        col = first + 2 * k
        ws.cell(2, col, n).font = bold
        ws.cell(2, col).alignment = wrap
        ws.cell(4, col, "T")
        ws.cell(4, col + 1, "P")
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 14
    ws.cell(3, 1, "Designation (optional, e.g. HoD / AP / VF) →")
    for k, n in enumerate(names):
        if any(person(h) == n for h in hods):
            ws.cell(3, first + 2 * k, "HoD")
    ws.cell(5, 1, "Total Load (maximum load per week — fill this)").font = bold
    r = 6
    for c, label, fac in rows:
        vals = [label, programme, c["sem"], c["th"], 1, c["th"], c["pr"], c["tut"], c["batches"],
                c["pr"] * c["batches"] + c["tut"] * c["batches"], c["th"] + c["pr"] * c["batches"] + c["tut"] * c["batches"],
                f"source row {c['row']}"]
        for i, v in enumerate(vals, 1):
            ws.cell(r, i, v)
        for f, (t, p) in fac.items():
            col = first + 2 * names.index(f)
            if t:
                ws.cell(r, col, t)
            if p:
                ws.cell(r, col + 1, p)
        r += 1
    ws.column_dimensions["A"].width = 52
    ws.freeze_panes = "B6"

    cs = wb.create_sheet("Class strength")
    for i, t in enumerate(["Programme", "Sem", "Divisions", "Students per division"], 1):
        cs.cell(1, i, t).font = bold
    for sem in sorted({c["sem"] for c in courses}):
        if students.get(sem):
            cs.append([programme, sem, 1, students[sem]])

    st = wb.create_sheet("Course structure")
    for i, t in enumerate(["Programme", "Sem", "Course", "Credits"], 1):
        st.cell(1, i, t).font = bold
    seen = set()
    for c in courses:
        if c["elective"]:
            key = (c["sem"], c["elective"])
            if key in seen:
                continue
            seen.add(key)
            kind = "Department Elective" if c["elective"][0] == "DE" else "Open Elective"
            st.append([programme, c["sem"], f"{kind}-{c['elective'][1]}", c["credits"]])
        else:
            st.append([programme, c["sem"], c["name"], c["credits"]])
    st.column_dimensions["C"].width = 48
    wb.save(out)
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sheet_file")
    ap.add_argument("out")
    ap.add_argument("--sheet", help="worksheet name (default: the first one that is not instructions)")
    ap.add_argument("--programme", default="CSBS")
    ap.add_argument("--sems", default="", help="e.g. IV,VI (default: all)")
    ap.add_argument("--skip", default="coursera,design experience,project")
    ap.add_argument("--hod", default="", help="head(s) of department, comma separated: marked HoD in the sheet")
    a = ap.parse_args(argv)
    sems = {sem_of(x) for x in a.sems.split(",") if x.strip()}
    skip = [x.strip().lower() for x in a.skip.split(",") if x.strip()]
    courses, students = read(a.sheet_file, a.sheet, a.programme, sems, skip)
    names = write(courses, students, a.programme, a.out, [x for x in a.hod.split(",") if x.strip()])
    for c in courses:
        print(f"  S{c['sem']:<2} {c['name'][:48]:<48} Th {c['th']}  Pr {c['pr']} x {c['batches']}  "
              f"{'elective ' + '-'.join(c['elective']) + ' (' + str(c.get('students')) + ')' if c['elective'] else ''}")
    print(f"{len(courses)} courses, {len(names)} faculty -> {a.out}")


if __name__ == "__main__":
    sys.exit(main())
