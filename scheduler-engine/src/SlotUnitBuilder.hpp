#pragma once
#include "Types.hpp"
#include "../third_party/json.hpp"

namespace cttgs {

// Converts the raw "subjects" JSON array (from Node) into a flat list of
// SlotUnit objects, applying the credit rule:
//   theoryCredits        -> that many 1-hour "lecture" units
//   labSessionsPerWeek    -> that many 2-hour "lab" units (2hr = 1 credit)
// Subjects with schedulingType != "regular" are already filtered out by
// Node before this ever runs, but we defensively skip them here too.
std::vector<SlotUnit> buildSlotUnits(const nlohmann::json& subjectsJson);

} // namespace cttgs
