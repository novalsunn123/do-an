#include "BenchmarkReport.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <thread>
#include <tuple>

#include <unistd.h>

namespace report_format {

std::string jsonEscape(const std::string& value) {
    std::ostringstream escaped;
    for (const unsigned char c : value) {
        switch (c) {
            case '"': escaped << "\\\""; break;
            case '\\': escaped << "\\\\"; break;
            case '\b': escaped << "\\b"; break;
            case '\f': escaped << "\\f"; break;
            case '\n': escaped << "\\n"; break;
            case '\r': escaped << "\\r"; break;
            case '\t': escaped << "\\t"; break;
            default:
                if (c < 0x20) {
                    escaped << "\\u" << std::hex << std::setw(4) << std::setfill('0')
                            << static_cast<int>(c) << std::dec;
                } else {
                    escaped << c;
                }
        }
    }
    return escaped.str();
}

std::string csvEscape(const std::string& value) {
    if (value.find_first_of(",\"\r\n") == std::string::npos) return value;
    std::string escaped = "\"";
    for (const char c : value) {
        escaped += c == '"' ? "\"\"" : std::string(1, c);
    }
    escaped += '"';
    return escaped;
}

}  // namespace report_format

namespace benchmark_report {
namespace {

using report_format::csvEscape;
using report_format::jsonEscape;

const std::vector<std::string>& computeOperationTypes() {
    static const std::vector<std::string> types = {
        "bootstrap", "activation", "plaintext_encode", "rotation_precompute",
        "fast_rotation", "rotation", "eval_mult_plain", "eval_add", "eval_add_many",
        "weight_file_open", "weight_file_read", "weight_text_parse", "weight_binary_read",
    };
    return types;
}

bool isKeyOrContextLoad(const ProfileEvent& event) {
    return event.event_type == "key_load" || event.event_name == "crypto_context_deserialization";
}

bool isCheckpointIo(const ProfileEvent& event) {
    return event.event_type == "checkpoint_io" || event.event_type == "io";
}

bool isComputeOperation(const ProfileEvent& event) {
    const auto& types = computeOperationTypes();
    return std::find(types.begin(), types.end(), event.event_type) != types.end();
}

void requireWritable(const std::ostream& stream, const std::filesystem::path& path) {
    if (!stream) throw std::runtime_error("Cannot write benchmark report: " + path.string());
}

std::string jsonString(const std::string& value) {
    return "\"" + jsonEscape(value) + "\"";
}

std::string jsonStringOrNull(const std::string& value) {
    return value.empty() ? "null" : jsonString(value);
}

template <typename T>
std::string jsonOptional(const std::optional<T>& value) {
    return value ? std::to_string(*value) : "null";
}

std::string readSingleLineFile(const std::string& path) {
    std::ifstream input(path);
    std::string line;
    std::getline(input, line);
    return line;
}

std::string cpuModel() {
    std::ifstream input("/proc/cpuinfo");
    std::string line;
    while (std::getline(input, line)) {
        if (line.rfind("model name", 0) != 0) continue;
        const auto separator = line.find(':');
        return separator == std::string::npos ? "" : line.substr(line.find_first_not_of(' ', separator + 1));
    }
    return "";
}

std::string cpuHasAvx512() {
    std::ifstream input("/proc/cpuinfo");
    std::string line;
    while (std::getline(input, line)) {
        if (line.rfind("flags", 0) == 0) {
            return line.find("avx512f") == std::string::npos ? "false" : "true";
        }
    }
    return "unknown";
}

std::string memoryTotalKb() {
    std::ifstream input("/proc/meminfo");
    std::string name;
    std::string value;
    while (input >> name >> value) {
        if (name == "MemTotal:") return value;
        input.ignore(4096, '\n');
    }
    return "";
}

std::string hostName() {
    char buffer[256] = {};
    return gethostname(buffer, sizeof(buffer) - 1) == 0 ? std::string(buffer) : std::string();
}

std::string environmentValue(const char* name) {
    const char* value = std::getenv(name);
    return value == nullptr ? std::string() : std::string(value);
}

std::map<std::string, std::string> describeHost() {
    return {
        {"hostname", hostName()},
        {"cpu_model", cpuModel()},
        {"cpu_avx512", cpuHasAvx512()},
        {"logical_cpus", std::to_string(std::thread::hardware_concurrency())},
        {"memory_total_kb", memoryTotalKb()},
        {"kernel", readSingleLineFile("/proc/sys/kernel/osrelease")},
    };
}

std::map<std::string, std::string> describeEnvironment() {
    std::map<std::string, std::string> result;
    for (const char* name : {"OMP_NUM_THREADS", "OMP_PROC_BIND", "OMP_PLACES", "OMP_WAIT_POLICY",
                             "FHE_BINARY_WEIGHTS", "FHE_BATCH_MAX_IMAGES", "MALLOC_ARENA_MAX"}) {
        result[name] = environmentValue(name);
    }
    return result;
}

struct Totals {
    double infer_seconds = 0.0;
    bool has_infer = false;
    double key_and_context_seconds = 0.0;
    double checkpoint_io_seconds = 0.0;
    double compute_seconds = 0.0;
    double fhe_circuit_event_seconds = 0.0;
    bool has_circuit = false;
};

Totals computeTotals(const std::vector<ProfileEvent>& events) {
    Totals totals;
    for (const auto& event : events) {
        if (event.event_name == "total_infer_command") {
            totals.infer_seconds = event.duration_seconds;
            totals.has_infer = true;
        } else if (event.event_name == "fhe_circuit") {
            totals.fhe_circuit_event_seconds = event.duration_seconds;
            totals.has_circuit = true;
        }
        if (isKeyOrContextLoad(event)) totals.key_and_context_seconds += event.duration_seconds;
        else if (isCheckpointIo(event)) totals.checkpoint_io_seconds += event.duration_seconds;
        else if (isComputeOperation(event)) totals.compute_seconds += event.duration_seconds;
    }
    return totals;
}

std::map<std::string, OperationStatistics> summarizeLeafOperations(
        const std::vector<ProfileEvent>& events) {
    std::map<std::string, std::vector<double>> durations;
    for (const auto& type : computeOperationTypes()) durations[type];
    for (const auto& event : events) {
        if (isComputeOperation(event)) durations[event.event_type].push_back(event.duration_seconds);
        else if (isKeyOrContextLoad(event)) durations["key_and_context_load"].push_back(event.duration_seconds);
        else if (isCheckpointIo(event)) durations["checkpoint_io"].push_back(event.duration_seconds);
    }
    std::map<std::string, OperationStatistics> result;
    for (auto& [type, values] : durations) result[type] = computeStatistics(std::move(values));
    return result;
}

struct LevelGroup {
    std::size_t count = 0;
    double total_seconds = 0.0;
};

// (event type, event name, slots, level before, level after); -1 means unavailable.
using LevelKey = std::tuple<std::string, std::string, std::int64_t, std::int64_t, std::int64_t>;

std::map<LevelKey, LevelGroup> summarizeLevels(const std::vector<ProfileEvent>& events) {
    std::map<LevelKey, LevelGroup> groups;
    for (const auto& event : events) {
        if (!event.level_before && !event.level_after) continue;
        const LevelKey key{
            event.event_type, event.event_name,
            event.slots ? static_cast<std::int64_t>(*event.slots) : -1,
            event.level_before ? static_cast<std::int64_t>(*event.level_before) : -1,
            event.level_after ? static_cast<std::int64_t>(*event.level_after) : -1};
        auto& group = groups[key];
        ++group.count;
        group.total_seconds += event.duration_seconds;
    }
    return groups;
}

std::uint64_t peakRssKb(const std::vector<ResourceSample>& resources) {
    std::uint64_t peak = 0;
    for (const auto& sample : resources) peak = std::max(peak, sample.peak_rss_kb);
    return peak;
}

std::uint64_t peakSwapKb(const std::vector<ResourceSample>& resources) {
    std::uint64_t peak = 0;
    for (const auto& sample : resources) peak = std::max(peak, sample.swap_kb);
    return peak;
}

double percentOf(double part, double whole) {
    return whole > 0.0 ? 100.0 * part / whole : 0.0;
}

void writeStringMap(std::ostream& output, const std::map<std::string, std::string>& values,
                    const std::string& indent) {
    bool first = true;
    output << "{";
    for (const auto& [key, value] : values) {
        output << (first ? "\n" : ",\n") << indent << "  " << jsonString(key) << ": "
               << jsonStringOrNull(value);
        first = false;
    }
    if (!first) output << "\n" << indent;
    output << "}";
}

void writeJson(const std::filesystem::path& directory, const Input& input, const Totals& totals,
               const std::map<std::string, OperationStatistics>& operations,
               const std::map<LevelKey, LevelGroup>& levels) {
    const auto path = directory / "fhe-benchmark.json";
    std::ofstream output(path);
    requireWritable(output, path);

    const double attributed = totals.key_and_context_seconds + totals.checkpoint_io_seconds +
                              totals.compute_seconds;
    const std::size_t image_count = input.images.size();

    output << std::fixed << std::setprecision(6)
           << "{\n  \"schema_version\": 1,\n"
           << "  \"status\": " << jsonString(input.status) << ",\n"
           << "  \"error_summary\": " << jsonStringOrNull(input.error_summary) << ",\n"
           << "  \"commit\": " << jsonStringOrNull(input.commit) << ",\n"
           << "  \"branch\": " << jsonStringOrNull(input.branch) << ",\n"
           << "  \"host\": ";
    writeStringMap(output, describeHost(), "  ");
    output << ",\n  \"environment\": ";
    writeStringMap(output, describeEnvironment(), "  ");
    output << ",\n  \"run\": ";
    writeStringMap(output, input.metadata, "  ");

    output << ",\n  \"totals\": {\n"
           << "    \"image_count\": " << image_count << ",\n"
           << "    \"total_infer_seconds\": ";
    if (totals.has_infer) output << totals.infer_seconds; else output << "null";
    output << ",\n    \"total_infer_seconds_per_image\": ";
    if (totals.has_infer && image_count) output << totals.infer_seconds / image_count; else output << "null";
    output << ",\n    \"fhe_circuit_event_seconds\": ";
    if (totals.has_circuit) output << totals.fhe_circuit_event_seconds; else output << "null";
    output << ",\n    \"key_and_context_load_seconds\": " << totals.key_and_context_seconds
           << ",\n    \"checkpoint_io_seconds\": " << totals.checkpoint_io_seconds
           << ",\n    \"compute_seconds\": " << totals.compute_seconds
           << ",\n    \"unattributed_seconds\": ";
    if (totals.has_infer) output << totals.infer_seconds - attributed; else output << "null";
    output << "\n  },\n  \"resources\": {\n"
           << "    \"peak_rss_kb\": " << peakRssKb(input.resources) << ",\n"
           << "    \"peak_swap_kb\": " << peakSwapKb(input.resources) << ",\n"
           << "    \"cpu_user_seconds\": ";
    if (input.resources.empty()) output << "null"; else output << input.resources.back().user_cpu_seconds;
    output << ",\n    \"cpu_system_seconds\": ";
    if (input.resources.empty()) output << "null"; else output << input.resources.back().system_cpu_seconds;
    output << ",\n    \"average_cpu_percent\": ";
    if (input.resources.empty() || !totals.has_infer || totals.infer_seconds <= 0.0) {
        output << "null";
    } else {
        output << percentOf(input.resources.back().user_cpu_seconds +
                                input.resources.back().system_cpu_seconds,
                            totals.infer_seconds);
    }
    output << "\n  },\n  \"counters\": {";
    bool first = true;
    for (const auto& [name, value] : input.counters) {
        output << (first ? "\n" : ",\n") << "    " << jsonString(name) << ": " << value;
        first = false;
    }
    if (!first) output << "\n  ";
    output << "},\n  \"operations\": {";
    first = true;
    for (const auto& [type, stats] : operations) {
        output << (first ? "\n" : ",\n") << "    " << jsonString(type) << ": {"
               << "\"count\": " << stats.count
               << ", \"total_seconds\": " << stats.total_seconds
               << ", \"average_seconds\": " << stats.average_seconds
               << ", \"minimum_seconds\": " << stats.minimum_seconds
               << ", \"p50_seconds\": " << stats.p50_seconds
               << ", \"p95_seconds\": " << stats.p95_seconds
               << ", \"maximum_seconds\": " << stats.maximum_seconds
               << ", \"percent_of_total_infer\": "
               << percentOf(stats.total_seconds, totals.infer_seconds)
               << ", \"count_per_image\": ";
        if (image_count) output << static_cast<double>(stats.count) / image_count; else output << "null";
        output << "}";
        first = false;
    }
    if (!first) output << "\n  ";
    output << "},\n  \"level_trace\": [";
    first = true;
    for (const auto& [key, group] : levels) {
        const auto& [type, name, slots, before, after] = key;
        output << (first ? "\n" : ",\n") << "    {\"event_type\": " << jsonString(type)
               << ", \"event_name\": " << jsonString(name) << ", \"slots\": ";
        if (slots >= 0) output << slots; else output << "null";
        output << ", \"level_before\": ";
        if (before >= 0) output << before; else output << "null";
        output << ", \"level_after\": ";
        if (after >= 0) output << after; else output << "null";
        output << ", \"count\": " << group.count
               << ", \"total_seconds\": " << group.total_seconds << "}";
        first = false;
    }
    if (!first) output << "\n  ";
    output << "]\n}\n";
    output.flush();
    requireWritable(output, path);
}

void writeMarkdown(const std::filesystem::path& directory, const Input& input, const Totals& totals,
                   const std::map<std::string, OperationStatistics>& operations,
                   const std::map<LevelKey, LevelGroup>& levels) {
    const auto path = directory / "fhe-benchmark.md";
    std::ofstream output(path);
    requireWritable(output, path);
    const std::size_t image_count = input.images.size();
    const double attributed = totals.key_and_context_seconds + totals.checkpoint_io_seconds +
                              totals.compute_seconds;

    output << std::fixed << std::setprecision(3)
           << "# FHEServer benchmark\n\n"
           << "| Metric | Value |\n|---|---:|\n"
           << "| Status | " << input.status << " |\n"
           << "| Images | " << image_count << " |\n"
           << "| Total inference | " << totals.infer_seconds << " s |\n";
    if (image_count) {
        output << "| Total inference per image | " << totals.infer_seconds / image_count << " s |\n";
    }
    output << "| Key and context loading | " << totals.key_and_context_seconds << " s |\n"
           << "| Ciphertext file I/O | " << totals.checkpoint_io_seconds << " s |\n"
           << "| Homomorphic and weight work | " << totals.compute_seconds << " s |\n"
           << "| Unattributed | " << totals.infer_seconds - attributed << " s |\n"
           << "| Peak RSS | " << peakRssKb(input.resources) << " kB |\n"
           << "| Peak swap | " << peakSwapKb(input.resources) << " kB |\n";
    if (!input.resources.empty() && totals.infer_seconds > 0.0) {
        output << "| Average CPU | "
               << percentOf(input.resources.back().user_cpu_seconds +
                                input.resources.back().system_cpu_seconds,
                            totals.infer_seconds)
               << " % |\n";
    }
    if (!input.error_summary.empty()) output << "\nError: " << input.error_summary << "\n";

    output << "\n## Run configuration\n\n| Key | Value |\n|---|---|\n";
    for (const auto& [key, value] : input.metadata) output << "| " << key << " | " << value << " |\n";
    for (const auto& [key, value] : describeHost()) output << "| host." << key << " | " << value << " |\n";
    for (const auto& [key, value] : describeEnvironment()) {
        output << "| env." << key << " | " << (value.empty() ? "unset" : value) << " |\n";
    }

    std::vector<std::pair<std::string, OperationStatistics>> sorted(operations.begin(), operations.end());
    std::sort(sorted.begin(), sorted.end(), [](const auto& left, const auto& right) {
        return left.second.total_seconds > right.second.total_seconds;
    });
    output << "\n## Time by operation\n\n"
           << "Operations do not overlap. Each row is counted across all images in this process.\n\n"
           << "| Operation | Count | Per image | Total s | % of inference | Avg s | p50 s | p95 s | Max s |\n"
           << "|---|---:|---:|---:|---:|---:|---:|---:|---:|\n";
    for (const auto& [type, stats] : sorted) {
        output << "| " << type << " | " << stats.count << " | ";
        if (image_count) output << static_cast<double>(stats.count) / image_count; else output << "—";
        output << " | " << stats.total_seconds << " | "
               << percentOf(stats.total_seconds, totals.infer_seconds) << " | "
               << stats.average_seconds << " | " << stats.p50_seconds << " | "
               << stats.p95_seconds << " | " << stats.maximum_seconds << " |\n";
    }

    if (!input.counters.empty()) {
        output << "\n## Counters\n\n| Counter | Value |\n|---|---:|\n";
        for (const auto& [name, value] : input.counters) output << "| " << name << " | " << value << " |\n";
    }

    output << "\n## Level trace\n\n"
           << "| Type | Event | Slots | Level before | Level after | Count | Total s |\n"
           << "|---|---|---:|---:|---:|---:|---:|\n";
    for (const auto& [key, group] : levels) {
        const auto& [type, name, slots, before, after] = key;
        output << "| " << type << " | " << name << " | ";
        if (slots >= 0) output << slots; else output << "—";
        output << " | ";
        if (before >= 0) output << before; else output << "—";
        output << " | ";
        if (after >= 0) output << after; else output << "—";
        output << " | " << group.count << " | " << group.total_seconds << " |\n";
    }

    output << "\nPer-image timings: `fhe-benchmark-images.csv`. "
              "Resource samples by stage: `fhe-benchmark-resources.csv`. "
              "Every operation call: `fhe-operation-events.csv`.\n";
    output.flush();
    requireWritable(output, path);
}

void writeImagesCsv(const std::filesystem::path& directory, const std::vector<ImageTiming>& images) {
    const auto path = directory / "fhe-benchmark-images.csv";
    std::ofstream output(path);
    requireWritable(output, path);
    output << "index,input,output,circuit_seconds,layer1_seconds,layer2_seconds,layer3_seconds,final_seconds\n"
           << std::fixed << std::setprecision(6);
    for (const auto& image : images) {
        output << image.index << ',' << csvEscape(image.input) << ',' << csvEscape(image.output) << ','
               << image.layer1_seconds + image.layer2_seconds + image.layer3_seconds + image.final_seconds
               << ',' << image.layer1_seconds << ',' << image.layer2_seconds << ','
               << image.layer3_seconds << ',' << image.final_seconds << '\n';
    }
    output.flush();
    requireWritable(output, path);
}

void writeResourcesCsv(const std::filesystem::path& directory,
                       const std::vector<ResourceSample>& resources) {
    const auto path = directory / "fhe-benchmark-resources.csv";
    std::ofstream output(path);
    requireWritable(output, path);
    output << "label,elapsed_seconds,rss_kb,peak_rss_kb,swap_kb,user_cpu_seconds,system_cpu_seconds,"
              "minor_faults,major_faults,voluntary_context_switches,involuntary_context_switches\n"
           << std::fixed << std::setprecision(6);
    for (const auto& sample : resources) {
        output << csvEscape(sample.label) << ',' << sample.elapsed_seconds << ',' << sample.rss_kb << ','
               << sample.peak_rss_kb << ',' << sample.swap_kb << ',' << sample.user_cpu_seconds << ','
               << sample.system_cpu_seconds << ',' << sample.minor_faults << ','
               << sample.major_faults << ',' << sample.voluntary_context_switches << ','
               << sample.involuntary_context_switches << '\n';
    }
    output.flush();
    requireWritable(output, path);
}

}  // namespace

bool isLeafOperation(const ProfileEvent& event) {
    return isKeyOrContextLoad(event) || isCheckpointIo(event) || isComputeOperation(event);
}

OperationStatistics computeStatistics(std::vector<double> durations) {
    OperationStatistics stats;
    stats.count = durations.size();
    if (durations.empty()) return stats;
    std::sort(durations.begin(), durations.end());
    for (const double value : durations) stats.total_seconds += value;
    stats.average_seconds = stats.total_seconds / stats.count;
    stats.minimum_seconds = durations.front();
    stats.maximum_seconds = durations.back();
    const auto nearestRank = [&durations](double fraction) {
        const auto rank = static_cast<std::size_t>(std::ceil(fraction * durations.size()));
        return durations[std::max<std::size_t>(rank, 1) - 1];
    };
    stats.p50_seconds = nearestRank(0.50);
    stats.p95_seconds = nearestRank(0.95);
    return stats;
}

void write(const std::filesystem::path& directory, const Input& input) {
    const Totals totals = computeTotals(input.events);
    const auto operations = summarizeLeafOperations(input.events);
    const auto levels = summarizeLevels(input.events);
    writeJson(directory, input, totals, operations, levels);
    writeMarkdown(directory, input, totals, operations, levels);
    writeImagesCsv(directory, input.images);
    writeResourcesCsv(directory, input.resources);
}

}  // namespace benchmark_report
