#pragma once
#include <string>
#include <vector>
#include <optional>

namespace cttgs {

// One weekly recurring unit of teaching time still to be placed on the grid.
// theoryCredits -> N units with duration=1 ("lecture")
// labSessionsPerWeek -> N units with duration=2 ("lab")  (2hr lab = 1 credit)
struct SlotUnit {
    std::string subjectId;
    int year;
    int semester;
    std::string type;              // "lecture" | "lab"
    int duration;                  // 1 or 2 (hours / grid slots)
    std::vector<std::string> facultyOptions; // usually one assigned faculty
    bool isElective = false;
    std::string electiveGroup;     // empty if not elective
    int occurrence = 0;            // k-th lecture/lab of this subject (for elective slot sharing)
};

struct FacultyAvailability {
    std::string id;
    int maxLecturesPerDay = 4;
    // free[day][slot] -> true if this faculty CAN be scheduled then
    std::vector<std::vector<bool>> free;
};

struct Classroom {
    std::string id;
    std::string type;              // "lecture" | "lab"
    bool canHost2HrBlock = true;
};

// A placed unit: where it ended up on the grid.
struct PlacedSlot {
    int day;
    int slot;
    int durationSlots;
    std::string subjectId;
    std::string facultyId;
    std::string roomId;
};

struct SemesterResult {
    int year;
    int semester;
    std::vector<PlacedSlot> slots;
};

struct GenerationResult {
    bool success = false;
    std::string errorMessage;
    std::vector<SemesterResult> timetables;
};

} // namespace cttgs
