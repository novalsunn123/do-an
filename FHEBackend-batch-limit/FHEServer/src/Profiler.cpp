#include <cstdio>
#include "Profiler.h"

#include <algorithm>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <tuple>

#include <sys/resource.h>
#include <unistd.h>

#include "BenchmarkReport.h"
#include "RotationKeySchedule.h"

namespace {
using report_format::csvEscape;
using report_format::jsonEscape;

thread_local std::string profile_layer;
thread_local std::string profile_block;
thread_local int profile_image = 0;

bool isFalseValue(const std::string& value) {
    return value == "0" || value == "false" || value == "FALSE" ||
           value == "off" || value == "OFF" || value == "no" || value == "NO";
}

std::string environmentValue(const char* name) {
    const char* value = std::getenv(name);
    return value == nullptr ? std::string() : std::string(value);
}

double timevalSeconds(const timeval& value) {
    return static_cast<double>(value.tv_sec) + static_cast<double>(value.tv_usec) / 1e6;
}

// Reads VmRSS, VmHWM and VmSwap in kB. Fields that the kernel omits stay at zero.
void readProcessMemory(ResourceSample& sample) {
    std::ifstream status("/proc/self/status");
    std::string name;
    std::uint64_t value = 0;
    std::string line;
    while (std::getline(status, line)) {
        std::istringstream fields(line);
        if (!(fields >> name >> value)) continue;
        if (name == "VmRSS:") sample.rss_kb = value;
        else if (name == "VmHWM:") sample.peak_rss_kb = value;
        else if (name == "VmSwap:") sample.swap_kb = value;
    }
}

// Cumulative busy and total jiffies of the whole machine, from the first line of /proc/stat.
bool readSystemJiffies(std::uint64_t& busy, std::uint64_t& total) {
    std::ifstream stat("/proc/stat");
    std::string label;
    if (!(stat >> label) || label != "cpu") return false;
    std::uint64_t user = 0, nice = 0, system = 0, idle = 0, iowait = 0, irq = 0, softirq = 0, steal = 0;
    stat >> user >> nice >> system >> idle >> iowait >> irq >> softirq >> steal;
    const std::uint64_t idle_all = idle + iowait;
    busy = user + nice + system + irq + softirq + steal;
    total = busy + idle_all;
    return true;
}

double processCpuSeconds() {
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) != 0) return 0.0;
    return timevalSeconds(usage.ru_utime) + timevalSeconds(usage.ru_stime);
}

std::uint64_t processThreadCount() {
    std::ifstream status("/proc/self/status");
    std::string line;
    while (std::getline(status, line)) {
        if (line.rfind("Threads:", 0) == 0) return std::stoull(line.substr(8));
    }
    return 0;
}

std::optional<double> durationForName(const std::vector<ProfileEvent>& events,
                                      const std::string& name) {
    for (auto it = events.rbegin(); it != events.rend(); ++it) {
        if (it->event_name == name) return it->duration_seconds;
    }
    return std::nullopt;
}

std::optional<double> totalContextAndKeyLoading(const std::vector<ProfileEvent>& events) {
    double total = 0.0;
    bool found = false;
    for (const auto& event : events) {
        if (event.event_type == "key_load" || event.event_name == "crypto_context_deserialization") {
            total += event.duration_seconds;
            found = true;
        }
    }
    return found ? std::optional<double>(total) : std::nullopt;
}

std::string formatDuration(const std::optional<double>& seconds) {
    if (!seconds) return "unavailable";
    std::ostringstream value;
    value << std::fixed << std::setprecision(3) << *seconds << " s";
    return value.str();
}

struct BootstrapSummary {
    std::size_t count = 0;
    double total = 0.0;
    double minimum = 0.0;
    double maximum = 0.0;
    std::string slowest;
};

struct OperationSummary {
    std::size_t count = 0;
    double total = 0.0;
    double maximum = 0.0;
};

struct RotationUsageSummary {
    std::size_t count = 0;
    double total = 0.0;
};

using RotationUsageKey = std::tuple<std::string, std::string, std::int32_t>;

std::map<RotationUsageKey, RotationUsageSummary> summarizeRotationUsage(
        const std::vector<ProfileEvent>& events) {
    std::map<RotationUsageKey, RotationUsageSummary> summaries;
    for (const auto& event : events) {
        if (!event.rotation_index) continue;
        const RotationUsageKey key{event.rotation_key_set, event.event_type,
                                   *event.rotation_index};
        auto& summary = summaries[key];
        ++summary.count;
        summary.total += event.duration_seconds;
    }
    return summaries;
}

std::set<std::int32_t> observedRotationsFor(
        const std::vector<ProfileEvent>& events, const std::string& key_set) {
    std::set<std::int32_t> result;
    for (const auto& event : events) {
        if (event.rotation_key_set == key_set && event.rotation_index) {
            result.insert(*event.rotation_index);
        }
    }
    return result;
}

const std::vector<std::string>& convolutionOperationTypes() {
    static const std::vector<std::string> types = {
        "weight_file_open", "weight_file_read", "weight_text_parse", "weight_binary_read",
        "plaintext_encode", "rotation_precompute", "fast_rotation",
        "rotation", "eval_mult_plain", "eval_add", "eval_add_many"
    };
    return types;
}

std::map<std::string, OperationSummary> summarizeOperations(
        const std::vector<ProfileEvent>& events) {
    std::map<std::string, OperationSummary> summaries;
    for (const auto& type : convolutionOperationTypes()) summaries[type] = {};
    for (const auto& event : events) {
        auto found = summaries.find(event.event_type);
        if (found == summaries.end()) continue;
        ++found->second.count;
        found->second.total += event.duration_seconds;
        found->second.maximum = std::max(found->second.maximum, event.duration_seconds);
    }
    return summaries;
}

BootstrapSummary summarizeBootstraps(const std::vector<ProfileEvent>& events) {
    BootstrapSummary result;
    for (const auto& event : events) {
        if (event.event_type != "bootstrap") continue;
        if (result.count == 0 || event.duration_seconds < result.minimum) {
            result.minimum = event.duration_seconds;
        }
        if (result.count == 0 || event.duration_seconds > result.maximum) {
            result.maximum = event.duration_seconds;
            result.slowest = event.event_name;
        }
        ++result.count;
        result.total += event.duration_seconds;
    }
    return result;
}

void requireWritable(const std::ofstream& stream, const std::filesystem::path& path) {
    if (!stream) throw std::runtime_error("Cannot write profiler report: " + path.string());
}
}  // namespace

OperationProfiler& OperationProfiler::instance() {
    static OperationProfiler profiler;
    return profiler;
}

OperationProfiler::~OperationProfiler() {
    stopTimeline();
}

void OperationProfiler::setStage(const std::string& stage) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    stage_ = stage;
}

void OperationProfiler::startTimeline() {
    if (!enabled_ || timeline_thread_.joinable()) return;
    double interval = 5.0;
    const std::string requested = environmentValue("FHE_TIMELINE_SECONDS");
    if (!requested.empty()) {
        try { interval = std::stod(requested); } catch (const std::exception&) { interval = 5.0; }
    }
    if (interval <= 0.0) return;
    interval = std::max(interval, 0.2);
    {
        std::lock_guard<std::mutex> lock(mutex_);
        metadata_["timeline_interval_seconds"] = std::to_string(interval);
    }
    timeline_thread_ = std::thread([this, interval] { timelineLoop(interval); });
}

void OperationProfiler::timelineLoop(double interval_seconds) {
    const double cpus = static_cast<double>(std::max<long>(1, sysconf(_SC_NPROCESSORS_ONLN)));
    std::uint64_t last_busy = 0, last_total = 0;
    const bool have_system = readSystemJiffies(last_busy, last_total);
    double last_cpu = processCpuSeconds();
    auto last_time = std::chrono::steady_clock::now();
    std::unique_lock<std::mutex> lock(mutex_);
    while (!timeline_wake_.wait_for(lock, std::chrono::duration<double>(interval_seconds),
                                    [this] { return timeline_stop_; })) {
        lock.unlock();
        const auto now = std::chrono::steady_clock::now();
        const double wall = std::chrono::duration<double>(now - last_time).count();
        TimelineSample sample;
        sample.elapsed_seconds = std::chrono::duration<double>(now - started_).count();
        const double cpu = processCpuSeconds();
        if (wall > 0.0) sample.process_cpu_percent = 100.0 * (cpu - last_cpu) / (wall * cpus);
        std::uint64_t busy = 0, total = 0;
        if (have_system && readSystemJiffies(busy, total) && total > last_total) {
            sample.system_busy_percent = 100.0 * static_cast<double>(busy - last_busy) /
                                         static_cast<double>(total - last_total);
            last_busy = busy;
            last_total = total;
        }
        ResourceSample memory;
        readProcessMemory(memory);
        sample.rss_kb = memory.rss_kb;
        sample.threads = processThreadCount();
        last_cpu = cpu;
        last_time = now;
        lock.lock();
        sample.stage = stage_;
        timeline_.push_back(std::move(sample));
    }
}

void OperationProfiler::stopTimeline() {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        timeline_stop_ = true;
    }
    timeline_wake_.notify_all();
    if (timeline_thread_.joinable()) timeline_thread_.join();
}

void OperationProfiler::writeTimeline() const {
    std::vector<TimelineSample> samples;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        samples = timeline_;
    }
    if (samples.empty()) return;
    const auto path = std::filesystem::path(output_directory_) / "fhe-benchmark-timeline.csv";
    std::ofstream output(path);
    requireWritable(output, path);
    output << "elapsed_seconds,stage,rss_kb,threads,process_cpu_percent,system_busy_percent\n"
           << std::fixed << std::setprecision(3);
    for (const auto& sample : samples) {
        output << sample.elapsed_seconds << ',' << csvEscape(sample.stage) << ',' << sample.rss_kb
               << ',' << sample.threads << ',' << sample.process_cpu_percent << ','
               << sample.system_busy_percent << '\n';
    }
    requireWritable(output, path);
}

void OperationProfiler::configureFromEnvironment() {
    const std::string requested = environmentValue("FHE_PROFILE");
    const std::string explicit_directory = environmentValue("FHE_PROFILE_DIR");
    const std::string ci_directory = environmentValue("CICD_REPORT_DIR");
    const bool explicitly_disabled = !requested.empty() && isFalseValue(requested);
    const bool explicitly_enabled = !requested.empty() && !explicitly_disabled;

    enabled_ = !explicitly_disabled &&
               (explicitly_enabled || !explicit_directory.empty() || !ci_directory.empty());
    if (!enabled_) return;

    started_ = std::chrono::steady_clock::now();
    output_directory_ = !explicit_directory.empty() ? explicit_directory :
                        (!ci_directory.empty() ? ci_directory : ".");
    {
        const std::string trace = environmentValue("FHE_TRACE");
        if (trace == "2") trace_level_ = 2;
        else if (!trace.empty() && !isFalseValue(trace)) trace_level_ = 1;
    }
    commit_ = environmentValue("FHE_BENCHMARK_COMMIT");
    branch_ = environmentValue("FHE_BENCHMARK_BRANCH");

    std::error_code error;
    std::filesystem::create_directories(output_directory_, error);
    if (error) {
        throw std::runtime_error("Cannot create profiler output directory " + output_directory_ +
                                 ": " + error.message());
    }
    startTimeline();
}

bool OperationProfiler::enabled() const {
    return enabled_;
}

std::uint64_t OperationProfiler::nextSequence() {
    std::lock_guard<std::mutex> lock(mutex_);
    return next_sequence_++;
}

void OperationProfiler::record(ProfileEvent event) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    if (trace_level_ > 0) {
        static const std::set<std::string> main_types = {
            "bootstrap", "activation", "convolution", "downsample", "layer", "key_load",
            "context_load", "io", "pipeline", "checkpoint_io"};
        if (trace_level_ >= 2 || main_types.count(event.event_type) > 0) {
            const double elapsed =
                std::chrono::duration<double>(std::chrono::steady_clock::now() - started_).count();
            std::ostringstream line;
            line << "[trace +" << std::fixed << std::setprecision(1) << std::setw(7) << elapsed << "s] ";
            if (profile_image > 0) {
                char tag[24];
                std::snprintf(tag, sizeof(tag), "[image %02d] ", profile_image);
                line << tag;
            }
            line << std::left << std::setw(13) << event.event_type << std::right << ' ' << event.event_name
                 << "  took " << std::setprecision(2) << event.duration_seconds << " s";
            if (event.level_before && event.level_after) {
                line << "  level " << *event.level_before << "->" << *event.level_after;
            }
            if (!event.layer.empty()) line << "  [" << event.layer << "]";
            std::cout << line.str() << std::endl;
        }
    }
    events_.push_back(std::move(event));
}

void OperationProfiler::recordDuration(const std::string& event_type,
                                       const std::string& event_name,
                                       double duration_seconds,
                                       const std::string& file,
                                       bool include_file_size) {
    if (!enabled_) return;
    ProfileEvent event;
    event.sequence = nextSequence();
    event.event_type = event_type;
    event.event_name = event_name;
    event.layer = currentLayer();
    event.block = currentBlock();
    event.duration_seconds = duration_seconds;
    event.file = file;
    if (include_file_size && !file.empty()) {
        std::error_code error;
        const auto size = std::filesystem::file_size(file, error);
        if (!error) event.file_size_bytes = size;
    }
    record(std::move(event));
}

void OperationProfiler::sampleResources(const std::string& label) {
    if (!enabled_) return;
    ResourceSample sample;
    sample.label = label;
    sample.elapsed_seconds =
        std::chrono::duration<double>(std::chrono::steady_clock::now() - started_).count();
    readProcessMemory(sample);
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) == 0) {
        sample.user_cpu_seconds = timevalSeconds(usage.ru_utime);
        sample.system_cpu_seconds = timevalSeconds(usage.ru_stime);
        sample.minor_faults = usage.ru_minflt;
        sample.major_faults = usage.ru_majflt;
        sample.voluntary_context_switches = usage.ru_nvcsw;
        sample.involuntary_context_switches = usage.ru_nivcsw;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    resources_.push_back(std::move(sample));
}

void OperationProfiler::setMetadata(const std::string& key, const std::string& value) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    metadata_[key] = value;
}

void OperationProfiler::addCounter(const std::string& name, std::uint64_t delta) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    counters_[name] += delta;
}

void OperationProfiler::recordImage(ImageTiming image) {
    if (!enabled_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    images_.push_back(std::move(image));
}

void OperationProfiler::setContext(const std::string& layer, const std::string& block) {
    profile_layer = layer;
    profile_block = block;
}

// Process-wide on purpose: it is set while keys load and read by every worker thread.
void OperationProfiler::setRotationKeySet(const std::string& key_set) {
    std::lock_guard<std::mutex> lock(mutex_);
    rotation_key_set_ = key_set;
}

std::string OperationProfiler::currentLayer() const {
    return profile_layer;
}

std::string OperationProfiler::currentBlock() const {
    return profile_block;
}

std::string OperationProfiler::currentRotationKeySet() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return rotation_key_set_;
}

void OperationProfiler::finalize(const std::string& status, const std::string& error_summary) {
    if (!enabled_) return;
    sampleResources("finalize");
    stopTimeline();
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!timeline_.empty()) {
            double process = 0.0, system = 0.0;
            for (const auto& sample : timeline_) {
                process += sample.process_cpu_percent;
                system += sample.system_busy_percent;
            }
            const double count = static_cast<double>(timeline_.size());
            std::ostringstream process_text, system_text;
            process_text << std::fixed << std::setprecision(1) << process / count;
            system_text << std::fixed << std::setprecision(1) << system / count;
            metadata_["timeline_mean_process_cpu_percent"] = process_text.str();
            metadata_["timeline_mean_system_busy_percent"] = system_text.str();
            metadata_["timeline_samples"] = std::to_string(timeline_.size());
        }
    }
    std::vector<ProfileEvent> events;
    benchmark_report::Input benchmark;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (finalized_) return;
        finalized_ = true;
        events = events_;
        benchmark.metadata = metadata_;
        benchmark.counters = counters_;
        benchmark.resources = resources_;
        benchmark.images = images_;
    }
    std::sort(events.begin(), events.end(), [](const ProfileEvent& left, const ProfileEvent& right) {
        return left.sequence < right.sequence;
    });
    writeMarkdown(status, error_summary, events);
    writeJson(status, error_summary, events);
    writeCsv(events);
    writeTimeline();

    benchmark.status = status;
    benchmark.error_summary = error_summary;
    benchmark.commit = commit_;
    benchmark.branch = branch_;
    benchmark.events = std::move(events);
    benchmark_report::write(output_directory_, benchmark);
}

void OperationProfiler::writeMarkdown(const std::string& status,
                                      const std::string& error_summary,
                                      const std::vector<ProfileEvent>& events) const {
    const std::filesystem::path path =
        std::filesystem::path(output_directory_) / "fhe-operation-profile.md";
    std::ofstream output(path);
    requireWritable(output, path);
    const BootstrapSummary bootstrap = summarizeBootstraps(events);
    const auto operation_summaries = summarizeOperations(events);
    const auto rotation_usage = summarizeRotationUsage(events);

    output << "# FHEServer operation profile\n\n"
           << "| Metric | Value |\n|---|---|\n"
           << "| Status | " << status << " |\n"
           << "| Total infer command | " << formatDuration(durationForName(events, "total_infer_command")) << " |\n"
           << "| Context and key loading | " << formatDuration(totalContextAndKeyLoading(events)) << " |\n"
           << "| FHE circuit | " << formatDuration(durationForName(events, "fhe_circuit")) << " |\n"
           << "| Total bootstrap time | " << formatDuration(bootstrap.count ? std::optional<double>(bootstrap.total) : std::nullopt) << " |\n"
           << "| Bootstrap count | " << bootstrap.count << " |\n"
           << "| Average bootstrap | " << formatDuration(bootstrap.count ? std::optional<double>(bootstrap.total / bootstrap.count) : std::nullopt) << " |\n"
           << "| Slowest bootstrap | " << (bootstrap.count ? bootstrap.slowest : "unavailable") << " |\n"
           << "| Layer 1 | " << formatDuration(durationForName(events, "layer_1")) << " |\n"
           << "| Layer 2 | " << formatDuration(durationForName(events, "layer_2")) << " |\n"
           << "| Layer 3 | " << formatDuration(durationForName(events, "layer_3")) << " |\n"
           << "| Final layer | " << formatDuration(durationForName(events, "final_layer")) << " |\n"
           << "| Result serialization | " << formatDuration(durationForName(events, "result_serialization")) << " |\n\n";

    output << "## Runtime context\n\n"
           << "- Commit: " << (commit_.empty() ? "unavailable" : commit_) << "\n"
           << "- Branch: " << (branch_.empty() ? "unavailable" : branch_) << "\n"
           << "- CPU, RAM, and swap: see `metrics.csv` and `benchmark.json`.\n"
           << "- Prediction and decrypted logits: see `summary.md` and `benchmark.json`.\n"
           << "- FHEServer never decrypts the result and never receives the secret key.\n";
    if (!error_summary.empty()) output << "- Error: " << error_summary << "\n";

    output << "\n## Key-loading detail\n\n"
           << "| Event | File | Bytes | Duration | Status |\n|---|---|---:|---:|---|\n";
    for (const auto& event : events) {
        if (event.event_type != "context_load" && event.event_type != "key_load") continue;
        output << "| " << event.event_name << " | "
               << (event.file.empty() ? "—" : event.file) << " | ";
        if (event.file_size_bytes) output << *event.file_size_bytes; else output << "—";
        output << " | " << formatDuration(event.duration_seconds) << " | " << event.status << " |\n";
    }

    output << "\n## Convolution operation breakdown\n\n"
           << "The rows below are non-overlapping operation timers. Weight timers are "
              "recorded per file; cryptographic timers are recorded per call.\n\n"
           << "| Operation | Count | Total | Average | Slowest call |\n"
           << "|---|---:|---:|---:|---:|\n";
    for (const auto& type : convolutionOperationTypes()) {
        const auto& summary = operation_summaries.at(type);
        output << "| " << type << " | " << summary.count << " | "
               << formatDuration(summary.count ? std::optional<double>(summary.total) : std::nullopt)
               << " | "
               << formatDuration(summary.count ? std::optional<double>(summary.total / summary.count) : std::nullopt)
               << " | "
               << formatDuration(summary.count ? std::optional<double>(summary.maximum) : std::nullopt)
               << " |\n";
    }

    output << "\n## Application rotation-key audit\n\n"
           << "These are application rotations observed outside OpenFHE's internal "
              "bootstrapping implementation. A configured index with no observed call is "
              "a candidate for a separate prune experiment, not an automatic removal.\n\n"
           << "| Key set | Operation | Rotation | Calls | Total |\n"
           << "|---|---|---:|---:|---:|\n";
    for (const auto& [key, summary] : rotation_usage) {
        const auto& [key_set, operation, index] = key;
        output << "| " << (key_set.empty() ? "unavailable" : key_set) << " | "
               << operation << " | " << index << " | " << summary.count << " | "
               << formatDuration(summary.total) << " |\n";
    }

    output << "\n### Configured versus observed application rotations\n\n"
           << "| Key set | Configured | Observed | Not observed | Unexpected |\n"
           << "|---|---|---|---|---|\n";
    for (const auto& key_set : fhe_rotation_keys::schedule()) {
        const auto observed = observedRotationsFor(events, key_set.filename);
        std::set<std::int32_t> configured(key_set.application_rotations.begin(),
                                          key_set.application_rotations.end());
        std::vector<std::int32_t> missing;
        std::vector<std::int32_t> unexpected;
        std::set_difference(configured.begin(), configured.end(), observed.begin(), observed.end(),
                            std::back_inserter(missing));
        std::set_difference(observed.begin(), observed.end(), configured.begin(), configured.end(),
                            std::back_inserter(unexpected));
        const auto render = [](const auto& values) {
            if (values.empty()) return std::string("—");
            std::ostringstream text;
            bool first = true;
            for (const auto value : values) {
                if (!first) text << ", ";
                text << value;
                first = false;
            }
            return text.str();
        };
        output << "| " << key_set.filename << " | "
               << render(configured) << " | " << render(observed) << " | "
               << render(missing) << " | " << render(unexpected) << " |\n";
    }

    output << "\n## Layer and block timings\n\n"
           << "| Type | Event | Layer | Block | Duration | Status |\n|---|---|---|---|---:|---|\n";
    for (const auto& event : events) {
        if (event.event_type != "layer" && event.event_type != "block" &&
            event.event_type != "convolution" && event.event_type != "activation" &&
            event.event_type != "downsample" && event.event_type != "residual") continue;
        output << "| " << event.event_type << " | " << event.event_name << " | "
               << (event.layer.empty() ? "—" : event.layer) << " | "
               << (event.block.empty() ? "—" : event.block) << " | "
               << formatDuration(event.duration_seconds) << " | " << event.status << " |\n";
    }

    output << "\n## Bootstrap detail\n\n"
           << "| # | Event | Layer | Block | Slots | Level before | Level after | Duration | Status |\n"
           << "|---:|---|---|---|---:|---:|---:|---:|---|\n";
    for (const auto& event : events) {
        if (event.event_type != "bootstrap") continue;
        output << "| " << event.sequence << " | " << event.event_name << " | "
               << (event.layer.empty() ? "—" : event.layer) << " | "
               << (event.block.empty() ? "—" : event.block) << " | ";
        if (event.slots) output << *event.slots; else output << "—";
        output << " | ";
        if (event.level_before) output << *event.level_before; else output << "—";
        output << " | ";
        if (event.level_after) output << *event.level_after; else output << "—";
        output << " | " << formatDuration(event.duration_seconds) << " | " << event.status << " |\n";
    }

    std::vector<ProfileEvent> slowest = events;
    std::sort(slowest.begin(), slowest.end(), [](const ProfileEvent& left, const ProfileEvent& right) {
        return left.duration_seconds > right.duration_seconds;
    });
    output << "\n## Top 10 slowest operations\n\n"
           << "| Event | Type | Duration |\n|---|---|---:|\n";
    for (std::size_t i = 0; i < std::min<std::size_t>(10, slowest.size()); ++i) {
        output << "| " << slowest[i].event_name << " | " << slowest[i].event_type
               << " | " << formatDuration(slowest[i].duration_seconds) << " |\n";
    }
    output.flush();
    requireWritable(output, path);
}

void OperationProfiler::writeJson(const std::string& status,
                                  const std::string& error_summary,
                                  const std::vector<ProfileEvent>& events) const {
    const std::filesystem::path path =
        std::filesystem::path(output_directory_) / "fhe-operation-profile.json";
    std::ofstream output(path);
    requireWritable(output, path);
    const BootstrapSummary bootstrap = summarizeBootstraps(events);
    const auto operation_summaries = summarizeOperations(events);
    const auto rotation_usage = summarizeRotationUsage(events);
    output << std::fixed << std::setprecision(6)
           << "{\n  \"schema_version\": 3,\n"
           << "  \"status\": \"" << jsonEscape(status) << "\",\n"
           << "  \"error_summary\": ";
    if (error_summary.empty()) output << "null"; else output << "\"" << jsonEscape(error_summary) << "\"";
    output << ",\n  \"commit\": ";
    if (commit_.empty()) output << "null"; else output << "\"" << jsonEscape(commit_) << "\"";
    output << ",\n  \"branch\": ";
    if (branch_.empty()) output << "null"; else output << "\"" << jsonEscape(branch_) << "\"";
    output << ",\n  \"bootstrap_summary\": {\n"
           << "    \"count\": " << bootstrap.count << ",\n"
           << "    \"total_seconds\": " << bootstrap.total << ",\n"
           << "    \"average_seconds\": ";
    if (bootstrap.count) output << bootstrap.total / bootstrap.count; else output << "null";
    output << ",\n    \"minimum_seconds\": ";
    if (bootstrap.count) output << bootstrap.minimum; else output << "null";
    output << ",\n    \"maximum_seconds\": ";
    if (bootstrap.count) output << bootstrap.maximum; else output << "null";
    output << ",\n    \"slowest_event\": ";
    if (bootstrap.count) output << "\"" << jsonEscape(bootstrap.slowest) << "\""; else output << "null";
    output << "\n  },\n  \"duration_summary\": {\n"
           << "    \"total_infer_command_seconds\": ";
    const auto total_infer = durationForName(events, "total_infer_command");
    if (total_infer) output << *total_infer; else output << "null";
    output << ",\n    \"context_and_key_loading_seconds\": ";
    const auto key_loading = totalContextAndKeyLoading(events);
    if (key_loading) output << *key_loading; else output << "null";
    output << ",\n    \"fhe_circuit_seconds\": ";
    const auto circuit = durationForName(events, "fhe_circuit");
    if (circuit) output << *circuit; else output << "null";
    for (const char* name : {"initial_layer", "layer_1", "layer_2", "layer_3", "final_layer", "result_serialization"}) {
        output << ",\n    \"" << name << "_seconds\": ";
        const auto duration = durationForName(events, name);
        if (duration) output << *duration; else output << "null";
    }
    output << "\n  },\n  \"convolution_operation_summary\": {";
    bool first_operation = true;
    for (const auto& type : convolutionOperationTypes()) {
        const auto& summary = operation_summaries.at(type);
        output << (first_operation ? "\n" : ",\n")
               << "    \"" << jsonEscape(type) << "\": {\"count\": " << summary.count
               << ", \"total_seconds\": " << summary.total
               << ", \"average_seconds\": ";
        if (summary.count) output << summary.total / summary.count; else output << "null";
        output << ", \"maximum_seconds\": ";
        if (summary.count) output << summary.maximum; else output << "null";
        output << "}";
        first_operation = false;
    }
    if (!first_operation) output << '\n';
    output << "  },\n  \"rotation_usage_summary\": [";
    bool first_rotation = true;
    for (const auto& [key, summary] : rotation_usage) {
        const auto& [key_set, operation, index] = key;
        output << (first_rotation ? "\n" : ",\n")
               << "    {\"key_set\": ";
        if (key_set.empty()) output << "null";
        else output << "\"" << jsonEscape(key_set) << "\"";
        output << ", \"operation\": \"" << jsonEscape(operation)
               << "\", \"rotation_index\": " << index
               << ", \"count\": " << summary.count
               << ", \"total_seconds\": " << summary.total << "}";
        first_rotation = false;
    }
    if (!first_rotation) output << '\n';
    output << "  ],\n  \"block_summary\": {";
    bool first_block = true;
    for (const auto& event : events) {
        if (event.event_type != "block") continue;
        output << (first_block ? "\n" : ",\n")
               << "    \"" << jsonEscape(event.event_name) << "_seconds\": "
               << event.duration_seconds;
        first_block = false;
    }
    if (!first_block) output << '\n';
    output << "  },\n  \"events\": [\n";
    for (std::size_t i = 0; i < events.size(); ++i) {
        const auto& event = events[i];
        output << "    {\"sequence\": " << event.sequence
               << ", \"event_type\": \"" << jsonEscape(event.event_type)
               << "\", \"event_name\": \"" << jsonEscape(event.event_name)
               << "\", \"layer\": ";
        if (event.layer.empty()) output << "null"; else output << "\"" << jsonEscape(event.layer) << "\"";
        output << ", \"block\": ";
        if (event.block.empty()) output << "null"; else output << "\"" << jsonEscape(event.block) << "\"";
        output << ", \"duration_seconds\": " << event.duration_seconds
               << ", \"status\": \"" << jsonEscape(event.status) << "\", \"slots\": ";
        if (event.slots) output << *event.slots; else output << "null";
        output << ", \"level_before\": ";
        if (event.level_before) output << *event.level_before; else output << "null";
        output << ", \"level_after\": ";
        if (event.level_after) output << *event.level_after; else output << "null";
        output << ", \"rotation_index\": ";
        if (event.rotation_index) output << *event.rotation_index; else output << "null";
        output << ", \"rotation_key_set\": ";
        if (event.rotation_key_set.empty()) output << "null";
        else output << "\"" << jsonEscape(event.rotation_key_set) << "\"";
        output << ", \"file\": ";
        if (event.file.empty()) output << "null"; else output << "\"" << jsonEscape(event.file) << "\"";
        output << ", \"file_size_bytes\": ";
        if (event.file_size_bytes) output << *event.file_size_bytes; else output << "null";
        output << "}" << (i + 1 == events.size() ? "\n" : ",\n");
    }
    output << "  ]\n}\n";
    output.flush();
    requireWritable(output, path);
}

void OperationProfiler::writeCsv(const std::vector<ProfileEvent>& events) const {
    const std::filesystem::path path =
        std::filesystem::path(output_directory_) / "fhe-operation-events.csv";
    std::ofstream output(path);
    requireWritable(output, path);
    output << "sequence,event_type,event_name,layer,block,duration_seconds,status,slots,level_before,level_after,rotation_index,rotation_key_set,file,file_size_bytes\n";
    output << std::fixed << std::setprecision(6);
    for (const auto& event : events) {
        output << event.sequence << ',' << csvEscape(event.event_type) << ','
               << csvEscape(event.event_name) << ',' << csvEscape(event.layer) << ','
               << csvEscape(event.block) << ',' << event.duration_seconds << ','
               << csvEscape(event.status) << ',';
        if (event.slots) output << *event.slots;
        output << ',';
        if (event.level_before) output << *event.level_before;
        output << ',';
        if (event.level_after) output << *event.level_after;
        output << ',';
        if (event.rotation_index) output << *event.rotation_index;
        output << ',' << csvEscape(event.rotation_key_set)
               << ',' << csvEscape(event.file) << ',';
        if (event.file_size_bytes) output << *event.file_size_bytes;
        output << '\n';
    }
    output.flush();
    requireWritable(output, path);
}

ProfileContextScope::ProfileContextScope(std::string layer, std::string block)
    : previous_layer_(OperationProfiler::instance().currentLayer()),
      previous_block_(OperationProfiler::instance().currentBlock()) {
    OperationProfiler::instance().setContext(layer, block);
}

ProfileContextScope::~ProfileContextScope() {
    restore();
}

void ProfileContextScope::restore() {
    if (!active_) return;
    active_ = false;
    OperationProfiler::instance().setContext(previous_layer_, previous_block_);
}

ProfileScope::ProfileScope(std::string event_type, std::string event_name,
                           std::string layer, std::string block) {
    OperationProfiler& profiler = OperationProfiler::instance();
    if (!profiler.enabled()) return;
    active_ = true;
    uncaught_exceptions_ = std::uncaught_exceptions();
    started_ = std::chrono::steady_clock::now();
    event_.sequence = profiler.nextSequence();
    event_.event_type = std::move(event_type);
    event_.event_name = std::move(event_name);
    event_.layer = layer.empty() ? profiler.currentLayer() : std::move(layer);
    event_.block = block.empty() ? profiler.currentBlock() : std::move(block);
    event_.rotation_key_set = profiler.currentRotationKeySet();
}

ProfileScope::~ProfileScope() {
    finish();
}

void ProfileScope::finish() {
    if (!active_) return;
    active_ = false;
    const auto ended = std::chrono::steady_clock::now();
    event_.duration_seconds = std::chrono::duration<double>(ended - started_).count();
    if (std::uncaught_exceptions() > uncaught_exceptions_) event_.status = "failed";
    OperationProfiler::instance().record(std::move(event_));
}

void ProfileScope::setSlots(std::uint32_t slots) { if (active_) event_.slots = slots; }
void ProfileScope::setLevelBefore(std::uint32_t level) { if (active_) event_.level_before = level; }
void ProfileScope::setLevelAfter(std::uint32_t level) { if (active_) event_.level_after = level; }
void ProfileScope::setRotationIndex(std::int32_t index) { if (active_) event_.rotation_index = index; }

void ProfileScope::setFile(const std::string& file) {
    if (!active_) return;
    event_.file = file;
    std::error_code error;
    const auto size = std::filesystem::file_size(file, error);
    if (!error) event_.file_size_bytes = size;
}

void ProfileScope::fail() { if (active_) event_.status = "failed"; }

void setCurrentProfileImage(int image) { profile_image = image; }
