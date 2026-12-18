//
//  kern_dynabook_tgl.inc
//  WhateverXe
//
//  Dynabook G83/HS (Tiger Lake) display fixes:
//  -wex-hdmi-clock600, -wex-hdmi-scdc-write, -wex-cdclk-sanitize, -wex-blfix/-wex-blmin/-wex-blmax
//

#include <IOKit/acpi/IOACPIPlatformDevice.h>
#include <IOKit/acpi/IOACPITypes.h>
#include <IOKit/i2c/IOI2CInterface.h>

namespace {

inline bool dynabookShouldRefreshClamshell(bool inputWoke, bool clamshellClosed, bool lidOpen) {
	return inputWoke && clamshellClosed && lidOpen;
}

inline bool dynabookLidIsOpen() {
	auto matching = IOService::serviceMatching("AppleACPILid");
	if (!matching) return false;
	auto services = IOService::getMatchingServices(matching);
	matching->release();
	if (!services) return false;
	bool evaluated = false;
	bool open = false;
	while (auto object = services->getNextObject()) {
		auto service = OSDynamicCast(IOService, object);
		if (!service) continue;
		auto device = OSDynamicCast(IOACPIPlatformDevice, service->getProvider());
		UInt32 lid = 0;
		if (device && device->evaluateInteger("_LID", &lid) == kIOReturnSuccess) {
			open = lid != 0;
			evaluated = true;
			break;
		}
	}
	services->release();
	return evaluated && open;
}

inline void readInputWakeCounts(uint32_t &tpWakes, uint32_t &kbdWakes) {
	tpWakes = 0;
	kbdWakes = 0;
	auto root = IORegistryEntry::getRegistryRoot();
	if (!root) return;
	auto obj = root->copyProperty("DeepIdleInputWake");
	if (!obj) return;
	if (auto dict = OSDynamicCast(OSDictionary, obj)) {
		if (auto tp = OSDynamicCast(OSNumber, dict->getObject("TpUserWakes"))) {
			tpWakes = tp->unsigned32BitValue();
		}
		if (auto kbd = OSDynamicCast(OSNumber, dict->getObject("KbdUserWakes"))) {
			kbdWakes = kbd->unsigned32BitValue();
		}
	}
	obj->release();
}

inline void dynabookPatchBytes(void *dst, const void *src, size_t len) {
	if (MachInfo::setKernelWriting(true, KernelPatcher::kernelWriteLock) == KERN_SUCCESS) {
		lilu_os_memcpy(dst, src, len);
		MachInfo::setKernelWriting(false, KernelPatcher::kernelWriteLock);
	}
}

} // namespace

void XE::dynabookLidWakeWorker(thread_call_param_t param0, thread_call_param_t) {
	auto self = static_cast<XE *>(param0);
	if (!self || !self->dynabookTGL.lidRefresh) return;

	uint32_t tpNow = 0, kbdNow = 0;
	readInputWakeCounts(tpNow, kbdNow);
	const bool inputWoke = tpNow > __atomic_load_n(&self->dynabookTGL.lastTpWakes, __ATOMIC_ACQUIRE) ||
		kbdNow > __atomic_load_n(&self->dynabookTGL.lastKbdWakes, __ATOMIC_ACQUIRE);
	__atomic_store_n(&self->dynabookTGL.lastTpWakes, tpNow, __ATOMIC_RELEASE);
	__atomic_store_n(&self->dynabookTGL.lastKbdWakes, kbdNow, __ATOMIC_RELEASE);

	if (!inputWoke) return;
	auto pmRoot = IOService::getPMRootDomain();
	if (!pmRoot) return;
	auto prop = pmRoot->copyProperty("AppleClamshellState");
	const bool closed = (prop == kOSBooleanTrue);
	if (prop) prop->release();

	if (!closed) return;
	if (dynabookShouldRefreshClamshell(inputWoke, closed, dynabookLidIsOpen())) {
		pmRoot->receivePowerNotification(kIOPMClamshellOpened);
		if (auto root = IORegistryEntry::getRegistryRoot()) {
			root->setProperty("DynabookLidRefreshCount", ++self->dynabookTGL.lidRefreshCount, 32);
		}
	}
}

void XE::scheduleLidWakeWorker(XE *self) {
	if (self && self->dynabookTGL.lidRefresh && self->dynabookTGL.lidWakeCall) {
		uint64_t deadline = 0;
		clock_interval_to_deadline(50, kMillisecondScale, &deadline);
		thread_call_enter_delayed(self->dynabookTGL.lidWakeCall, deadline);
	}
}

void XE::installDynabookDisplayFixes(KernelPatcher &patcher, size_t index, mach_vm_address_t address, size_t size) {
	// 1. -wex-hdmi-clock600: raise 300 MHz TMDS limit to 600 MHz when getOnlineInfo layout matches
	if (checkKernelArgument("-wex-hdmi-clock600")) {
		static const uint8_t findA[28] {
			0x83, 0xf9, 0x02, 0x75, 0x64, 0x48, 0xff, 0x05, 0xbf, 0xb2, 0x0a, 0x00, 0x48, 0xc7,
			0x83, 0x68, 0x43, 0x00, 0x00, 0x00, 0xa3, 0xe1, 0x11, 0xe9, 0xad, 0x02, 0x00, 0x00
		};
		static const uint8_t repA[28] {
			0x83, 0xf9, 0x02, 0x75, 0x64, 0x48, 0xff, 0x05, 0xbf, 0xb2, 0x0a, 0x00, 0x48, 0xc7,
			0x83, 0x68, 0x43, 0x00, 0x00, 0x00, 0x46, 0xc3, 0x23, 0xe9, 0xad, 0x02, 0x00, 0x00
		};
		static const uint8_t findB[19] {
			0xb9, 0x00, 0xa3, 0xe1, 0x11, 0x4c, 0x8d, 0xab, 0x68, 0x43, 0x00, 0x00, 0x48, 0x89,
			0x8b, 0x68, 0x43, 0x00, 0x00
		};
		static const uint8_t repB[19] {
			0xb9, 0x00, 0x46, 0xc3, 0x23, 0x4c, 0x8d, 0xab, 0x68, 0x43, 0x00, 0x00, 0x48, 0x89,
			0x8b, 0x68, 0x43, 0x00, 0x00
		};
		bool applied = false;
		auto onlineFn = patcher.solveSymbol<mach_vm_address_t>(
			index, "__ZN21AppleIntelFramebuffer13getOnlineInfoEP21AppleIntelDisplayPathPhS2_", address, size);
		patcher.clearError();
		if (onlineFn == address + 0x2E232 && size >= 0x2E981) {
			auto ptrA = reinterpret_cast<uint8_t *>(address + 0x2E76D);
			auto ptrB = reinterpret_cast<uint8_t *>(address + 0x2E96D);
			if (!memcmp(ptrA, findA, sizeof(findA)) && !memcmp(ptrB, findB, sizeof(findB))) {
				dynabookPatchBytes(ptrA, repA, sizeof(repA));
				dynabookPatchBytes(ptrB, repB, sizeof(repB));
				applied = true;
			} else {
				DBGLOG("igfx", "Dynabook HDMI clock limit remains unqualified");
			}
		} else {
			DBGLOG("igfx", "Dynabook HDMI clock limit remains unqualified");
		}
		IORegistryEntry::getRegistryRoot()->setProperty("DynabookHDMIClock600Ready", applied);
	}

	// 2. -wex-hdmi-scdc-write
	dynabookTGL.hdmiSCDC = checkKernelArgument("-wex-hdmi-scdc-write") && orgTGLGMBus != 0;

	// 3. -wex-cdclk-sanitize
	if (checkKernelArgument("-wex-cdclk-sanitize") && orgTGLRegisterRead != 0) {
		dynabookTGL.orgDisableCDClock = patcher.solveSymbol<mach_vm_address_t>(
			index, "__ZN31AppleIntelFramebufferController14disableCDClockEv", address, size);
		patcher.clearError();
		dynabookTGL.orgSetCDClock = patcher.solveSymbol<mach_vm_address_t>(
			index, "__ZN31AppleIntelFramebufferController19setCDClockFrequencyEy", address, size);
		patcher.clearError();
		if (dynabookTGL.orgDisableCDClock && dynabookTGL.orgSetCDClock) {
			KernelPatcher::RouteRequest route(
				"__ZN31AppleIntelFramebufferController21probeCDClockFrequencyEv",
				wrapTGLCDClockProbe, dynabookTGL.orgProbeCDClock);
			patcher.routeMultiple(index, &route, 1, address, size);
			patcher.clearError();
		}
	}

	// 4. -wex-blfix / -wex-blmax / -wex-blmin
	if (checkKernelArgument("-wex-blfix") && orgTGLRegisterRead != 0 && orgTGLRegisterWrite != 0) {
		dynabookTGL.blFix = true;
		uint32_t val = 0;
		if (PE_parse_boot_argn("-wex-blmax", &val, sizeof(val)) && val != 0) {
			dynabookTGL.blMax = val;
		}
		PE_parse_boot_argn("-wex-blmin", &dynabookTGL.blMin, sizeof(dynabookTGL.blMin));
	} else {
		dynabookTGL.blFix = false;
	}

	// 5. -wex-edp-wake-cycle / -wex-lid-refresh
	const bool wantWakeCycle = checkKernelArgument("-wex-edp-wake-cycle");
	const bool wantLidRefresh = checkKernelArgument("-wex-lid-refresh");
	if (wantWakeCycle || wantLidRefresh) {
		KernelPatcher::RouteRequest route(
			"__ZN21AppleIntelFramebuffer24setFramebufferPowerStateEj",
			wrapTGLFBPowerState, dynabookTGL.orgFBPowerState);
		const bool routed = patcher.routeMultiple(index, &route, 1, address, size);
		dynabookTGL.edpWakeCycle = routed && wantWakeCycle;
		dynabookTGL.lidRefresh = routed && wantLidRefresh;
		if (wantWakeCycle) {
			IORegistryEntry::getRegistryRoot()->setProperty("DynabookEDPWakeCycleReady", dynabookTGL.edpWakeCycle);
		}
		if (wantLidRefresh) {
			if (!dynabookTGL.lidWakeCall) {
				dynabookTGL.lidWakeCall = thread_call_allocate_with_options(
					dynabookLidWakeWorker, this, THREAD_CALL_PRIORITY_KERNEL, THREAD_CALL_OPTIONS_ONCE);
			}
			IORegistryEntry::getRegistryRoot()->setProperty("DynabookLidRefreshReady", dynabookTGL.lidRefresh && dynabookTGL.lidWakeCall != nullptr);
		}
		patcher.clearError();
	}
}

void XE::wrapTGLCDClockProbe(void *controller) {
	auto self = callbackXE;
	auto probe = FunctionCast(wrapTGLCDClockProbe, self->dynabookTGL.orgProbeCDClock);
	if (!controller || controller != self->tglObservationController) {
		probe(controller);
		return;
	}
	auto access = *reinterpret_cast<void **>(static_cast<uint8_t *>(controller) + 0xC40);
	if (!access) {
		probe(controller);
		return;
	}
	auto readReg = FunctionCast(wrapTGLRegisterRead, self->orgTGLRegisterRead);
	uint32_t raw = readReg(access, 0x46000);
	if (raw != 0xFFFFFFFFU) {
		uint32_t cdclk = raw & 0x7FFU;
		const bool valid =
			cdclk == 0x264 || cdclk == 0x26E ||
			cdclk == 0x44E || cdclk == 0x457 || cdclk == 0x458 ||
			cdclk == 0x50E || cdclk == 0x518;
		if (!valid) {
			uint32_t dssm = readReg(access, 0x51004);
			uint32_t refIdx = dssm >> 29;
			if (refIdx <= 2) {
				static const uint64_t safeRates[3] {0x4DD1E000ULL, 0x4D3F6400ULL, 0x4DD1E000ULL};
				FunctionCast(wrapTGLCDClockProbe, self->dynabookTGL.orgDisableCDClock)(controller);
				reinterpret_cast<void (*)(void *, uint64_t)>(self->dynabookTGL.orgSetCDClock)(controller, safeRates[refIdx]);
			}
		}
	}
	probe(controller);
}

uint32_t XE::tglBacklightWrite(void *access, unsigned long reg, uint32_t value) {
	auto self = callbackXE;
	if (!self->dynabookTGL.blFix || !access || !self->tglObservationController) return value;
	auto ctlAccess = *reinterpret_cast<void **>(static_cast<uint8_t *>(self->tglObservationController) + 0xC40);
	if (access != ctlAccess) return value;

	uint32_t cachedPeriod = __atomic_load_n(&self->dynabookTGL.cachedPeriod, __ATOMIC_RELAXED);
	if (cachedPeriod == 0) {
		uint32_t period = FunctionCast(wrapTGLRegisterRead, self->orgTGLRegisterRead)(access, 0xC8254);
		if (period != 0xFFFFFFFFU) {
			__atomic_store_n(&self->dynabookTGL.cachedPeriod, period, __ATOMIC_RELAXED);
			cachedPeriod = period;
		}
	}

	if (reg == 0xC8254) {
		if (value != 0) __atomic_store_n(&self->dynabookTGL.driverMax, value, __ATOMIC_RELAXED);
		return cachedPeriod != 0 ? cachedPeriod : value;
	}

	if (reg == 0xC8258) {
		if (value == 0) return 0;
		uint32_t driverMax = __atomic_load_n(&self->dynabookTGL.driverMax, __ATOMIC_RELAXED);
		uint32_t maxIn = driverMax ? driverMax : self->dynabookTGL.blMax;
		uint32_t period = cachedPeriod;
		if (period != 0 && maxIn != 0 && maxIn != period) {
			uint32_t minOut = (self->dynabookTGL.blMin < period) ? self->dynabookTGL.blMin : 0;
			uint64_t scaled = (static_cast<uint64_t>(period - minOut) * value) / maxIn + minOut;
			return scaled >= period ? period : static_cast<uint32_t>(scaled);
		}
	}
	return value;
}

uint32_t XE::tglSCDCTransfer(void *controller, uint32_t bus, uint8_t &val, bool write) {
	IOI2CRequest request {};
	request.commFlags = kIOI2CUseSubAddressCommFlag;
	if (write) {
		request.sendTransactionType = kIOI2CSimpleTransactionType;
		request.sendAddress = 0xA8;
		request.sendSubAddress = 0x20;
		request.sendBuffer = reinterpret_cast<vm_address_t>(&val);
		request.sendBytes = 1;
	} else {
		request.replyTransactionType = kIOI2CSimpleTransactionType;
		request.replyAddress = 0xA8;
		request.replySubAddress = 0x20;
		request.replyBuffer = reinterpret_cast<vm_address_t>(&val);
		request.replyBytes = 1;
	}
	uint32_t err = FunctionCast(wrapTGLGMBus, callbackXE->orgTGLGMBus)(controller, bus, 0, &request);
	if (err == 0) err = request.result;
	return err;
}

uint32_t XE::tglLightUpHDMI(void *controller, void *fb, void *path, const void *timing) {
	auto self = callbackXE;
	auto org = FunctionCast(wrapTGLLightUpTMDS, self->orgTGLLightUpTMDS);
	if (!self->dynabookTGL.hdmiSCDC || !controller || !fb || !path || !timing ||
	    controller != self->tglObservationController ||
	    *reinterpret_cast<uint32_t *>(static_cast<uint8_t *>(fb) + 0x1DC) != 1) {
		return org(controller, fb, path, timing);
	}

	auto p = static_cast<uint8_t *>(path);
	auto port = *reinterpret_cast<uint8_t **>(p + 0x3648);
	auto config = port ? *reinterpret_cast<uint32_t **>(port + 0x548) : nullptr;
	if (!config || config[0] != 1 || config[1] != 2 || config[2] != 2 || config[3] != 0 || config[4] != 0x800 ||
	    (config[5] != 0x202 && (config[5] & 0xB) != 2) ||
	    *reinterpret_cast<uint32_t *>(p + 0x3640) != 1 ||
	    (*reinterpret_cast<uint16_t *>(p + 0x12E) & 0x770) != 0) {
		return org(controller, fb, path, timing);
	}

	uint64_t clock = *reinterpret_cast<const uint64_t *>(static_cast<const uint8_t *>(timing) + 0x28);
	if (clock <= 340000000ULL || clock > 600000000ULL) {
		return org(controller, fb, path, timing);
	}

	if (!__sync_bool_compare_and_swap(&self->dynabookTGL.scdcLock, 0, 1)) {
		return org(controller, fb, path, timing);
	}

	uint32_t bus = config[1];
	uint32_t savedFlags = *reinterpret_cast<uint32_t *>(p + 0x12C);
	uint8_t savedSCDC = 0;
	uint32_t result = 0;

	if (tglSCDCTransfer(controller, bus, savedSCDC, false) == 0) {
		uint8_t target = savedSCDC | 0x03;
		uint8_t verify = 0;
		if (tglSCDCTransfer(controller, bus, target, true) == 0 &&
		    tglSCDCTransfer(controller, bus, verify, false) == 0 &&
		    (verify & 0x03) == 0x03) {
			*reinterpret_cast<uint8_t *>(p + 0x12C) |= 0x11;
			result = org(controller, fb, path, timing);
			if (result != 0) {
				*reinterpret_cast<uint32_t *>(p + 0x12C) = savedFlags;
				tglSCDCTransfer(controller, bus, savedSCDC, true);
			}
		} else {
			tglSCDCTransfer(controller, bus, savedSCDC, true);
			result = org(controller, fb, path, timing);
		}
	} else {
		result = org(controller, fb, path, timing);
	}

	__sync_lock_test_and_set(&self->dynabookTGL.scdcLock, 0);
	return result;
}

uint64_t XE::wrapTGLFBPowerState(void *fb, uint32_t value) {
	auto self = callbackXE;
	auto org = FunctionCast(wrapTGLFBPowerState, self->dynabookTGL.orgFBPowerState);
	if (!fb || (!self->dynabookTGL.edpWakeCycle && !self->dynabookTGL.lidRefresh)) return org(fb, value);

	auto fbObj = static_cast<const OSObject *>(fb);
	auto meta = fbObj->getMetaClass();
	if (!meta || meta->getClassSize() < 0x4B90 || !meta->getClassName() ||
	    strcmp(meta->getClassName(), "AppleIntelFramebuffer") != 0) {
		return org(fb, value);
	}

	auto ctl = *reinterpret_cast<void **>(static_cast<uint8_t *>(fb) + 0x1D0);
	const bool dedicated = ctl && ctl == self->tglObservationController &&
	    fb == *reinterpret_cast<void **>(static_cast<uint8_t *>(ctl) + 0xD60);
	const uint32_t index = *reinterpret_cast<uint32_t *>(static_cast<uint8_t *>(fb) + 0x1DC);
	if (!dedicated || index != 0) return org(fb, value);

	if (value == 0) {
		self->dynabookTGL.wakeCycleArmed = true;
		if (self->dynabookTGL.lidRefresh) {
			if (self->dynabookTGL.lidWakeCall) thread_call_cancel(self->dynabookTGL.lidWakeCall);
			uint32_t tpWakes = 0, kbdWakes = 0;
			readInputWakeCounts(tpWakes, kbdWakes);
			__atomic_store_n(&self->dynabookTGL.lastTpWakes, tpWakes, __ATOMIC_RELEASE);
			__atomic_store_n(&self->dynabookTGL.lastKbdWakes, kbdWakes, __ATOMIC_RELEASE);
		}
		return org(fb, 0);
	}
	if (value != 2 || !self->dynabookTGL.wakeCycleArmed) return org(fb, value);

	const uint32_t stateBefore = *reinterpret_cast<uint32_t *>(static_cast<uint8_t *>(fb) + 0x4284);
	if (stateBefore != 0) return org(fb, value);

	self->dynabookTGL.wakeCycleArmed = false;

	if (!self->dynabookTGL.edpWakeCycle) {
		const uint64_t r = org(fb, 2);
		scheduleLidWakeWorker(self);
		return r;
	}

	const uint64_t native = org(fb, 2);
	const uint32_t stateAfterNative = *reinterpret_cast<uint32_t *>(static_cast<uint8_t *>(fb) + 0x4284);
	if (native == 0 && stateAfterNative == 2) {
		scheduleLidWakeWorker(self);
		return native;
	}

	org(fb, 1);
	const uint64_t cycled = org(fb, 2);
	scheduleLidWakeWorker(self);
	const uint32_t stateAfter = *reinterpret_cast<uint32_t *>(static_cast<uint8_t *>(fb) + 0x4284);
	uint32_t record[4] {
		++self->dynabookTGL.wakeCycleCount,
		static_cast<uint32_t>(native),
		static_cast<uint32_t>(cycled),
		stateAfter
	};
	IORegistryEntry::getRegistryRoot()->setProperty("DynabookEDPWakeCycle", record, sizeof(record));
	return cycled;
}
