#include "kern_edp_training_rate.hpp"
#include <cassert>
#include <cstring>

int main() {
    alignas(4) uint8_t port[0x128] {};
    uint32_t lanes = 0xffffffffU;
    assert(!EDPTrainingRate::readPlannedLanes(nullptr, lanes));
    assert(lanes == 0);
    assert(EDPTrainingRate::readPlannedLanes(port, lanes));
    assert(lanes == 0);
    assert(!EDPTrainingRate::validLanes(lanes));

    const uint32_t invalid[] {0, 3, 5, 0xffffffffU};
    for (const auto value : invalid) {
        memcpy(port + EDPTrainingRate::NativePort::plannedLanes, &value, sizeof(value));
        assert(EDPTrainingRate::readPlannedLanes(port, lanes));
        assert(lanes == value);
        assert(!EDPTrainingRate::validLanes(lanes));
    }

    const uint32_t valid[] {1, 2, 4};
    for (const auto value : valid) {
        memcpy(port + EDPTrainingRate::NativePort::plannedLanes, &value, sizeof(value));
        assert(EDPTrainingRate::readPlannedLanes(port, lanes));
        assert(lanes == value);
        assert(EDPTrainingRate::validLanes(lanes));
    }
    return 0;
}
