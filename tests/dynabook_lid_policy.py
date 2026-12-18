#!/usr/bin/env python3
"""Lid refresh may only notify clamshell-open when the physical lid is open."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'WhateverXe/kern_dynabook_tgl.inc').read_text()
start = source.index('inline bool dynabookShouldRefreshClamshell(')
helper = source[start:source.index('\n}\n', start) + 3]
assert 'dynabookLidIsOpen()' in source, 'worker must verify the physical lid state'
assert 'dynabookShouldRefreshClamshell(inputWoke, closed, dynabookLidIsOpen())' in source
assert 'evaluateInteger("_LID"' in source
assert 'AppleClamshellState' in source and 'kIOPMClamshellOpened' in source

fixture = '#include <cassert>\n' + helper + r'''
int main() {
    for (unsigned mask = 0; mask < 8; ++mask) {
        const bool inputWoke = mask & 1;
        const bool clamshellClosed = mask & 2;
        const bool lidOpen = mask & 4;
        assert(dynabookShouldRefreshClamshell(inputWoke, clamshellClosed, lidOpen) ==
            (inputWoke && clamshellClosed && lidOpen));
    }
    // A stuck closed property while the physical lid is genuinely closed must
    // not be converted into a synthetic clamshell-open notification.
    assert(!dynabookShouldRefreshClamshell(true, true, false));
    assert(dynabookShouldRefreshClamshell(true, true, true));
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'test.cpp'
    path.write_text(fixture)
    subprocess.run(['clang++', '-std=c++17', '-fsanitize=address,undefined', str(path), '-o', str(Path(tmp)/'test')], check=True)
    subprocess.run([str(Path(tmp)/'test')], check=True)
