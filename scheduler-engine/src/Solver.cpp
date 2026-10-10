#include "Solver.hpp"
#include <algorithm>

namespace cttgs {

Solver::Solver(std::vector<FacultyAvailability> faculty,
               std::vector<Classroom> classrooms,
               int daysPerWeek,
               int slotsPerDay)
    : daysPerWeek_(daysPerWeek),
      slotsPerDay_(slotsPerDay),
      faculty_(std::move(faculty)),
      classrooms_(std::move(classrooms)) {}

std::vector<std::vector<bool>>& Solver::facultyGrid(const std::string& id) {
    auto it = facultyBusy_.find(id);
    if (it == facultyBusy_.end()) {
        facultyBusy_[id] = std::vector<std::vector<bool>>(
            daysPerWeek_, std::vector<bool>(slotsPerDay_ + 1, false));
        return facultyBusy_[id];
    }
    return it->second;
}

std::vector<std::vector<bool>>& Solver::roomGrid(const std::string& id) {
    auto it = roomBusy_.find(id);
    if (it == roomBusy_.end()) {
        roomBusy_[id] = std::vector<std::vector<bool>>(
            daysPerWeek_, std::vector<bool>(slotsPerDay_ + 1, false));
        return roomBusy_[id];
    }
    return it->second;
}

std::vector<std::vector<bool>>& Solver::semesterGrid(int year, int semester) {
    std::string key = std::to_string(year) + ":" + std::to_string(semester);
    auto it = semesterBusy_.find(key);
    if (it == semesterBusy_.end()) {
        semesterBusy_[key] = std::vector<std::vector<bool>>(
            daysPerWeek_, std::vector<bool>(slotsPerDay_ + 1, false));
        return semesterBusy_[key];
    }
    return it->second;
}

bool Solver::rangeFree(const std::vector<std::vector<bool>>& busy, int day, int slot, int duration) const {
    if (slot + duration - 1 > slotsPerDay_) return false; // would run past the day
    for (int d = 0; d < duration; d++) {
        if (busy[day][slot + d]) return false;
    }
    return true;
}

void Solver::markBusy(std::vector<std::vector<bool>>& busy, int day, int slot, int duration, bool value) {
    for (int d = 0; d < duration; d++) {
        busy[day][slot + d] = value;
    }
}

bool Solver::tryPlace(const SlotUnit& unit, PlacedSlot& out, std::vector<std::string>& conflictNotes) {
    if (unit.facultyOptions.empty()) {
        conflictNotes.push_back("Subject " + unit.subjectId + " has no faculty assigned");
        return false;
    }

    // Room candidates: labs must go in "lab" rooms, lectures in "lecture" rooms.
    std::vector<const Classroom*> roomCandidates;
    for (const auto& c : classrooms_) {
        bool typeMatches = (unit.type == "lab") ? (c.type == "lab") : (c.type == "lecture");
        bool durationOk = (unit.duration == 1) || c.canHost2HrBlock;
        if (typeMatches && durationOk) roomCandidates.push_back(&c);
    }
    if (roomCandidates.empty()) {
        conflictNotes.push_back("No suitable room type for subject " + unit.subjectId +
                                 " (" + unit.type + ")");
        return false;
    }

    // Electives in the same group run in parallel: the k-th lecture (or lab) of
    // every subject in the group shares one slot. Key = group|type|k.
    const bool isGroupElective = unit.isElective && !unit.electiveGroup.empty();
    const std::string electiveKey = isGroupElective
        ? unit.electiveGroup + "|" + unit.type + "|" + std::to_string(unit.occurrence)
        : std::string();
    bool electiveLocked = isGroupElective && electiveSlot_.count(electiveKey);

    auto attempt = [&](int day, int slot) -> bool {
        auto& semGrid = semesterGrid(unit.year, unit.semester);
        // A locked elective slot is already reserved for its whole group in
        // this semester, so the semester grid being busy there is expected.
        if (!electiveLocked && !rangeFree(semGrid, day, slot, unit.duration)) return false;

        for (const auto& facId : unit.facultyOptions) {
            auto& facGrid = facultyGrid(facId);
            if (!rangeFree(facGrid, day, slot, unit.duration)) continue;

            for (const auto* room : roomCandidates) {
                auto& roomGridRef = roomGrid(room->id);
                if (!rangeFree(roomGridRef, day, slot, unit.duration)) continue;

                // Found a valid combo — commit it.
                markBusy(semGrid, day, slot, unit.duration, true);
                markBusy(facGrid, day, slot, unit.duration, true);
                markBusy(roomGridRef, day, slot, unit.duration, true);

                out.day = day;
                out.slot = slot;
                out.durationSlots = unit.duration;
                out.subjectId = unit.subjectId;
                out.facultyId = facId;
                out.roomId = room->id;

                if (isGroupElective && !electiveLocked) {
                    electiveSlot_[electiveKey] = { day, slot };
                }
                return true;
            }
        }
        return false;
    };

    if (electiveLocked) {
        auto [day, slot] = electiveSlot_[electiveKey];
        if (attempt(day, slot)) return true;
        conflictNotes.push_back("Elective group " + unit.electiveGroup +
                                 " slot clash for subject " + unit.subjectId);
        return false;
    }

    // First-fit search across the whole week (greedy). Good enough at
    // college scale where slot supply comfortably exceeds demand; a full
    // recursive backtrack-with-undo can be layered in later for tighter
    // constraint sets.
    for (int day = 0; day < daysPerWeek_; day++) {
        for (int slot = 1; slot <= slotsPerDay_; slot++) {
            if (attempt(day, slot)) return true;
        }
    }

    conflictNotes.push_back("Could not place subject " + unit.subjectId + " (" + unit.type + ") — no free slot");
    return false;
}

GenerationResult Solver::solve(std::vector<SlotUnit> units) {
    GenerationResult result;

    // Heuristic ordering: most-constrained-first.
    // - 2hr lab units before 1hr lecture units (harder to fit)
    // - elective units grouped together so the group-lock logic behaves
    std::stable_sort(units.begin(), units.end(), [](const SlotUnit& a, const SlotUnit& b) {
        if (a.duration != b.duration) return a.duration > b.duration;
        if (a.isElective != b.isElective) return a.isElective > b.isElective;
        if (a.electiveGroup != b.electiveGroup) return a.electiveGroup < b.electiveGroup;
        return a.occurrence < b.occurrence;
    });

    std::map<std::string, std::vector<PlacedSlot>> bySemester; // "year:semester" -> slots
    std::vector<std::string> conflicts;

    for (const auto& unit : units) {
        PlacedSlot placed;
        if (tryPlace(unit, placed, conflicts)) {
            std::string key = std::to_string(unit.year) + ":" + std::to_string(unit.semester);
            bySemester[key].push_back(placed);
        }
        // On failure we log the conflict and continue — a partial result is
        // still more useful to the admin than aborting the whole batch.
    }

    result.success = conflicts.empty();
    if (!conflicts.empty()) {
        result.errorMessage = std::to_string(conflicts.size()) + " unit(s) could not be placed";
    }

    for (const auto& [key, slots] : bySemester) {
        auto colonPos = key.find(':');
        SemesterResult sr;
        sr.year = std::stoi(key.substr(0, colonPos));
        sr.semester = std::stoi(key.substr(colonPos + 1));
        sr.slots = slots;
        result.timetables.push_back(sr);
    }

    return result;
}

} // namespace cttgs
