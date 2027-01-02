"""Replay the production recovery entry, PSR callback and optional donor installer."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root/'WhateverXe/kern_xe.cpp').read_text()
def section(start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]

symbols = {}
args = sys.argv[1:]
if args:
    image = Path(args[0])
    assert hashlib.sha256(image.read_bytes()).hexdigest() in {
        'bd1a21f5e622aadabdab6441f6b5c38ed73fa3053c783fdf0fb7e4b309f273d0',
        '6c8ab6cce50b9529679ee4fdf5b1c37d091677d945076f41cb4b7f8196c51449',
    }
    for line in subprocess.check_output(['nm','-n',str(image)], text=True).splitlines():
        parts = line.split()
        if len(parts)==3 and parts[2] in source:
            symbols[parts[2]]=int(parts[0],16)

code = r'''
#include "kern_tgl_recovery.hpp"
#include <cassert>
#include <cstring>
#include <fstream>
#include <vector>
#include <map>
#include <string>
using mach_vm_address_t=uintptr_t;
using TGLRecovery::field;
#define arrsize(a) (sizeof(a)/sizeof(a[0]))
#define SYSLOG(...) ((void)0)
#define FunctionCast(fn, address) reinterpret_cast<decltype(&fn)>(address)
struct XE {static void wrapTGLRecovery(void *);};
struct {void *owner;bool startupDone;} tglHost;
struct {bool registers;} tglGpuRec;
bool tglNoPOSHEnabled;
uint64_t now;
void tglHostClock(uint64_t *v){*v=now;}
void clock_get_uptime(uint64_t *v){*v=now;}
std::map<std::string,uintptr_t> symbols={''' + ','.join(
    '{"%s",%d}' % item for item in symbols.items()) + r'''};
struct KernelPatcher {
 struct RouteRequest {
  const char *symbol; void (*wrap)(void *,uint64_t,bool *); uintptr_t &org;
  RouteRequest(const char *s,decltype(wrap) w,uintptr_t &o):symbol(s),wrap(w),org(o){}
 };
 bool fail=false, zeroOrg=false;
 uintptr_t shiftPSR=0;
 template<class T> T solveSymbol(size_t,const char *name,uintptr_t base,size_t) {
  if(!symbols.count(name))return 0;
  return base+symbols.at(name)+(std::string(name)=="__ZN18IGAccelDisplayPipe7exitPSREyPb"?shiftPSR:0);
 }
 bool routeMultiple(size_t,RouteRequest *r,int,uintptr_t,size_t) {
  assert(symbols.at(r->symbol)==0x8089a);
  if(fail)return false;
  r->org=zeroOrg?0:1;return true;
 }
 void clearError(){}
};
''' + section('void (*tglFlipArm)', 'bool tglRecoverySerialize') + section(
    'void XE::wrapTGLRecovery(void *channel)', '// Native reset has already') + section(
    'namespace TGLFlipSync {\nstatic mach_vm_address_t', 'static __attribute__((noinline)) bool tglInstallGpuRegisters') + r'''
using namespace TGLFlipSync;
alignas(16) uint8_t channel[0x180], ring[0x100], context[0xc0], owner[0x1300], pipeData[0x7400],
 machine[32], sched[16], rvt[0x180], svt[0x190];
bool ok,psr;
unsigned calls,originals;
bool reset(void *,void *){return ok;}
void resume(void *){}
void originalPSR(void *p,uint64_t addr,bool *out){
 assert(p==pipeData && addr==123);++originals;*out=psr;
}
int syncAll(void *m,uint32_t reason){
 assert(m==machine && reason==43 && originals && ++calls==1);
 bool b=false;onFlip(pipeData,&b,returnPC);
 XE::wrapTGLRecovery(channel); // nested restart cannot schedule another drain
 return -1;
}
void setup(){
 memset(trace,0,sizeof(trace));now=1;pending=0;armedAt=0;calls=originals=0;ok=true;psr=false;
 tglRecoveryCalls=tglRecoveryReturns=0;
 tglHost={owner,true};tglFlipArm=arm;finish=uintptr_t(syncAll);original=uintptr_t(originalPSR);returnPC=42;
 field<void *>(channel,0x130)=ring;field<void *>(channel,0x18)=owner;
 field<void *>(ring,0)=rvt;field<void *>(ring,0x20)=context;ring[0x40]=0;
 field<void *>(context,0xb8)=channel;field<void *>(owner,0x1250)=sched;
 field<void *>(sched,0)=svt;field<decltype(&reset)>(rvt,0x168)=reset;
 field<decltype(&resume)>(svt,0x180)=resume;
 field<void *>(pipeData,0x88)=owner;field<uint32_t>(pipeData,0x73d4)=1;
 field<void *>(owner,0x380)=machine;field<void *>(machine,0x10)=owner;
 field<uint32_t>(owner,0xf28)=0;
}
void replay(){
 setup();bool b=true;exitPSR(pipeData,123,&b);assert(!b && originals==1 && !calls);
 XE::wrapTGLRecovery(channel);onFlip(pipeData,&b,42);assert(!calls);
 // Clock going backward or returning 0 must not spend the one-shot.
 now=0;onFlip(pipeData,&b,42);assert(pending==1 && !calls);
 now=1000000000;onFlip(pipeData,&b,42);assert(pending==1 && !calls);
 now=armedAt-1;onFlip(pipeData,&b,42);assert(pending==1 && !calls);
 now=armedAt+1000000000;onFlip(pipeData,&b,41);assert(!calls);
 onFlip(pipeData,&b,42);onFlip(pipeData,&b,42);
 assert(calls==1 && tglRecoveryCalls==2 && pending==Spent);
 uint64_t live[160] {};
 snapshot(live);
 assert(live[0]==1 && live[1]==Spent && live[2]==1 && live[4]==1000000000 && live[7]==UINT64_MAX);
 assert(live[16+3*ArmAttempt]==2 && live[16+3*Armed]==1 && live[16+3*AlreadyArmed]==1);
 assert(live[16+3*EnterFinish]==1 && live[16+3*LeaveFinish]==1 && !live[16+3*Native]);
 assert(live[16+3*LeaveFinish+2]==1 && live[16+3*LeaveFinish+1]==now);
 for (unsigned n=0;n<65;++n) {++now;onFlip(pipeData,&b,42);}
 snapshot(live);assert(live[96+((live[3]-1)&63)]==now && calls==1);
 // mode 1 and exact 10s boundary must still fire.
 setup();originals=1;b=false;field<uint32_t>(owner,0xf28)=1;
 XE::wrapTGLRecovery(channel);now=armedAt+10000000000ULL;
 onFlip(pipeData,&b,42);assert(calls==1 && pending==Spent);
 // Native drain conditions at age < 1s consume pending immediately and do not fire later.
 for(int k=0;k<3;++k){
  setup();originals=1;b=(k==2);
  if(k==0)field<uint32_t>(owner,0xf28)=2;
  if(k==1)field<uint32_t>(owner,0xf28)=3;
  XE::wrapTGLRecovery(channel);
  now=armedAt+500000000ULL;
  onFlip(pipeData,&b,42);assert(calls==0 && pending==Spent);
  now=armedAt+2000000000ULL;b=false;field<uint32_t>(owner,0xf28)=0;
  onFlip(pipeData,&b,42);assert(calls==0);
 }
 // Superseded recovery during the delay spends pending on the next flip.
 setup();originals=1;b=false;XE::wrapTGLRecovery(channel);
 ++tglRecoveryCalls;now=armedAt+2000000000ULL;onFlip(pipeData,&b,42);
 assert(calls==0 && pending==Spent);
 for(int i=0;i<14;++i){
  setup();originals=1;b=false;
  if(i==0)ok=false;
  if(i==1)ring[0x40]=1;
  if(i==2)tglHost.startupDone=false;
  if(i==3)field<void *>(context,0xb8)=nullptr;
  XE::wrapTGLRecovery(channel);
  now+=2000000000;
  if(i==4)field<uint32_t>(owner,0xf28)=2;
  if(i==5)field<uint32_t>(owner,0xf28)=3;
  if(i==6)b=true;
  if(i==7)tglHost.owner=nullptr;
  if(i==8)field<void *>(machine,0x10)=sched;
  if(i==9)field<uint32_t>(pipeData,0x73d4)=0;
  if(i==10)now+=10000000000ULL;
  if(i==11)++tglRecoveryCalls;
  if(i==12)XE::wrapTGLRecovery(channel);
  if(i==13)field<void *>(pipeData,0x88)=nullptr;
  onFlip(pipeData,&b,42);
  if(i>=4 && i<=6){b=false;field<uint32_t>(owner,0xf28)=0;onFlip(pipeData,&b,42);}
  if(i==10 || i==11 || i==12)assert(pending==Spent);
  snapshot(live);
  if(i==10)assert(live[16+3*Expired]==1);
  if(i==11 || i==12)assert(live[16+3*Superseded]==1);
  assert(live[16+3*EnterFinish]==0);
  assert(calls==0);
 }
}
int main(int argc,char **argv){
 replay();if(argc==1)return 0;
 std::ifstream f(argv[1],std::ios::binary);
 std::vector<uint8_t> image((std::istreambuf_iterator<char>(f)),{});
 KernelPatcher patcher;
 auto check=[&](bool expected,size_t sz=0){
  tglFlipArm=nullptr;
  assert(install(patcher,1,uintptr_t(image.data()),sz?sz:image.size())==expected);
  assert(bool(tglFlipArm)==expected);
 };
 check(false);tglGpuRec.registers=true;check(false);
 tglGpuRec.registers=false;tglNoPOSHEnabled=true;check(false);
 tglGpuRec.registers=true;check(true);
 check(false,0x8091D);
 patcher.shiftPSR=1;check(false);patcher.shiftPSR=0;
 patcher.fail=true;check(false);patcher.fail=false;
 patcher.zeroOrg=true;check(false);patcher.zeroOrg=false;
 for(auto off:{0x8089a,0x8090b,0x7fb8c,0x7fbea,0x7fc4d,0x7fc5c,0x7fc8c,0x7fe48,0x7fe4e,0x7fe57,0x7fe5c,0x2b35a,0x2b364,0x15db0}){
  image[off]^=1;check(false);image[off]^=1;
 }
 check(true);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe=Path(tmp)/'replay'
    subprocess.run(['clang++','-std=c++17','-O1','-fsanitize=address,undefined','-I',
                    str(root/'WhateverXe'),'-x','c++','-','-o',str(exe)],input=code,text=True,check=True)
    subprocess.run([str(exe),*args],check=True)
