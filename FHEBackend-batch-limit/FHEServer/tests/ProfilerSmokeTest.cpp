#include "BenchmarkReport.h"
#include "Profiler.h"
#include "RotationKeySchedule.h"

#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <chrono>
#include <iostream>
#include <thread>
#include <sstream>
#include <string>

namespace {
std::string readFile(const std::filesystem::path& path) {
    std::ifstream input(path);
    std::ostringstream contents;
    contents << input.rdbuf();
    return contents.str();
}

bool contains(const std::string& text, const std::string& expected) {
    if (text.find(expected) != std::string::npos) return true;
    std::cerr << "Missing profiler output fragment: " << expected << '\n';
    return false;
}

bool containsRotation(const std::vector<std::int32_t>& rotations, std::int32_t rotation) {
    return std::find(rotations.begin(), rotations.end(), rotation) != rotations.end();
}
}  // namespace

int main(int argc, char* argv[]) {
    if (argc < 2 || argc > 3) {
        std::cerr << "Usage: ProfilerSmokeTest <output-directory> [disabled]\n";
        return 2;
    }

    const std::filesystem::path output_directory = argv[1];
    std::filesystem::remove_all(output_directory);
    const bool disabled = argc == 3 && std::string(argv[2]) == "disabled";
    if (disabled) {
        unsetenv("FHE_PROFILE_DIR");
        if (setenv("FHE_PROFILE", "0", 1) != 0) return 2;
        OperationProfiler& profiler = OperationProfiler::instance();
        profiler.configureFromEnvironment();
        profiler.recordDuration("rotation", "must_not_be_recorded", 1.0);
        profiler.finalize("passed");
        return std::filesystem::exists(output_directory) ? 1 : 0;
    }

    if (setenv("FHE_PROFILE", "1", 1) != 0 ||
        setenv("FHE_PROFILE_DIR", output_directory.c_str(), 1) != 0) {
        std::cerr << "Cannot configure profiler test environment\n";
        return 2;
    }

    setenv("FHE_TIMELINE_SECONDS", "0.2", 1);
    OperationProfiler& profiler = OperationProfiler::instance();
    profiler.configureFromEnvironment();
    profiler.setStage("smoke_stage");
    profiler.setContext("Layer test", "Block test");
    profiler.recordDuration("weight_file_read", "read_weight_file", 0.010);
    profiler.recordDuration("weight_text_parse", "parse_weight_text", 0.020);
    profiler.recordDuration("plaintext_encode", "encode_vector_plaintext", 0.030);
    profiler.recordDuration("rotation_precompute", "rotation_precompute", 0.040);
    profiler.recordDuration("fast_rotation", "fast_rotation", 0.050);
    profiler.setRotationKeySet("rotations-layer1.bin");
    {
        ProfileScope rotation("rotation", "rotation");
        rotation.setRotationIndex(1);
    }
    profiler.recordDuration("eval_mult_plain", "eval_mult_plain", 0.070);
    profiler.recordDuration("eval_add", "eval_add", 0.080);
    profiler.recordDuration("eval_add_many", "eval_add_many", 0.090);
    profiler.recordDuration("pipeline", "total_infer_command", 1.000);
    profiler.setMetadata("mode", "smoke");
    profiler.addCounter("mask_cache_hit", 2);
    profiler.addCounter("mask_cache_hit");
    profiler.sampleResources("stage_end");
    ImageTiming image;
    image.index = 1;
    image.input = "in,put.bin";
    image.output = "output.bin";
    image.layer1_seconds = 1.0;
    image.final_seconds = 0.5;
    profiler.recordImage(image);
    std::this_thread::sleep_for(std::chrono::milliseconds(900));  // let the sampler take rows
    profiler.finalize("passed");

    const std::string json = readFile(output_directory / "fhe-operation-profile.json");
    const std::string markdown = readFile(output_directory / "fhe-operation-profile.md");
    const std::string csv = readFile(output_directory / "fhe-operation-events.csv");
    const std::string benchmark_json = readFile(output_directory / "fhe-benchmark.json");
    const std::string benchmark_markdown = readFile(output_directory / "fhe-benchmark.md");
    const std::string benchmark_images = readFile(output_directory / "fhe-benchmark-images.csv");
    const std::string benchmark_resources =
        readFile(output_directory / "fhe-benchmark-resources.csv");
    const std::string timeline = readFile(output_directory / "fhe-benchmark-timeline.csv");
    const auto statistics = benchmark_report::computeStatistics({5.0, 1.0, 3.0, 2.0, 4.0});
    const auto& layer2Downsample =
        fhe_rotation_keys::find("rotations-layer2-downsample.bin").application_rotations;
    const auto& layer3Downsample =
        fhe_rotation_keys::find("rotations-layer3-downsample.bin").application_rotations;

    const bool valid =
        contains(json, "\"schema_version\": 3") &&
        contains(benchmark_json, "\"schema_version\": 1") &&
        contains(benchmark_json, "\"mode\": \"smoke\"") &&
        contains(benchmark_json, "\"mask_cache_hit\": 3") &&
        contains(benchmark_json, "\"image_count\": 1") &&
        contains(benchmark_json, "\"eval_add\": {\"count\": 1") &&
        contains(benchmark_json, "\"unattributed_seconds\": 0.6") &&
        contains(benchmark_markdown, "## Time by operation") &&
        contains(benchmark_images, "1,\"in,put.bin\",output.bin,1.500000,1.000000") &&
        contains(benchmark_resources, "stage_end,") &&
        contains(benchmark_resources, "finalize,") &&
        contains(timeline, "elapsed_seconds,stage,rss_kb,threads,process_cpu_percent,system_busy_percent") &&
        contains(timeline, ",smoke_stage,") &&
        contains(benchmark_json, "timeline_mean_process_cpu_percent") &&
        statistics.count == 5 && statistics.total_seconds == 15.0 &&
        statistics.minimum_seconds == 1.0 && statistics.p50_seconds == 3.0 &&
        statistics.p95_seconds == 5.0 && statistics.maximum_seconds == 5.0 &&
        benchmark_report::computeStatistics({}).count == 0 &&
        contains(json, "\"convolution_operation_summary\"") &&
        contains(json, "\"rotation_usage_summary\"") &&
        contains(json, "\"rotation_index\": 1") &&
        contains(json, "\"fast_rotation\": {\"count\": 1") &&
        contains(markdown, "## Convolution operation breakdown") &&
        contains(markdown, "## Application rotation-key audit") &&
        contains(markdown, "| rotations-layer1.bin | rotation | 1 | 1 |") &&
        contains(markdown, "| eval_mult_plain | 1 |") &&
        contains(csv, "rotation_index,rotation_key_set") &&
        contains(csv, "weight_text_parse,parse_weight_text,Layer test,Block test") &&
        !containsRotation(layer2Downsample, 2) &&
        !containsRotation(layer3Downsample, 2) &&
        containsRotation(layer2Downsample, 1) && containsRotation(layer2Downsample, 4) &&
        containsRotation(layer3Downsample, 1) && containsRotation(layer3Downsample, 4);
    return valid ? 0 : 1;
}
