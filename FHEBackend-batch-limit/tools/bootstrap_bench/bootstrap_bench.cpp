// Times one CKKS bootstrap and related operations with the parameters of experiment 1
// (ring 2^16, firstMod 52, scale 48, dnum 2, level budget {3,3}), so two OpenFHE versions can be
// compared on the same machine. Keys are generated here and are for this benchmark only.
//
// Usage: bootstrap_bench <sparse|encapsulated> <slots> <concurrent-images> <threads-each> [repeats]
//   sparse        SPARSE_TERNARY, as the project uses today
//   encapsulated  SPARSE_ENCAPSULATED (OpenFHE 1.6.0 only)

#include "openfhe.h"

#include <omp.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

using namespace lbcrypto;

namespace {

double secondsSince(std::chrono::steady_clock::time_point start) {
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}


}  // namespace

int main(int argc, char** argv) {
    if (argc < 5) {
        std::cerr << "Usage: bootstrap_bench <sparse|encapsulated> <slots> <images> <threads-each> [repeats]\n";
        return 2;
    }
    const std::string mode = argv[1];
    const uint32_t slots = static_cast<uint32_t>(std::stoul(argv[2]));
    const int images = std::stoi(argv[3]);
    const int threads_each = std::stoi(argv[4]);
    const int repeats = argc > 5 ? std::stoi(argv[5]) : 3;

    const char* levels_text = std::getenv("BENCH_LEVELS");
    const uint32_t kLevelsAfterBootstrap = levels_text != nullptr ? std::stoi(levels_text) : 9;  // get_relu_depth(59) + 3
    const char* scale_text = std::getenv("BENCH_SCALE");
    const uint32_t scale_bits = scale_text != nullptr ? std::stoi(scale_text) : 48;
    SecretKeyDist distribution = SPARSE_TERNARY;
#ifdef FHE_V16
    if (mode == "encapsulated") distribution = SPARSE_ENCAPSULATED;
#else
    if (mode != "sparse") {
        std::cerr << "This OpenFHE version only supports the sparse mode here\n";
        return 2;
    }
#endif

    const std::vector<uint32_t> level_budget = {3, 3};
    CCParams<CryptoContextCKKSRNS> parameters;
    parameters.SetSecretKeyDist(distribution);
    parameters.SetSecurityLevel(HEStd_128_classic);
    const char* dnum_text = std::getenv("BENCH_DNUM");
    parameters.SetNumLargeDigits(dnum_text != nullptr ? std::stoi(dnum_text) : 2);
    const char* first_mod_text = std::getenv("BENCH_FIRST_MOD");
    const uint32_t first_mod = first_mod_text != nullptr ? std::stoi(first_mod_text) : 52;
    parameters.SetRingDim(1 << 16);
    parameters.SetBatchSize(slots);
    parameters.SetScalingModSize(scale_bits);
    parameters.SetScalingTechnique(FLEXIBLEAUTO);
    parameters.SetFirstModSize(first_mod);
#ifdef FHE_V16
    const uint32_t depth = kLevelsAfterBootstrap + FHECKKSRNS::GetBootstrapDepth(level_budget, distribution);
#else
    const uint32_t depth = kLevelsAfterBootstrap + FHECKKSRNS::GetBootstrapDepth(8, level_budget, distribution);
#endif
    parameters.SetMultiplicativeDepth(depth);

    omp_set_num_threads(std::max(16, threads_each));
    auto context = GenCryptoContext(parameters);
    context->Enable(PKE);
    context->Enable(KEYSWITCH);
    context->Enable(LEVELEDSHE);
    context->Enable(ADVANCEDSHE);
    context->Enable(FHE);

    const auto rns = std::dynamic_pointer_cast<CryptoParametersRNS>(context->GetCryptoParameters());
    const auto log_q = rns->GetElementParams()->GetModulus().GetMSB();
    const auto log_qp = rns->GetParamsQP()->GetModulus().GetMSB();
    std::cout << "log2_Q " << log_q << " log2_QP " << log_qp << " ring " << context->GetRingDimension()
              << " digits " << rns->GetNumPartQ() << std::endl;
    if (std::getenv("BENCH_PARAMS_ONLY") != nullptr) return 0;

    auto started = std::chrono::steady_clock::now();
    auto keys = context->KeyGen();
    context->EvalMultKeyGen(keys.secretKey);
    context->EvalBootstrapSetup(level_budget, {0, 0}, slots);
    context->EvalBootstrapKeyGen(keys.secretKey, slots);
    context->EvalRotateKeyGen(keys.secretKey, {1, -1});
    const double setup_seconds = secondsSince(started);

    std::vector<double> values(slots);
    for (uint32_t i = 0; i < slots; ++i) values[i] = std::sin(0.01 * i) * 0.8;
    const uint32_t input_level = depth - 2;
    auto plaintext = context->MakeCKKSPackedPlaintext(values, 1, input_level, nullptr, slots);
    auto input = context->Encrypt(keys.publicKey, plaintext);

    std::cout << "version " << GetOPENFHEVersion() << " mode " << mode << " slots " << slots << " images "
              << images << " threads_each " << threads_each << " depth " << depth << " towers "
              << input->GetElements()[0].GetNumOfElements() << " setup_keygen_s " << setup_seconds << std::endl;

    for (int repeat = 0; repeat < repeats; ++repeat) {
        std::vector<Ciphertext<DCRTPoly>> outputs(images);
        std::vector<std::thread> workers;
        std::vector<double> durations(images, 0.0);
        const auto batch_started = std::chrono::steady_clock::now();
        for (int image = 0; image < images; ++image) {
            workers.emplace_back([&, image] {
                omp_set_num_threads(threads_each);
                const auto one = std::chrono::steady_clock::now();
                outputs[image] = context->EvalBootstrap(input);
                durations[image] = secondsSince(one);
            });
        }
        for (auto& worker : workers) worker.join();
        const double wall = secondsSince(batch_started);
        double total = 0.0;
        for (const double d : durations) total += d;

        Plaintext decrypted;
        context->Decrypt(keys.secretKey, outputs[0], &decrypted);
        decrypted->SetLength(slots);
        const auto result = decrypted->GetRealPackedValue();
        double max_error = 0.0;
        for (uint32_t i = 0; i < slots; ++i) max_error = std::max(max_error, std::fabs(result[i] - values[i]));
        std::cout << "bootstrap repeat " << repeat << " wall_s " << wall << " mean_per_image_s " << total / images
                  << " levels_left " << (depth - outputs[0]->GetLevel()) << " max_error " << max_error
                  << " precision_bits " << -std::log2(max_error) << std::endl;
    }

    // Everyday operations at the level a convolution runs at.
    omp_set_num_threads(threads_each);
    auto low = context->MakeCKKSPackedPlaintext(values, 1, depth - kLevelsAfterBootstrap, nullptr, slots);
    auto ciphertext = context->Encrypt(keys.publicKey, low);
    auto op_started = std::chrono::steady_clock::now();
    for (int i = 0; i < 20; ++i) context->EvalRotate(ciphertext, 1);
    const double rotate = secondsSince(op_started) / 20;
    op_started = std::chrono::steady_clock::now();
    for (int i = 0; i < 200; ++i) context->EvalMult(ciphertext, low);
    const double mult_plain = secondsSince(op_started) / 200;
    op_started = std::chrono::steady_clock::now();
    context->EvalChebyshevFunction([](double x) -> double { return x < 0 ? 0 : x; }, ciphertext, -1, 1, 59);
    const double relu = secondsSince(op_started);
    std::cout << "ops threads " << threads_each << " rotate_s " << rotate << " mult_plain_s " << mult_plain
              << " relu59_s " << relu << std::endl;
    return 0;
}
