# MPSTME Timetable Generator

An automatic timetable generator for MPSTME, built backend first. It reads the room, lab and faculty-load spreadsheets, builds a clash-free timetable for every semester in scope, checks it against the scheduling rules, and exports class, lab and faculty timetables as Excel files.

> **Status:** planning. Nothing is built yet. This README is the design document and will be updated as each phase is finished. Items marked **(open)** still need a decision.

---

## 1. Goals

- Generate timetables for all **7 semesters** in scope **(open: which 7, see section 11)** for the **ODD semester 2026-27**.
- Never double-book a faculty member, a student group or a room.
- Follow every scheduling rule in section 4.
- Produce the three outputs from the department notes: **Class TT**, **Lab TT** and **Individual (faculty) TT**.
- Explain clearly when a timetable cannot be built, instead of failing silently.
- Later: a student-facing 3D blueprint app (section 9).

---

## 2. Inputs

| Input | File | What it provides |
|---|---|---|
| Classrooms | `CR_details.xlsx` | 42 rooms (E.CR and E.TR) with capacity (60 to 82), type (STEP or FLAT) and floor (1st to 8th) |
| Labs | `Lab_MPSTME__2026-27_ODD_SEM.xlsx` | About 34 computer labs and centres plus 16 other labs, with capacity and department; per-floor weekly grids; slots reserved for **School of Commerce** that must never be used |
| Faculty load | `Load_allocation_2023-24.xlsx` | Faculty list, maximum load (12 or 16 hours), course assignments as theory (T) and practical (P) hours, divisions and batches per course |
| Course structure | Course structure page (B Tech CSBS, batch 2024-28) | Subject list and credits for each semester |
| Department notes | Handwritten notes | Hours convention: lecture 1 hr, practical 2 hr, tutorial 1 hr; output types |

### Known data problems

- The load file is for **even semesters 2023-24** (semesters 2, 4, 6, 8), while the target is the **ODD semester 2026-27**. **(open: need the odd-semester load file)**
- The "Actual Allocated Load" row in the load sheet has `#REF!` errors.
- Faculty names differ between sheets in the same workbook.
- The load file covers several programmes (B Tech, B Tech Intg, CSBS, MBA Tech, MCA), not only CSBS.
- Some courses are taught by other departments (BSH, EXTC, management) or visiting faculty. Their other timetables are not available.
- The course structure page gives credits, not weekly hours. Hours come from the load file.

---

## 3. Time model

| Setting | Value |
|---|---|
| Lecture slot | 1 hour |
| Lab session | 2 hours (always) |
| Tutorial | 1 hour |
| Earliest start | 8am (nothing before) |
| Working days | **(open)** Monday to Friday or Saturday too |
| Lunch break and last slot | **(open)** |

All values live in one config file, so they can be changed without touching the code.

---

## 4. Scheduling rules

### Hard rules (never broken)

| # | Rule | Source |
|---|---|---|
| R1 | A faculty member never takes 3 theory lectures in a row. 2 lab hours plus 1 theory is allowed. | Given |
| R2 | A class has no more than 5 consecutive hours of lectures, followed by at least 1 hour of break. | Given |
| R3 | Labs are always 2-hour blocks (even number of hours). | Given |
| R4 | Tutorial rooms (E.TR) can be booked for 1 hour. | Given |
| R5 | Every session starts at 8am or later. | Given |
| R6 | No faculty, student group or room is in two places at once. | Basic |
| R7 | Room capacity is at least the group size, and the room type fits the session (classroom, tutorial room, lab). | Basic |
| R8 | School of Commerce lab slots are never used. | Given |
| R9 | A faculty member's assigned hours never exceed their maximum load. | Given |

Interpretation of R1 and R2 is to be confirmed **(open)**.

### Soft preferences (optimised, may bend)

- Fewer gaps in a class's day and in a faculty member's day.
- Each course spread across the week, usually at most 2 lectures a day.
- Each division keeps one home classroom where possible **(open)**.
- Faculty load balanced across days.
- Labs placed in the department's own labs where possible.

---

## 5. Architecture

```
Excel files -> Ingest -> Clean/Validate -> Build sessions -> Solve -> Verify -> Store -> Export
                                                                           \-> Edit / Lock / Re-solve
```

### Tech stack

| Layer | Choice |
|---|---|
| Solver | Python, Google OR-Tools (CP-SAT) |
| API | FastAPI |
| Data handling | pandas, openpyxl |
| Database | PostgreSQL (SQLite in development), SQLAlchemy, Alembic |
| Background jobs | FastAPI background tasks first, Celery with Redis if runs get long |
| Auth | JWT with roles: admin, faculty, student |
| Admin panel | React, Vite, TypeScript, Tailwind |
| Packaging | Docker |
| Tests | pytest |

---

## 6. Pipeline in detail

### Stage 1: Config
Working days, slot length, start time, lunch break and the list of semesters.

### Stage 2: Ingest
- The load file is a wide matrix. Rows are courses and each faculty member has a T/P column pair. It is turned into a flat list of **assignments**: (course, faculty, theory hours, practical hours).
- Room and lab files become lists of rooms with capacity, type, floor and department, plus blocked slots.

### Stage 3: Clean and validate
Produces a problem report. Checks:
- Faculty name mismatches (fuzzy matching, doubtful matches confirmed by a person).
- `#REF!` and blank values.
- Faculty above their maximum load.
- Courses with no faculty.
- Batch sizes larger than any suitable lab.
- Practical hours that are not even.
- Courses in the structure page that do not match the load file.

The pipeline stops here until errors are fixed.

### Stage 4: Build sessions
Each course becomes scheduling units:
- **Theory:** one 1-hour session per weekly hour, per division.
- **Lab:** 2-hour blocks, one per batch.
- **Tutorial:** 1-hour sessions.

Each session carries its student group, faculty, and required room type and capacity.

### Stage 5: Solve (CP-SAT)
Each session gets a day, a start slot and a room. Rules R1 to R9 are constraints. Soft preferences are weighted objectives. All semesters share rooms, labs and many faculty, so they are solved **together**, or in priority order if a single run is too slow.

If the problem is infeasible, the solver relaxes constraint groups one by one to find the cause and reports it, for example "Dr. X has 18 hours but only 15 usable slots".

### Stage 6: Verify
An independent checker re-tests every rule on the finished result and computes statistics: gaps per class, load per day per faculty, and room utilisation. The solver's output is never trusted on its own.

### Stage 7: Store and export
Results are saved as numbered versions. Exports (Excel):
- Class timetable (per semester and division)
- Lab timetable (per lab)
- Faculty timetable (per person)

### Stage 8: Edit and re-solve
Lock the sessions you are happy with, move one session by hand (rules are re-checked immediately), and re-generate only the unlocked rest.

---

## 7. Data model

| Table | Key fields |
|---|---|
| `programme` | name, intake year |
| `semester` | programme, number |
| `division` | semester, name, strength |
| `batch` | division, name, strength |
| `course` | name, semester, type (theory, lab, elective), credits |
| `faculty` | name, department, designation, max load |
| `assignment` | course, faculty, theory hours, practical hours |
| `room` | code, capacity, type (STEP, FLAT, TR, LAB), floor, department |
| `blocked_slot` | room, day, slot, reason (for example School of Commerce) |
| `session` | course, group, faculty, kind, duration |
| `timetable_version` | created at, status, notes |
| `placement` | version, session, day, start slot, room, locked |

---

## 8. API (planned)

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/upload/{kind}` | Upload room, lab, load or structure files |
| GET | `/validation-report` | Data problems found at ingest |
| GET / PUT | `/faculty`, `/rooms`, `/courses`, `/divisions` | View and fix data |
| POST | `/generate` | Start a run (semesters, options) |
| GET | `/jobs/{id}` | Run progress and result |
| GET | `/timetable/class`, `/timetable/lab`, `/timetable/faculty` | Read timetables |
| PATCH | `/placement/{id}` | Move or lock a session |
| GET | `/conflicts` | Rule violations in the current version |
| GET | `/export` | Download Excel files |

---

## 9. Student app (later)

Kept for after the backend works. The idea:

- A **3D virtual building blueprint**: the building appears as glowing white lines on a deep-blue grid.
- Pick a **floor** (others fade and lift away), then pick a **room** from the floor layout.
- Rooms are colour-coded: green is free now, red is in use, grey is blocked.
- A room card shows the current and next class, faculty, capacity, type and the weekly timetable.
- A time slider recolours every room for any time of day. Search jumps to a subject, faculty member or room.
- Extras: notifications, offline cache, calendar export, dark mode.

Planned stack: React with Three.js (React Three Fiber), TypeScript, Tailwind, Framer Motion, packaged for Android and iOS with Capacitor.

The building is generated from a JSON layout file (room positions per floor). That file needs floor plan drawings or a layout editor in the admin panel **(open)**.

---

## 10. Project layout (planned)

```
timetable-generator/
  README.md
  docker-compose.yml
  backend/
    app/
      main.py
      config.py
      db/            models, migrations
      ingest/        excel parsers
      validate/      data checks and report
      sessions/      course to session builder
      solver/        CP-SAT model, rules, objectives
      verify/        independent rule checker
      export/        Excel writers
      api/           routes
    tests/
    data/            input Excel files (not committed)
  admin/             React admin panel
  app/               student app (later)
```

---

## 11. Open questions

1. **Which 7 semesters?** The structure has 8; an ODD term normally has I, III, V and VII. CSBS only or other programmes too?
2. **Odd-semester load file:** the current one is even-semester 2023-24.
3. **Divisions and batch sizes** for each semester.
4. **Time grid:** slot timings, lunch break, last slot, Saturday.
5. **R1:** confirm "never more than 2 theory hours in a row; 2 lab hours plus 1 theory is allowed".
6. **R2:** confirm "no more than 5 consecutive hours, then a 1-hour break".
7. **Electives:** must all options of an elective basket run at the same time?
8. **Home classroom:** should each division keep one fixed classroom?
9. **Lab timing:** fixed start times (for example 9, 11, 1) or any hour?
10. **Outside faculty:** availability for BSH, EXTC, management and visiting faculty.
11. **Floor plans** for the building (for the student app).

---

## 12. Roadmap

- [ ] **Phase 1:** Ingest, clean and validate the real files and produce the problem report.
- [ ] **Phase 2:** Solver with hard rules R1 to R9, tested on one semester.
- [ ] **Phase 3:** All semesters together with shared rooms, labs and faculty.
- [ ] **Phase 4:** Excel exports for class, lab and faculty timetables.
- [ ] **Phase 5:** Conflict report, manual edits, locking and partial re-solve.
- [ ] **Phase 6:** Admin panel.
- [ ] **Phase 7:** Student app.

---

## 13. Testing

- Unit tests for each rule, using tiny hand-made cases that must pass or fail.
- A small synthetic dataset to test the solver end to end.
- The independent verifier is run on every generated timetable.
- Final check against the real 2026-27 data with the coordinator.
