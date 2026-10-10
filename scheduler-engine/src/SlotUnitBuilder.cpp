#include "SlotUnitBuilder.hpp"

namespace cttgs {

std::vector<SlotUnit> buildSlotUnits(const nlohmann::json& subjectsJson) {
    std::vector<SlotUnit> units;

    for (const auto& s : subjectsJson) {
        std::string subjectId = s.value("id", "");
        int year = s.value("year", 0);
        int semester = s.value("semester", 0);
        int theoryCredits = s.value("theoryCredits", 0);
        bool hasLab = s.value("hasLab", false);
        int labSessionsPerWeek = s.value("labSessionsPerWeek", 0);
        bool isElective = s.value("isElective", false);
        // Node sends electiveGroup: null for non-electives; .value() throws on null.
        std::string electiveGroup;
        if (s.contains("electiveGroup") && s["electiveGroup"].is_string()) {
            electiveGroup = s["electiveGroup"].get<std::string>();
        }

        std::vector<std::string> facultyOptions;
        if (s.contains("assignedFaculty")) {
            for (const auto& f : s["assignedFaculty"]) {
                facultyOptions.push_back(f.get<std::string>());
            }
        }

        // Theory: 1 credit = 1 lecture hour/week
        for (int i = 0; i < theoryCredits; i++) {
            SlotUnit u;
            u.subjectId = subjectId;
            u.year = year;
            u.semester = semester;
            u.type = "lecture";
            u.duration = 1;
            u.facultyOptions = facultyOptions;
            u.isElective = isElective;
            u.electiveGroup = electiveGroup;
            u.occurrence = i;
            units.push_back(u);
        }

        // Lab: each session = 2 hours = 1 credit
        if (hasLab) {
            for (int i = 0; i < labSessionsPerWeek; i++) {
                SlotUnit u;
                u.subjectId = subjectId;
                u.year = year;
                u.semester = semester;
                u.type = "lab";
                u.duration = 2;
                u.facultyOptions = facultyOptions;
                u.isElective = isElective;
                u.electiveGroup = electiveGroup;
                u.occurrence = i;
                units.push_back(u);
            }
        }
    }

    return units;
}

} // namespace cttgs
