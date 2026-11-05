#ifndef FHESERVER_PROFILER_H
#define FHESERVER_PROFILER_H

#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <map>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

struct ProfileEvent {
    std::uint64_t sequence = 0;
    std::string event_type;
    std::string event_name;
    std::string layer;
    std::string block;
    double duration_seconds = 0.0;
    std::string status = "passed";
    std::optional<std::uint32_t> slots;
    std::optional<std::uint32_t> level_before;
    std::optional<std::uint32_t> level_after;
    std::optional<std::int32_t> rotation_index;
    std::string rotation_key_set;
    std::string file;
    std::optional<std::uintmax_t> file_size_bytes;
};

struct ResourceSample {
    std::string label;
    double elapsed_seconds = 0.0;
    std::uint64_t rss_kb = 0;
    std::uint64_t peak_rss_kb = 0;
    std::uint64_t swap_kb = 0;
    double user_cpu_seconds = 0.0;
    double system_cpu_seconds = 0.0;
    std::int64_t minor_faults = 0;
    std::int64_t major_faults = 0;
    std::int64_t voluntary_context_switches = 0;
    std::int64_t involuntary_context_switches = 0;
};

// One row of the background sampler: process and whole-machine CPU use over the last interval.
struct TimelineSample {
    double elapsed_seconds = 0.0;
    std::string stage;
    std::uint64_t rss_kb = 0;
    std::uint64_t threads = 0;
    double process_cpu_percent = 0.0;  // of all online CPUs
    double system_busy_percent = 0.0;  // of all online CPUs, from /proc/stat
};

struct ImageTiming {
    std::size_t index = 0;
    std::string input;
    std::string output;
    double layer1_seconds = 0.0;
    double layer2_seconds = 0.0;
    double layer3_seconds = 0.0;
    double final_seconds = 0.0;
};

class OperationProfiler {
public:
    static OperationProfiler& instance();
    ~OperationProfiler();

    void configureFromEnvironment();
    bool enabled() const;
    std::uint64_t nextSequence();
    void record(ProfileEvent event);
    void recordDuration(const std::string& event_type, const std::string& event_name,
                        double duration_seconds, const std::string& file = "",
                        bool include_file_size = false);
    void finalize(const std::string& status, const std::string& error_summary = "");

    // Benchmark data. All of these are no-ops while profiling is disabled.
    void sampleResources(const std::string& label);
    void setMetadata(const std::string& key, const std::string& value);
    void addCounter(const std::string& name, std::uint64_t delta = 1);
    void recordImage(ImageTiming image);

    // Background sampler of CPU and memory use. The interval comes from FHE_TIMELINE_SECONDS
    // (default 5, 0 disables). The label set by setStage() is stored with every sample.
    void startTimeline();
    void setStage(const std::string& stage);

    void setContext(const std::string& layer, const std::string& block);
    void setRotationKeySet(const std::string& key_set);
    std::string currentLayer() const;
    std::string currentBlock() const;
    std::string currentRotationKeySet() const;

private:
    OperationProfiler() = default;
    void writeMarkdown(const std::string& status, const std::string& error_summary,
                       const std::vector<ProfileEvent>& events) const;
    void writeJson(const std::string& status, const std::string& error_summary,
                   const std::vector<ProfileEvent>& events) const;
    void writeCsv(const std::vector<ProfileEvent>& events) const;

    void stopTimeline();
    void timelineLoop(double interval_seconds);
    void writeTimeline() const;

    mutable std::mutex mutex_;
    std::string rotation_key_set_;
    std::string stage_;
    std::thread timeline_thread_;
    std::condition_variable timeline_wake_;
    bool timeline_stop_ = false;
    std::vector<TimelineSample> timeline_;
    bool enabled_ = false;
    int trace_level_ = 0;  // FHE_TRACE: 1 = print main operations as they finish, 2 = print every operation
    bool finalized_ = false;
    std::uint64_t next_sequence_ = 1;
    std::string output_directory_;
    std::string commit_;
    std::string branch_;
    std::vector<ProfileEvent> events_;
    std::chrono::steady_clock::time_point started_;
    std::vector<ResourceSample> resources_;
    std::map<std::string, std::string> metadata_;
    std::map<std::string, std::uint64_t> counters_;
    std::vector<ImageTiming> images_;
};

// Tags the trace lines of the calling thread with an image number (1-based). 0 removes the tag.
// Only affects FHE_TRACE output.
void setCurrentProfileImage(int image);

class ProfileContextScope {
public:
    ProfileContextScope(std::string layer, std::string block);
    ~ProfileContextScope();
    void restore();

    ProfileContextScope(const ProfileContextScope&) = delete;
    ProfileContextScope& operator=(const ProfileContextScope&) = delete;

private:
    bool active_ = true;
    std::string previous_layer_;
    std::string previous_block_;
};

class ProfileScope {
public:
    ProfileScope(std::string event_type, std::string event_name,
                 std::string layer = "", std::string block = "");
    ~ProfileScope();

    ProfileScope(const ProfileScope&) = delete;
    ProfileScope& operator=(const ProfileScope&) = delete;

    void setSlots(std::uint32_t slots);
    void setLevelBefore(std::uint32_t level);
    void setLevelAfter(std::uint32_t level);
    void setRotationIndex(std::int32_t index);
    void setFile(const std::string& file);
    void fail();
    void finish();

private:
    bool active_ = false;
    int uncaught_exceptions_ = 0;
    std::chrono::steady_clock::time_point started_;
    ProfileEvent event_;
};

#endif
