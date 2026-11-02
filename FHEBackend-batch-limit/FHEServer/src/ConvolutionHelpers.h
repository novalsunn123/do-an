#ifndef FHESERVER_CONVOLUTION_HELPERS_H
#define FHESERVER_CONVOLUTION_HELPERS_H

#include <cstdint>
#include <mutex>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace conv_helpers {

// Returns the 3x3 neighbourhood of a packed image in row order: top-left, top, top-right,
// left, centre, right, bottom-left, bottom, bottom-right.
//
// Each rotation by -1, +1, -width and +width is computed once, and each corner reuses the
// matching left or right ciphertext through hoisting, so one convolution needs 3 digit
// decompositions and 8 fast rotations. Only rotations by +-1 and +-width are used, and none of
// them consumes a level.
template <typename Context, typename Ciphertext>
std::vector<Ciphertext> kernelRotations(Context& context, const Ciphertext& in, std::int32_t width,
                                        std::uint32_t cyclotomic_order) {
    const auto digits = context.EvalFastRotationPrecompute(in);
    const Ciphertext left = context.EvalFastRotation(in, -1, cyclotomic_order, digits);
    const Ciphertext right = context.EvalFastRotation(in, 1, cyclotomic_order, digits);
    const Ciphertext top = context.EvalFastRotation(in, -width, cyclotomic_order, digits);
    const Ciphertext bottom = context.EvalFastRotation(in, width, cyclotomic_order, digits);

    const auto left_digits = context.EvalFastRotationPrecompute(left);
    const auto right_digits = context.EvalFastRotationPrecompute(right);
    return {
        context.EvalFastRotation(left, -width, cyclotomic_order, left_digits),
        top,
        context.EvalFastRotation(right, -width, cyclotomic_order, right_digits),
        left,
        in,
        right,
        context.EvalFastRotation(left, width, cyclotomic_order, left_digits),
        bottom,
        context.EvalFastRotation(right, width, cyclotomic_order, right_digits),
    };
}

// Channel visit order for accumulateChannel: 1, 2, ..., channels - 1, 0.
inline std::vector<int> channelOrder(int channels) {
    std::vector<int> order;
    order.reserve(static_cast<std::size_t>(channels));
    for (int channel = 1; channel < channels; ++channel) order.push_back(channel);
    order.push_back(0);
    return order;
}

// Horner step that places channel j at slot offset j * step, modulo channels * |step|.
//
// It must be called in channelOrder. Channel j then receives channels - j rotations and channel 0
// receives none. This needs channels * |step| to equal the ciphertext's slot count, because a
// rotation by the whole period leaves periodic slots unchanged, so channel 0 lands where it would
// after a full cycle while saving that final rotation.
template <typename Context, typename Ciphertext>
void accumulateChannel(Context& context, Ciphertext& total, const Ciphertext& channel,
                       std::int32_t step) {
    total = total ? context.EvalAdd(context.EvalRotate(total, step), channel) : channel;
}

// String-keyed cache of values that are expensive to build. Safe to call from several threads:
// the builder runs outside the lock, and if two threads build the same key the first one stored
// wins, so every caller sees one value per key. clear() must not race with getOrCreate().
template <typename Value>
class KeyedCache {
public:
    template <typename Builder>
    Value getOrCreate(const std::string& key, Builder&& build) {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            const auto found = entries_.find(key);
            if (found != entries_.end()) return found->second;
        }
        Value built = std::forward<Builder>(build)();
        std::lock_guard<std::mutex> lock(mutex_);
        return entries_.emplace(key, std::move(built)).first->second;
    }

    void clear() {
        std::lock_guard<std::mutex> lock(mutex_);
        entries_.clear();
    }
    std::size_t size() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return entries_.size();
    }

private:
    mutable std::mutex mutex_;
    std::unordered_map<std::string, Value> entries_;
};

}  // namespace conv_helpers

#endif
