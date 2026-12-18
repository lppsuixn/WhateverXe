#!/usr/bin/env python3
"""SCDC I2C requests keep the native IOI2CRequest ABI and direction fields."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'WhateverXe/kern_dynabook_tgl.inc').read_text()
start = source.index('uint32_t XE::tglSCDCTransfer(')
brace = source.index('{', start)
body = source[brace:source.index('\n}\n', brace) + 3]

fixture = r'''
#include <cassert>
#include <cstdint>
#include <cstring>
using vm_address_t = uintptr_t;
enum { kIOI2CUseSubAddressCommFlag = 2, kIOI2CSimpleTransactionType = 1 };
#pragma pack(push, 4)
struct IOI2CRequest {
    uint32_t sendTransactionType, replyTransactionType;
    uint32_t sendAddress, replyAddress;
    uint8_t sendSubAddress, replySubAddress, reservedA[2];
    uint64_t minReplyDelay;
    int32_t result;
    uint32_t commFlags;
    uint32_t padA, sendBytes;
    uint32_t reservedB[2];
    uint32_t padB, replyBytes;
    void *completion;
    vm_address_t sendBuffer, replyBuffer;
    uint32_t reservedC[10];
};
#pragma pack(pop)
struct State {
    uint32_t (*orgTGLGMBus)(void *, uint32_t, uint32_t, void *);
} state, *callbackXE = &state;
static IOI2CRequest seen {};
static void *seenController;
static uint32_t seenBus, seenSpeed, gmReturn;
static bool gmSetResult;
static int32_t gmResult;
static uint32_t wrapTGLGMBus(void *controller, uint32_t bus, uint32_t speed, void *request) {
    seenController = controller; seenBus = bus; seenSpeed = speed;
    auto *req = static_cast<IOI2CRequest *>(request);
    seen = *req;
    if (gmSetResult && req) req->result = gmResult;
    return gmReturn;
}
#define FunctionCast(f, p) reinterpret_cast<decltype(&f)>(p)
uint32_t run(void *controller, uint32_t bus, uint8_t &val, bool write) ''' + body + r'''

int main() {
    static_assert(sizeof(IOI2CRequest) == 0x7c, "native request ABI");
    state.orgTGLGMBus = &wrapTGLGMBus;
    uint8_t val = 0x5a;
    int controller = 0;
    memset(&seen, 0, sizeof(seen)); seenController = nullptr; seenBus = seenSpeed = 0;
    gmReturn = 0; gmSetResult = false;
    assert(run(&controller, 2, val, true) == 0);
    assert(seenController == &controller && seenBus == 2 && seenSpeed == 0);
    assert(seen.commFlags == kIOI2CUseSubAddressCommFlag);
    assert(seen.sendTransactionType == kIOI2CSimpleTransactionType && seen.replyTransactionType == 0);
    assert(seen.sendAddress == 0xa8 && seen.replyAddress == 0);
    assert(seen.sendSubAddress == 0x20 && seen.replySubAddress == 0);
    assert(seen.sendBytes == 1 && seen.replyBytes == 0);
    assert(seen.sendBuffer == reinterpret_cast<vm_address_t>(&val) && seen.replyBuffer == 0);

    memset(&seen, 0, sizeof(seen));
    assert(run(&controller, 2, val, false) == 0);
    assert(seen.commFlags == kIOI2CUseSubAddressCommFlag);
    assert(seen.replyTransactionType == kIOI2CSimpleTransactionType && seen.sendTransactionType == 0);
    assert(seen.replyAddress == 0xa8 && seen.sendAddress == 0);
    assert(seen.replySubAddress == 0x20 && seen.sendSubAddress == 0);
    assert(seen.replyBytes == 1 && seen.sendBytes == 0);
    assert(seen.replyBuffer == reinterpret_cast<vm_address_t>(&val) && seen.sendBuffer == 0);

    gmReturn = 0xe00002c7; gmSetResult = false;
    assert(run(&controller, 2, val, true) == 0xe00002c7);
    gmReturn = 0; gmSetResult = true; gmResult = 0xe00002bc;
    assert(run(&controller, 2, val, false) == 0xe00002bc);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'test.cpp'
    path.write_text(fixture)
    subprocess.run(['clang++', '-std=c++17', '-fsanitize=address,undefined', str(path), '-o', str(Path(tmp)/'test')], check=True)
    subprocess.run([str(Path(tmp)/'test')], check=True)
