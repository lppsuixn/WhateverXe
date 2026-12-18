#!/usr/bin/env python3
"""Reject native link training when the port's planned lane count is invalid."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'WhateverXe/kern_xe.cpp').read_text()
start = source.index('// Native linkTraining indexes fLinkTrainingDriveTable')
end = source.index('SYSLOG("igfx", "TGL330 port-training enter");', start)
guard = source[start:end]

fixture = r'''
#include "kern_edp_training_rate.hpp"
#include <cassert>
#include <cstdint>
#include <cstring>
constexpr uint32_t kIOReturnNotReady = 0xe00002d8U;
#define SYSLOG(...) ((void)0)
#define tglAUXRecord(...) ((void)0)
struct State { bool tglActive; } state, *callbackXE = &state;
uint32_t run(void *port) {
''' + guard + r'''
    return 0;
}
int main() {
    alignas(4) uint8_t port[0x128] {};
    state.tglActive = true;
    assert(run(nullptr) == 0);
    assert(run(port) == kIOReturnNotReady);
    const uint32_t invalid[] {0, 3, 5, 0xffffffffU};
    for (const auto value : invalid) {
        memcpy(port + EDPTrainingRate::NativePort::plannedLanes, &value, sizeof(value));
        assert(run(port) == kIOReturnNotReady);
    }
    const uint32_t valid[] {1, 2, 4};
    for (const auto value : valid) {
        memcpy(port + EDPTrainingRate::NativePort::plannedLanes, &value, sizeof(value));
        assert(run(port) == 0);
    }
    state.tglActive = false;
    memcpy(port + EDPTrainingRate::NativePort::plannedLanes, &invalid[0], sizeof(invalid[0]));
    assert(run(port) == 0);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'test.cpp'
    path.write_text(fixture)
    subprocess.run(['clang++', '-std=c++17', '-fsanitize=address,undefined',
                    '-I' + str(root/'WhateverXe'), str(path), '-o', str(Path(tmp)/'test')], check=True)
    subprocess.run([str(Path(tmp)/'test')], check=True)
