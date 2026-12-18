#!/usr/bin/env python3
"""Lid refresh uses internal keyboard/trackpad wake, not the stale ACPI _LID."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'WhateverXe/kern_dynabook_tgl.inc').read_text()
start = source.index('inline bool dynabookShouldRefreshClamshell(')
helper = source[start:source.index('\n}\n', start) + 3]
assert 'dynabookShouldRefreshClamshell(inputWoke, closed)' in source
assert 'dynabookLidIsOpen' not in source
assert 'evaluateInteger("_LID"' not in source
assert 'AppleClamshellState' in source and 'kIOPMClamshellOpened' in source

fixture = '#include <cassert>\n' + helper + r'''
int main() {
    for (unsigned mask = 0; mask < 4; ++mask) {
        const bool inputWoke = mask & 1;
        const bool clamshellClosed = mask & 2;
        assert(dynabookShouldRefreshClamshell(inputWoke, clamshellClosed) ==
            (inputWoke && clamshellClosed));
    }
    // The firmware _LID can stay closed after a Deep Idle sleep when the EC
    // query is missed. The workaround treats internal keyboard/trackpad input
    // as open-lid evidence, so the refresh must not consult _LID and suppress
    // itself. This can also fire for a trackpad click with the lid closed.
    assert(dynabookShouldRefreshClamshell(true, true));
    // A non-input wake with the clamshell property still closed must not be
    // converted into a synthetic clamshell-open notification.
    assert(!dynabookShouldRefreshClamshell(false, true));
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'test.cpp'
    path.write_text(fixture)
    subprocess.run(['clang++', '-std=c++17', '-fsanitize=address,undefined', str(path), '-o', str(Path(tmp)/'test')], check=True)
    subprocess.run([str(Path(tmp)/'test')], check=True)
