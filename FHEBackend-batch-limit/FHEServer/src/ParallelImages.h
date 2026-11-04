#ifndef FHESERVER_PARALLEL_IMAGES_H
#define FHESERVER_PARALLEL_IMAGES_H

#include <sched.h>

#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

// Runs independent per-image work on several worker threads that share one crypto context and one
// set of loaded keys. Each image still executes the same operations in the same order, so a
// ciphertext produced this way is bit-identical to the sequential result.
//
// FHE_IMAGE_PARALLEL  number of images processed at once (default 1 = plain sequential loop)
// FHE_INNER_THREADS   OpenMP threads each worker may use inside one operation
//                     (default: omp_get_max_threads() / workers, at least 1)
// FHE_WORKER_PIN=1    Give each worker its own run of consecutive CPUs. The OpenMP threads a worker
//                     starts inherit that set, so every image stays on its own cores. Do not set
//                     OMP_PROC_BIND with it.
namespace parallel_images {

struct Config {
    int workers = 1;
    int inner_threads = 0;  // 0 = leave the OpenMP setting alone
    bool pin_workers = false;
};

inline int positiveInteger(const char* name, int fallback, int maximum) {
    const char* text = std::getenv(name);
    if (text == nullptr || *text == '\0') return fallback;
    char* end = nullptr;
    const long value = std::strtol(text, &end, 10);
    if (end == text || *end != '\0' || value < 1) {
        throw std::runtime_error(std::string(name) + " must be a positive integer");
    }
    return static_cast<int>(std::min<long>(value, maximum));
}

inline int availableThreads() {
#ifdef _OPENMP
    return omp_get_max_threads();
#else
    return 1;
#endif
}

// Restricts the calling thread to the CPUs of one worker. Consecutive CPUs share a socket on the
// usual numbering. Does nothing if the workers do not fit on the CPUs this process may use.
inline void pinWorkerToCpus(int worker, int cpus_per_worker) {
    cpu_set_t allowed;
    CPU_ZERO(&allowed);
    if (sched_getaffinity(0, sizeof(allowed), &allowed) != 0) return;
    std::vector<int> cpus;
    for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
        if (CPU_ISSET(cpu, &allowed)) cpus.push_back(cpu);
    }
    const std::size_t first = static_cast<std::size_t>(worker) * static_cast<std::size_t>(cpus_per_worker);
    if (first + static_cast<std::size_t>(cpus_per_worker) > cpus.size()) return;
    cpu_set_t chosen;
    CPU_ZERO(&chosen);
    for (int offset = 0; offset < cpus_per_worker; ++offset) CPU_SET(cpus[first + offset], &chosen);
    sched_setaffinity(0, sizeof(chosen), &chosen);
}

inline Config configFromEnvironment(std::size_t job_count) {
    Config config;
    config.workers = positiveInteger("FHE_IMAGE_PARALLEL", 1, 64);
    config.workers = static_cast<int>(
        std::min<std::size_t>(static_cast<std::size_t>(config.workers), std::max<std::size_t>(job_count, 1)));
    if (config.workers > 1) {
        config.inner_threads = positiveInteger(
            "FHE_INNER_THREADS", std::max(1, availableThreads() / config.workers), 4096);
        const char* pin = std::getenv("FHE_WORKER_PIN");
        config.pin_workers = pin != nullptr && std::string(pin) == "1";
    }
    return config;
}

// Calls work(index) for every index in [0, count). With one worker this is a plain loop on the
// calling thread. Otherwise workers take the next unprocessed index, so images finish in any
// order. The first exception stops new work and is rethrown after all workers have joined.
template <typename Work>
void forEach(std::size_t count, const Config& config, Work&& work) {
    if (config.workers <= 1 || count <= 1) {
        for (std::size_t index = 0; index < count; ++index) work(index);
        return;
    }
    std::atomic<std::size_t> next{0};
    std::atomic<bool> stop{false};
    std::exception_ptr failure;
    std::mutex failure_mutex;
    auto body = [&](int worker) {
        if (config.pin_workers) pinWorkerToCpus(worker, std::max(config.inner_threads, 1));
#ifdef _OPENMP
        if (config.inner_threads > 0) omp_set_num_threads(config.inner_threads);
#endif
        while (!stop.load()) {
            const std::size_t index = next.fetch_add(1);
            if (index >= count) return;
            try {
                work(index);
            } catch (...) {
                std::lock_guard<std::mutex> lock(failure_mutex);
                if (!failure) failure = std::current_exception();
                stop.store(true);
            }
        }
    };
    std::vector<std::thread> threads;
    const std::size_t worker_count = std::min<std::size_t>(static_cast<std::size_t>(config.workers), count);
    threads.reserve(worker_count);
    for (std::size_t i = 0; i < worker_count; ++i) threads.emplace_back(body, static_cast<int>(i));
    for (auto& thread : threads) thread.join();
    if (failure) std::rethrow_exception(failure);
}

}  // namespace parallel_images

#endif
