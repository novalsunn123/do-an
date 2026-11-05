#ifndef FHESERVER_RELU_SCALES_H
#define FHESERVER_RELU_SCALES_H

#include <array>
#include <cstdlib>
#include <stdexcept>
#include <string>

// Scale s of each of the 19 ReLUs: the server computes relu(x) as (1/s) * P(s*x) on [-1, 1], so s
// divides the approximation and bootstrap error going out of the ReLU. Order: stem, then conv1 and
// residual of each block of layer1, layer2 and layer3.
//
// FHE_RELU_SCALES=tuned     0.80 / (largest |pre-ReLU| of the training set), from
//                           LowMemoryFHEWeaponResNet20_v1/training/tune_relu_scales.py (default)
// FHE_RELU_SCALES=original  values inherited from the CIFAR-10 circuit. Some training images leave
//                           [-1, 1] with these (layer2.1.conv1 reaches 1.20).
namespace relu_scales {

constexpr int kCount = 19;
using Table = std::array<double, kCount>;

inline const Table kOriginal = {0.90, 1.00, 0.52, 0.55, 0.36, 0.63, 0.42, 0.57, 0.40, 0.76, 0.37, 0.63, 0.25,
                                0.63, 0.40, 0.57, 0.33, 0.69, 0.10};
inline const Table kTuned = {0.9040, 0.8264, 0.7955, 0.6257, 0.7236, 0.8728, 0.7996, 0.5465, 0.5984, 0.5075, 0.4734, 0.4286, 0.4195, 0.6313, 0.5366, 0.4403, 0.5763, 0.5412, 0.4891};

inline const Table& active() {
    static const Table& table = []() -> const Table& {
        const char* name = std::getenv("FHE_RELU_SCALES");
        if (name == nullptr || *name == '\0' || std::string(name) == "tuned") return kTuned;
        if (std::string(name) == "original") return kOriginal;
        throw std::runtime_error("FHE_RELU_SCALES must be original or tuned");
    }();
    return table;
}

inline double get(int index) { return active().at(static_cast<std::size_t>(index)); }

// Index of one ReLU. stage is 1 to 3, block is 1 to 3, part is 1 for conv1 and 2 for the residual.
inline double at(int stage, int block, int part) {
    return get(1 + (stage - 1) * 6 + (block - 1) * 2 + (part - 1));
}

}  // namespace relu_scales

#endif
