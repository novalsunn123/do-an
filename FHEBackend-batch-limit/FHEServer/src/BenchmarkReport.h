#ifndef FHESERVER_BENCHMARK_REPORT_H
#define FHESERVER_BENCHMARK_REPORT_H

#include <cstdint>
#include <filesystem>
#include <map>
#include <string>
#include <vector>

#include "Profiler.h"

namespace report_format {
std::string jsonEscape(const std::string& value);
std::string csvEscape(const std::string& value);
}  // namespace report_format

namespace benchmark_report {

// Rows in fhe-benchmark.{json,md} are computed from these operations only. They
// do not nest, so their durations can be added without double counting.
bool isLeafOperation(const ProfileEvent& event);

struct OperationStatistics {
    std::size_t count = 0;
    double total_seconds = 0.0;
    double average_seconds = 0.0;
    double minimum_seconds = 0.0;
    double p50_seconds = 0.0;
    double p95_seconds = 0.0;
    double maximum_seconds = 0.0;
};

// Percentiles use the nearest-rank definition, so each one is an observed value.
OperationStatistics computeStatistics(std::vector<double> durations);

struct Input {
    std::string status;
    std::string error_summary;
    std::string commit;
    std::string branch;
    std::map<std::string, std::string> metadata;
    std::map<std::string, std::uint64_t> counters;
    std::vector<ProfileEvent> events;
    std::vector<ResourceSample> resources;
    std::vector<ImageTiming> images;
};

// Writes fhe-benchmark.json, fhe-benchmark.md, fhe-benchmark-images.csv and
// fhe-benchmark-resources.csv. Throws std::runtime_error when a file cannot be written.
void write(const std::filesystem::path& directory, const Input& input);

}  // namespace benchmark_report

#endif
