// Checks the convolution helpers on a small CKKS context against a plaintext reference.
// The parameters are for testing only: HEStd_NotSet gives no security.

#include "ConvolutionHelpers.h"

#include "openfhe.h"

#include <cmath>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using namespace lbcrypto;
using Ctxt = Ciphertext<DCRTPoly>;

namespace {

constexpr int kSlots = 64;
constexpr int kImageWidth = 8;
constexpr double kTolerance = 1e-5;

// Same method names as ProfiledConvolutionContext, without the profiler.
struct TestContext {
    CryptoContext<DCRTPoly> context;

    auto EvalFastRotationPrecompute(const Ctxt& input) {
        return context->EvalFastRotationPrecompute(input);
    }
    template <typename Digits>
    Ctxt EvalFastRotation(const Ctxt& input, std::int32_t index, std::uint32_t order, const Digits& digits) {
        return context->EvalFastRotation(input, index, order, digits);
    }
    Ctxt EvalRotate(const Ctxt& input, std::int32_t index) { return context->EvalRotate(input, index); }
    Ctxt EvalAdd(const Ctxt& left, const Ctxt& right) { return context->EvalAdd(left, right); }
};

std::vector<double> rotated(const std::vector<double>& values, int index) {
    std::vector<double> result(values.size());
    const int size = static_cast<int>(values.size());
    for (int i = 0; i < size; ++i) result[i] = values[((i + index) % size + size) % size];
    return result;
}

std::vector<double> decryptValues(const CryptoContext<DCRTPoly>& context, const PrivateKey<DCRTPoly>& key,
                                  const Ctxt& ciphertext) {
    Plaintext plaintext;
    context->Decrypt(key, ciphertext, &plaintext);
    plaintext->SetLength(kSlots);
    return plaintext->GetRealPackedValue();
}

// Reports max absolute and relative slot errors; returns false above kTolerance.
bool matches(const std::string& name, const std::vector<double>& actual, const std::vector<double>& expected) {
    double max_absolute = 0.0;
    double max_relative = 0.0;
    for (std::size_t i = 0; i < expected.size(); ++i) {
        const double absolute = std::abs(actual.at(i) - expected[i]);
        max_absolute = std::max(max_absolute, absolute);
        if (std::abs(expected[i]) > 1e-9) max_relative = std::max(max_relative, absolute / std::abs(expected[i]));
    }
    std::cout << name << ": max_abs=" << max_absolute << " max_rel=" << max_relative << '\n';
    return max_absolute <= kTolerance;
}

bool testChannelOrder() {
    const std::vector<int> expected = {1, 2, 3, 0};
    return conv_helpers::channelOrder(4) == expected && conv_helpers::channelOrder(1) == std::vector<int>{0};
}

bool testKeyedCache() {
    conv_helpers::KeyedCache<int> cache;
    int builds = 0;
    const auto build = [&builds]() { return ++builds; };
    const bool reused = cache.getOrCreate("a", build) == 1 && cache.getOrCreate("a", build) == 1 &&
                        cache.getOrCreate("b", build) == 2 && cache.size() == 2;
    cache.clear();
    return reused && cache.size() == 0 && cache.getOrCreate("a", build) == 3;
}

}  // namespace

int main() {
    bool passed = testChannelOrder() && testKeyedCache();
    if (!passed) std::cerr << "Plain helper checks failed\n";

    CCParams<CryptoContextCKKSRNS> parameters;
    parameters.SetSecurityLevel(HEStd_NotSet);
    parameters.SetRingDim(1 << 10);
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
    // Exactly the rotations the server uses for this width, including the channel step.
    const std::int32_t step = -kSlots / 4;
    context->EvalRotateKeyGen(keys.secretKey, {1, -1, kImageWidth, -kImageWidth, step});

    std::vector<double> values(kSlots);
    for (int i = 0; i < kSlots; ++i) values[i] = (i - 30) / 64.0;
    const Ctxt input = context->Encrypt(keys.publicKey, context->MakeCKKSPackedPlaintext(values));
    TestContext test_context{context};

    const auto rotations = conv_helpers::kernelRotations(test_context, input, kImageWidth,
                                                         context->GetCyclotomicOrder());
    const std::vector<int> offsets = {-1 - kImageWidth, -kImageWidth, 1 - kImageWidth, -1, 0, 1,
                                      -1 + kImageWidth, kImageWidth, 1 + kImageWidth};
    passed = passed && rotations.size() == offsets.size();
    for (std::size_t i = 0; passed && i < offsets.size(); ++i) {
        passed = matches("kernel_" + std::to_string(i),
                         decryptValues(context, keys.secretKey, rotations[i]),
                         rotated(values, offsets[i])) && passed;
        passed = passed && rotations[i]->GetLevel() == input->GetLevel();
    }

    // Four channels of width 16 fill the 64 slots, which is the condition accumulateChannel needs.
    const int channels = 4;
    const int channel_width = -step;
    std::vector<Plaintext> masks;
    std::vector<double> expected(kSlots, 0.0);
    for (int channel = 0; channel < channels; ++channel) {
        std::vector<double> mask(kSlots, 0.0);
        for (int i = 0; i < channel_width; ++i) mask[i] = channel + 1.0;
        masks.push_back(context->MakeCKKSPackedPlaintext(mask));
        for (int i = 0; i < channel_width; ++i) {
            const int position = ((channel * step + i) % kSlots + kSlots) % kSlots;
            expected[position] = (channel + 1.0) * values[i];
        }
    }
    Ctxt total;
    for (const int channel : conv_helpers::channelOrder(channels)) {
        conv_helpers::accumulateChannel(test_context, total, context->EvalMult(input, masks[channel]), step);
    }
    passed = matches("accumulated_channels", decryptValues(context, keys.secretKey, total), expected) && passed;

    // A cached plaintext must stay valid when shared by several multiplications.
    const auto mask_values = masks[0]->GetCKKSPackedValue();
    const std::vector<double> first = decryptValues(context, keys.secretKey, context->EvalMult(input, masks[0]));
    const std::vector<double> second = decryptValues(context, keys.secretKey, context->EvalMult(input, masks[0]));
    passed = matches("shared_plaintext", second, first) && passed;
    passed = passed && masks[0]->GetCKKSPackedValue() == mask_values;

    std::cout << (passed ? "PASSED" : "FAILED") << '\n';
    return passed ? 0 : 1;
}
