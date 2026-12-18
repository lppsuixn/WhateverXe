//
//  kern_dynabook.hpp
//  WhateverXe
//
//  Dynabook G83/HS (Tiger Lake) display fixes reconstructed for 0.9.0+
//

#ifndef kern_dynabook_hpp
#define kern_dynabook_hpp

#include <IOKit/IOService.h>
#include <IOKit/pwr_mgt/RootDomain.h>
#include <Headers/kern_patcher.hpp>
#include <Headers/kern_mach.hpp>
#include <Headers/kern_util.hpp>
#include <kern/thread_call.h>
#include <libkern/libkern.h>

namespace DynabookTGL {

struct State {
	bool blFix {false};
	uint32_t blMin {0};
	uint32_t blMax {0};
	uint32_t cachedPeriod {0};
	uint32_t driverMax {0};

	bool hdmiSCDC {false};
	volatile uint32_t scdcLock {0};

	bool edpWakeCycle {false};
	bool lidRefresh {false};
	bool wakeCycleArmed {false};
	uint32_t wakeCycleCount {0};
	uint32_t lidRefreshCount {0};
	uint32_t lastTpWakes {0};
	uint32_t lastKbdWakes {0};
	thread_call_t lidWakeCall {nullptr};
	mach_vm_address_t orgFBPowerState {};

	mach_vm_address_t orgDisableCDClock {};
	mach_vm_address_t orgSetCDClock {};
	mach_vm_address_t orgProbeCDClock {};
};

} // namespace DynabookTGL

#endif /* kern_dynabook_hpp */
