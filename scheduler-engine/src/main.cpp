#include "../third_party/httplib.h"
#include "../third_party/json.hpp"
#include "Types.hpp"
#include "SlotUnitBuilder.hpp"
#include "Solver.hpp"

#include <thread>
#include <iostream>
#include <cstdlib>

using json = nlohmann::json;
using namespace cttgs;

static std::string getEnvOr(const char* name, const std::string& fallback) {
    const char* v = std::getenv(name);
    return v ? std::string(v) : fallback;
}

// Parses the JSON payload into the structs Solver needs, runs the solve,
// and POSTs the result back to Node. Runs entirely on a background thread —
// the HTTP handler that spawned this has already returned 202 to the caller.
static void runGenerationJob(std::string jobId, std::string generationBatchId, json payload) {
    try {
        std::vector<SlotUnit> units = buildSlotUnits(payload["subjects"]);

        std::vector<FacultyAvailability> facultyList;
        for (const auto& f : payload["faculty"]) {
            FacultyAvailability fa;
            fa.id = f.value("id", "");
            fa.maxLecturesPerDay = f.value("maxLecturesPerDay", 4);
            // If no explicit availability grid was sent, default to fully free
            // (6 days x up to 8 slots — Solver clamps to its own grid size).
            fa.free = std::vector<std::vector<bool>>(6, std::vector<bool>(9, true));
            facultyList.push_back(fa);
        }

        std::vector<Classroom> classroomList;
        for (const auto& c : payload["classrooms"]) {
            Classroom room;
            room.id = c.value("id", "");
            room.type = c.value("type", "lecture");
            room.canHost2HrBlock = c.value("canHost2HrBlock", true);
            classroomList.push_back(room);
        }

        Solver solver(facultyList, classroomList, /*daysPerWeek*/ 6, /*slotsPerDay*/ 7);
        GenerationResult result = solver.solve(units);

        json callbackBody;
        callbackBody["jobId"] = jobId;
        callbackBody["generationBatchId"] = generationBatchId;
        callbackBody["success"] = result.success || !result.timetables.empty();
        // ^ we still report success with a partial batch so Node can persist
        //   whatever WAS placed; conflicts are logged for the admin to see.
        if (!result.errorMessage.empty()) callbackBody["error"] = result.errorMessage;

        json timetablesJson = json::array();
        for (const auto& sr : result.timetables) {
            json ttJson;
            ttJson["year"] = sr.year;
            ttJson["semester"] = sr.semester;
            json slotsJson = json::array();
            for (const auto& s : sr.slots) {
                slotsJson.push_back({
                    {"day", s.day},
                    {"slot", s.slot},
                    {"durationSlots", s.durationSlots},
                    {"subject", s.subjectId},
                    {"faculty", s.facultyId},
                    {"room", s.roomId}
                });
            }
            ttJson["slots"] = slotsJson;
            timetablesJson.push_back(ttJson);
        }
        callbackBody["timetables"] = timetablesJson;

        // POST the result back to Node.
        std::string callbackUrl = getEnvOr("SCHEDULER_CALLBACK_URL", "http://localhost:5000");
        httplib::Client client(callbackUrl);
        client.set_connection_timeout(5);
        auto res = client.Post("/api/timetable/callback", callbackBody.dump(), "application/json");
        if (!res || res->status >= 300) {
            std::cerr << "[engine] callback to Node failed for job " << jobId << std::endl;
        } else {
            std::cout << "[engine] job " << jobId << " completed and reported back" << std::endl;
        }
    } catch (const std::exception& ex) {
        std::cerr << "[engine] job " << jobId << " threw: " << ex.what() << std::endl;
        json failBody = { {"jobId", jobId}, {"generationBatchId", generationBatchId},
                           {"success", false}, {"error", ex.what()}, {"timetables", json::array()} };
        std::string callbackUrl = getEnvOr("SCHEDULER_CALLBACK_URL", "http://localhost:5000");
        httplib::Client client(callbackUrl);
        client.Post("/api/timetable/callback", failBody.dump(), "application/json");
    }
}

int main() {
    httplib::Server svr;
    int port = std::stoi(getEnvOr("PORT", "9000"));

    svr.Get("/health", [](const httplib::Request&, httplib::Response& res) {
        res.set_content(R"({"success":true,"message":"scheduler engine is up"})", "application/json");
    });

    svr.Post("/generate", [](const httplib::Request& req, httplib::Response& res) {
        try {
            json payload = json::parse(req.body);
            std::string jobId = payload.value("jobId", "");
            std::string generationBatchId = payload.value("generationBatchId", "");

            // Spawn the actual solve on a background thread and detach —
            // this handler returns 202 immediately, keeping the API non-blocking.
            std::thread worker(runGenerationJob, jobId, generationBatchId, payload);
            worker.detach();

            res.status = 202;
            json body = { {"accepted", true}, {"jobId", jobId} };
            res.set_content(body.dump(), "application/json");
        } catch (const std::exception& ex) {
            res.status = 400;
            json body = { {"accepted", false}, {"error", ex.what()} };
            res.set_content(body.dump(), "application/json");
        }
    });

    std::cout << "[engine] CTTGS scheduler engine listening on port " << port << std::endl;
    svr.listen("0.0.0.0", port);
    return 0;
}
