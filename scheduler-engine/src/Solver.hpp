#pragma once
#include "Types.hpp"
#include <map>

namespace cttgs {

class Solver {
public:
    Solver(std::vector<FacultyAvailability> faculty,
           std::vector<Classroom> classrooms,
           int daysPerWeek = 6,
           int slotsPerDay = 7);

    // Places every unit onto the shared grid. Faculty/room/year-semester
    // occupancy is tracked GLOBALLY across all units passed in, so no clash
    // is possible across the whole department in one solve.
    GenerationResult solve(std::vector<SlotUnit> units);

private:
    int daysPerWeek_;
    int slotsPerDay_;
    std::vector<FacultyAvailability> faculty_;
    std::vector<Classroom> classrooms_;

    // occupancy[entityId][day][slot]
    std::map<std::string, std::vector<std::vector<bool>>> facultyBusy_;
    std::map<std::string, std::vector<std::vector<bool>>> roomBusy_;
    // key = "year:semester"
    std::map<std::string, std::vector<std::vector<bool>>> semesterBusy_;
    // key = electiveGroup -> chosen (day, slot)
    std::map<std::string, std::pair<int, int>> electiveSlot_;

    bool tryPlace(const SlotUnit& unit, PlacedSlot& out, std::vector<std::string>& conflictNotes);
    bool rangeFree(const std::vector<std::vector<bool>>& busy, int day, int slot, int duration) const;
    void markBusy(std::vector<std::vector<bool>>& busy, int day, int slot, int duration, bool value);
    std::vector<std::vector<bool>>& facultyGrid(const std::string& id);
    std::vector<std::vector<bool>>& roomGrid(const std::string& id);
    std::vector<std::vector<bool>>& semesterGrid(int year, int semester);
};

} // namespace cttgs
