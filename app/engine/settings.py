"""Run settings and data overrides. Plain dataclasses so they serialise to JSON for the DB/API."""
from dataclasses import asdict, dataclass, field, fields

# 2024-28 B Tech CSBS course structure (credits). Used as the course list for CSBS in every batch;
# hours/faculty are filled from the load sheets. Add other programmes here to drive them by curriculum.
CSBS_STRUCTURE = {
    "1": [["Statistics, Probability and Calculus", 4], ["Programming for Problem Solving", 4],
          ["Principles of Electrical Engineering", 3], ["Physics for Computing Science", 3],
          ["Business Communication and Value Science - I", 4], ["Constitution of India", 0]],
    "2": [["Linear Algebra", 4], ["Statistical Methods", 4], ["Python Programming", 1],
          ["Fundamentals of Economics", 2], ["Business Communication and Value Science - II", 4],
          ["Principles of Electronics Engineering", 3], ["Environmental Science", 2]],
    "3": [["Theoretical Computer Science", 3], ["Computer Organization and Architecture", 3],
          ["Object Oriented Programming", 3], ["Computational Statistics", 4],
          ["Data Structures and Algorithms", 4], ["Discrete Mathematics", 3],
          ["Fundamentals of Management", 2], ["Community Service", 0]],
    "4": [["Operating Systems", 3], ["Database Management Systems", 3], ["Computer Networks", 3],
          ["Introduction to Innovation, IP Management and Entrepreneurship", 3],
          ["Technical Communication and Leadership Skills", 4], ["Operations Research", 3]],
    "5": [["Design and Analysis of Algorithms", 3], ["Compiler Design", 3], ["Software Engineering", 3],
          ["Business Strategy", 3], ["Design Thinking", 0],
          ["Services Science & Service Operational Management", 4],
          ["Department Elective-I", 3], ["Department Elective-II", 4]],
    "6": [["Software Design with UML", 4], ["Information Security", 4], ["Artificial Intelligence", 3],
          ["Financial & Cost Accounting", 4], ["Professional Communication and Soft Skills", 3],
          ["Department Elective-III", 3], ["Department Elective-IV", 4]],
    "7": [["Capstone Project", 4], ["Human Computer Interaction", 3], ["Marketing Management", 3],
          ["Financial Management", 3], ["Human Resource Management", 2], ["IT Project Management", 4],
          ["Department Elective-V", 2], ["Department Elective-VI", 3]],
    "8": [["Project", 10]],
}


@dataclass
class Settings:
    term: str = "ODD"                       # ODD -> sem 1,3,5,7,9 ; EVEN -> 2,4,6,8,10
    days: list = field(default_factory=lambda: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"])
    start_hour: int = 8                     # rule 5
    end_hour: int = 18
    lab_hours: int = 2                      # rule 3
    lab_starts: list = field(default_factory=lambda: [8, 10, 12, 14, 16])
    saturday_penalty: int = 60              # Saturday mostly a holiday
    late_penalty: int = 2                   # last slot of the day
    idle_penalty: int = 4                   # idle hour inside a class day beyond one lunch hour
    max_consec_theory_faculty: int = 2      # rule 1
    max_consec_hours_class: int = 5         # rule 2
    max_theory_per_day_per_course: int = 2  # lecture hours of one subject per day per group
    max_labs_per_day_per_course: int = 1
    tutorial_counts_as_theory: bool = True
    default_division_size: int = 60
    reserved_lab_keywords: list = field(default_factory=lambda: ["commerce", "soc", "placement"])
    reserved_lab_codes: list = field(default_factory=lambda: ["E.CC.201", "E.CC.301", "E.CC.701"])
    curricula: dict = field(default_factory=lambda: {"CSBS": CSBS_STRUCTURE})
    course_aliases: dict = field(default_factory=lambda: {
        "human computer interaction": "usability design of software applications"})
    unscheduled_keywords: list = field(default_factory=lambda: ["project", "internship", "community service"])
    guest_tags: dict = field(default_factory=lambda: {"M": "MBA Tech", "MCA": "MCA", "CSBS": "CSBS"})
    other_department_programmes: list = field(default_factory=lambda: [
        "B Tech AI", "MBA AI", "B Tech CSEDS", "B Tech MXTC", "B Tech Mech"])
    max_extra_load: int = 2                 # a faculty member may be given at most this many hours above max load
    faculty_max_hours_per_day: int = 7      # hard cap per faculty per day (0 = no cap)
    faculty_max_day_span: int = 8           # hard: first class start to last class end, per faculty per day (0 = off)
    preferred_hours_penalty: int = 6        # per hour a faculty member teaches outside their preferred hours
    elective_theory_in_labs: bool = True    # elective lectures may use a lab with enough seats when no classroom is free
    lab_extra_seats: int = 0                # a lab batch may be this many students above the lab's seats (0 = exact)
    faculty_idle_penalty: int = 2           # idle hour inside a faculty day beyond one free hour
    faculty_single_class_penalty: int = 6   # coming in for just one hour
    lunch_hours: list = field(default_factory=list)   # e.g. [12, 13]: every class gets >=1 of these free
    hod_free_day: str = "Wed"               # heads of department teach nothing on this day ("" = off)
    stability_penalty: int = 5              # re-solve: cost per session moved away from the previous run
    term_start: str = ""                    # YYYY-MM-DD (Monday of week 1) for calendar export
    term_weeks: int = 15
    diagnose_seconds: int = 20              # per relaxation probe when no timetable exists
    stop_when_no_improvement_s: int = 60    # polish phase ends after this long without a better timetable (0 = off)
    stop_at_gap_pct: int = 2                # ...or when provably within this % of the best possible (0 = off)
    first_solution_timeout: int = 90        # give up on a Mon-Fri-only week after this long and allow Saturday
    saturday_last: bool = True              # try without Saturday first; add it only if the week can't fit
    draft_first: bool = True                # phase 1: any valid timetable fast; phase 2: polish it
    warm_start: bool = True                 # start new generations from the last timetable when data barely changed
    solver_time_limit: int = 600            # upper bound; the early stop usually ends a run well before
    solver_workers: int = 0                 # 0 = all CPU cores

    @property
    def slots(self):
        return self.end_hour - self.start_hour

    @property
    def sem_parity(self):
        return 1 if self.term.upper() == "ODD" else 0

    def hours_from_credits(self, credits):
        """handwritten note: 4/3 cr -> 3 Th + 1 Pr ; 2 cr -> 1 Th + 1 Pr ; 1 cr -> 1 Pr ; returns (Th, Pr hrs)"""
        if credits >= 3:
            return 3, self.lab_hours
        if credits == 2:
            return 1, self.lab_hours
        if credits == 1:
            return 0, self.lab_hours
        return 0, 0

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (d or {}).items() if k in names})

    def validate(self):
        """list of human-readable problems (empty = ok)"""
        e = []
        week = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        defaults = Settings()
        for f in fields(self):
            v, d = getattr(self, f.name), getattr(defaults, f.name)
            if isinstance(d, bool):
                if not isinstance(v, bool):
                    e.append(f"{f.name} must be true/false")
            elif isinstance(d, int) and (not isinstance(v, int) or isinstance(v, bool)):
                e.append(f"{f.name} must be a whole number")
            elif isinstance(d, int) and v < 0:
                e.append(f"{f.name} cannot be negative")
            elif isinstance(d, list) and not isinstance(v, list):
                e.append(f"{f.name} must be a list")
            elif isinstance(d, dict) and not isinstance(v, dict):
                e.append(f"{f.name} must be an object")
            elif isinstance(d, str) and not isinstance(v, str):
                e.append(f"{f.name} must be text")
        if e:
            return e
        if self.term.upper() not in ("ODD", "EVEN"):
            e.append("term must be ODD or EVEN")
        if not self.days or any(d not in week for d in self.days) or len(set(self.days)) != len(self.days):
            e.append(f"days must be a list of distinct day names from {week}")
        if not (0 <= self.start_hour < self.end_hour <= 24):
            e.append("start_hour must be before end_hour, both between 0 and 24")
        if self.lab_hours < 1:
            e.append("lab_hours must be at least 1")
        bad = [h for h in self.lab_starts if not isinstance(h, int) or h < self.start_hour or
               h + self.lab_hours > self.end_hour]
        if not self.lab_starts or bad:
            e.append(f"lab_starts must be clock hours where a {self.lab_hours}-hour lab fits between "
                     f"{self.start_hour}:00 and {self.end_hour}:00" + (f" (bad: {bad})" if bad else ""))
        badl = [h for h in self.lunch_hours if not isinstance(h, int) or not self.start_hour <= h < self.end_hour]
        if badl:
            e.append(f"lunch_hours must be clock hours inside the day (bad: {badl})")
        for k in ("max_consec_theory_faculty", "max_consec_hours_class", "default_division_size",
                  "max_theory_per_day_per_course", "max_labs_per_day_per_course"):
            if getattr(self, k) < 1:
                e.append(f"{k} must be at least 1")
        if self.solver_time_limit < 5:
            e.append("solver_time_limit must be at least 5 seconds")
        if self.hod_free_day and self.hod_free_day not in self.days:
            e.append(f"hod_free_day must be one of {self.days} or empty")
        if self.term_start:
            import datetime
            try:
                datetime.date.fromisoformat(self.term_start)
            except ValueError:
                e.append("term_start must be a date like 2026-07-20")
        for prog, st in self.curricula.items():
            if not isinstance(st, dict) or any(not isinstance(c, list) or any(
                    not (isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], (int, float)))
                    for x in c) for c in st.values()):
                e.append(f"curricula.{prog} must map semester -> [[course, credits], ...]")
        return e


HOD_RE = __import__("re").compile(r"\bho\.?d\b|head of (the )?dep", __import__("re").I)


def is_hod(flags: dict, name: str, designation: str) -> bool:
    """the admin's mark wins; otherwise the load sheet's designation ("HoD", "Head of Department")"""
    return bool(flags[name]) if name in flags else bool(HOD_RE.search(designation or ""))


@dataclass
class Overrides:
    """Manual fixes on top of the uploaded data."""
    divisions: dict = field(default_factory=dict)   # "CSBS S5": {"n_div": 1, "nb": 2, "size": 66}
    rooms: dict = field(default_factory=dict)       # "E.CR.402": {"cap": 80, "enabled": false}
    faculty: dict = field(default_factory=dict)     # "Name": {"max_load": 16, "unavailable": [["Mon", 8], ...]}
    courses: dict = field(default_factory=dict)     # "CSBS|5|Business Strategy": {"faculty": [["Name", 3, 0]]}
    programme_rooms: dict = field(default_factory=dict)   # "CSBS": ["E.CR.402", "E.CL.401"] (replaces the sheet's list)
    hod: dict = field(default_factory=dict)               # "Name": true/false, the admin's HOD marks (else designation)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (d or {}).items() if k in names})


@dataclass
class Inputs:
    rooms: str = None        # classroom workbook path
    labs: str = None         # lab workbook path
    loads: list = field(default_factory=list)   # one or more load-allocation workbook paths
    availability: str = None # optional faculty availability workbook
