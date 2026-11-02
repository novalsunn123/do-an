// Checks the per-image worker pool and that a shared CKKS context gives bit-identical ciphertexts
// when several images are processed at once. The parameters are for testing only.

#include "ConvolutionHelpers.h"
#include "ParallelImages.h"

#include "openfhe.h"
#include "ciphertext-ser.h"
#include "scheme/ckksrns/ckksrns-ser.h"
#include "key/key-ser.h"

#include <atomic>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace lbcrypto;
using Ctxt = Ciphertext<DCRTPoly>;

namespace {

constexpr int kSlots = 64;
constexpr int kImageWidth = 8;
constexpr int kImages = 12;

struct TestContext {
    CryptoContext<DCRTPoly> context;

    auto EvalFastRotationPrecompute(const Ctxt& input) { return context->EvalFastRotationPrecompute(input); }
    template <typename Digits>
    Ctxt EvalFastRotation(const Ctxt& input, std::int32_t index, std::uint32_t order, const Digits& digits) {
        return context->EvalFastRotation(input, index, order, digits);
    }
    Ctxt EvalRotate(const Ctxt& input, std::int32_t index) { return context->EvalRotate(input, index); }
    Ctxt EvalAdd(const Ctxt& left, const Ctxt& right) { return context->EvalAdd(left, right); }
};

std::string bytesOf(const Ctxt& ciphertext) {
    std::ostringstream out;
    Serial::Serialize(ciphertext, out, SerType::BINARY);
    return out.str();
}

bool testWorkerPool() {
    bool passed = true;
    for (const int workers : {1, 3, 8}) {
        parallel_images::Config config;
        config.workers = workers;
        config.inner_threads = 1;
        std::vector<std::atomic<int>> visits(50);
        parallel_images::forEach(visits.size(), config, [&](std::size_t index) { ++visits[index]; });
        for (auto& count : visits) passed = passed && count.load() == 1;
    }

    parallel_images::Config config;
    config.workers = 4;
    config.inner_threads = 1;
    bool rethrown = false;
    try {
        parallel_images::forEach(20, config, [](std::size_t index) {
            if (index == 7) throw std::runtime_error("expected failure");
        });
    } catch (const std::runtime_error& error) {
        rethrown = std::string(error.what()) == "expected failure";
    }
    if (!rethrown) std::cerr << "Worker exception was not rethrown\n";
    return passed && rethrown;
}

bool testConfiguration() {
    unsetenv("FHE_IMAGE_PARALLEL");
    unsetenv("FHE_INNER_THREADS");
    bool passed = parallel_images::configFromEnvironment(10).workers == 1;
    setenv("FHE_IMAGE_PARALLEL", "4", 1);
    setenv("FHE_INNER_THREADS", "3", 1);
    auto config = parallel_images::configFromEnvironment(10);
    passed = passed && config.workers == 4 && config.inner_threads == 3;
    config = parallel_images::configFromEnvironment(2);  // never more workers than images
    passed = passed && config.workers == 2;
    setenv("FHE_IMAGE_PARALLEL", "0", 1);
    bool rejected = false;
    try {
        parallel_images::configFromEnvironment(10);
    } catch (const std::runtime_error&) {
        rejected = true;
    }
    unsetenv("FHE_IMAGE_PARALLEL");
    unsetenv("FHE_INNER_THREADS");
    return passed && rejected;
}

bool testSharedCache() {
    conv_helpers::KeyedCache<int> cache;
    std::atomic<int> builds{0};
    std::vector<int> seen(64, 0);
    parallel_images::Config config;
    config.workers = 8;
    config.inner_threads = 1;
    parallel_images::forEach(seen.size(), config, [&](std::size_t index) {
        seen[index] = cache.getOrCreate("key", [&] { return ++builds; });
    });
    bool same = true;
    for (const int value : seen) same = same && value == seen[0];
    return same && cache.size() == 1;
}

}  // namespace

int main() {
    bool passed = testWorkerPool();
    passed = testConfiguration() && passed;
    passed = testSharedCache() && passed;
    if (!passed) std::cerr << "Plain worker-pool checks failed\n";

    CCParams<CryptoContextCKKSRNS> parameters;
    parameters.SetSecurityLevel(HEStd_NotSet);
    parameters.SetRingDim(1 << 11);
    parameters.SetBatchSize(kSlots);
    parameters.SetMultiplicativeDepth(3);
    parameters.SetScalingModSize(45);
    parameters.SetFirstModSize(50);
    parameters.SetScalingTechnique(FLEXIBLEAUTO);
    CryptoContext<DCRTPoly> context = GenCryptoContext(parameters);
    context->Enable(PKE);
    context->Enable(KEYSWITCH);
    context->Enable(LEVELEDSHE);
    const auto keys = context->KeyGen();
    context->EvalMultKeyGen(keys.secretKey);
    const std::int32_t step = -kSlots / 4;
    context->EvalRotateKeyGen(keys.secretKey, {1, -1, kImageWidth, -kImageWidth, step});

    std::vector<Ctxt> inputs;
    for (int image = 0; image < kImages; ++image) {
        std::vector<double> values(kSlots);
        for (int i = 0; i < kSlots; ++i) values[i] = ((i * (image + 3)) % 17 - 8) / 16.0;
        inputs.push_back(context->Encrypt(keys.publicKey, context->MakeCKKSPackedPlaintext(values)));
    }

    // One shared plaintext cache, as the server uses, filled concurrently by the workers.
    conv_helpers::KeyedCache<Plaintext> plaintexts;
    TestContext test_context{context};
    const auto process = [&](std::size_t image) {
        const Plaintext mask = plaintexts.getOrCreate("mask", [&] {
            std::vector<double> mask(kSlots, 0.0);
            for (int i = 0; i < -step; ++i) mask[i] = 0.5 + i / 64.0;
            return context->MakeCKKSPackedPlaintext(mask);
        });
        const auto rotations = conv_helpers::kernelRotations(test_context, inputs[image], kImageWidth,
                                                             context->GetCyclotomicOrder());
        Ctxt total;
        for (const int channel : conv_helpers::channelOrder(4)) {
            conv_helpers::accumulateChannel(test_context, total,
                                            context->EvalMult(rotations[channel % rotations.size()], mask), step);
        }
        return total;
    };

    std::vector<std::string> sequential(kImages), concurrent(kImages);
    for (int image = 0; image < kImages; ++image) sequential[image] = bytesOf(process(image));

    parallel_images::Config config;
    config.workers = 4;
    config.inner_threads = 2;
    parallel_images::forEach(kImages, config, [&](std::size_t image) { concurrent[image] = bytesOf(process(image)); });

    int different = 0;
    for (int image = 0; image < kImages; ++image) different += sequential[image] != concurrent[image];
    std::cout << "images: " << kImages << ", ciphertexts that differ from the sequential run: " << different << '\n';
    passed = passed && different == 0;

    std::cout << (passed ? "PASSED" : "FAILED") << '\n';
    return passed ? 0 : 1;
}
