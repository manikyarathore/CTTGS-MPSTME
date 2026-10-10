# CTTGS Scheduling Engine (C++)

A small HTTP microservice that receives the combined constraint set (all CSBS
subjects, faculty, classrooms across all 8 semesters) from the Node API,
solves the global timetable in a background thread, and calls back into
Node with the result.

## Dependencies (vendor these — no package manager needed)

This project uses two single-header libraries. Because they're header-only,
just drop the header files into `third_party/`:

1. **cpp-httplib** — `third_party/httplib.h`
   https://github.com/yhirose/cpp-httplib (copy `httplib.h`)
2. **nlohmann/json** — `third_party/json.hpp`
   https://github.com/nlohmann/json (copy `single_include/nlohmann/json.hpp`)

```
scheduler-engine/
├── third_party/
│   ├── httplib.h
│   └── json.hpp
├── src/...
└── CMakeLists.txt
```

## Build

```bash
mkdir build && cd build
cmake ..
cmake --build .
./scheduler_engine        # starts on port 9000
```

## API

- `GET  /health` — liveness check
- `POST /generate` — body: `{ jobId, generationBatchId, subjects[], faculty[], classrooms[] }`
  Returns **immediately** with `202 { accepted: true, jobId }`. The actual
  solve runs on a background thread. When done, this service POSTs the
  result to `SCHEDULER_CALLBACK_URL` (default
  `http://localhost:5000/api/timetable/callback`).

## Design notes

- `SlotUnitBuilder` converts each subject into flat scheduling units using
  the credit rule: `theoryCredits` → that many 1-hour lecture units,
  `labSessionsPerWeek` → that many 2-hour lab units (2hr lab = 1 credit).
- `Solver` runs a backtracking search over a shared Mon–Sat, N-slots/day grid,
  tracking faculty/room/year-semester occupancy globally so no clash is
  possible across the whole department, not just within one semester.
- Elective-group subjects (e.g. `DE-I`) are forced into the same day/slot
  the first time any subject in that group is placed.
