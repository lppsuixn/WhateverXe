#!/usr/bin/env python3
"""Validate native pointer consumer + candidate allocation/lifetime contract on CPU."""
from pathlib import Path
import hashlib,re,subprocess,sys,tempfile,struct
s=(Path(__file__).resolve().parents[1]/'WhateverXe/kern_xe.cpp').read_text()
d=Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(d).hexdigest() in {
 'bd1a21f5e622aadabdab6441f6b5c38ed73fa3053c783fdf0fb7e4b309f273d0',
 '6c8ab6cce50b9529679ee4fdf5b1c37d091677d945076f41cb4b7f8196c51449',
}
for name,at in [('cpsAllocHead',0x10924),('cpsCPUHead',0x10b60),('cpsGPUHead',0x13e7c),('cpsPointer',0x7c208),('cpsRelease',0x26683),('cpsRestoreHead',0x7c392),('cpsRestoreCall',0x7c129),('contextCacheHead',0x7b9d4)]:
 vals=re.search(r'const uint8_t '+name+r'\[\] \{([^}]+)',s)[1]
 b=bytes(int(v.strip(),0) for v in vals.split(','));assert b==d[at:at+len(b)],name
assert struct.unpack_from('<I',d,0xc04a0+0x48)[0]==0x21c0
assert '&& ffModeOK && cpsOK && flushOK' in s
assert s.index('const uint8_t cpsAllocHead') < s.index('KernelPatcher::RouteRequest gucRequests[]')
assert 'cpsOK=cpsOK && hostOK && gucOK;' in s
helper=s[s.index('uintptr_t tglCPSAllocate'):s.index('bool tglCPSSerialize')]
helper+=s[s.index('static bool tglContextCacheInit(void'):s.index('// r150:')]
helper+=s[s.index('// processGPUReset is void.'):s.index('static bool tglInstallGpuRec(')]
code=r"""#include "kern_tgl_context_cache.hpp"
#include "kern_tgl_noposh.hpp"
#include <stdint.h>
#include <sys/mman.h>
#include <cassert>
#include <cstring>
#include <strings.h>
#include <fstream>
#include <vector>
#include <cstdio>
static unsigned released=0;
struct OSObject {void release(){++released;}};
#define FunctionCast(fn,addr) reinterpret_cast<decltype(&fn)>(addr)
#include "kern_tgl_recovery.hpp"
#include <climits>
using mach_vm_address_t=uintptr_t;
static uintptr_t current_thread(){return 1;}
struct KernelPatcher {
 enum class Error { NoError };
 template<class T> T solveSymbol(size_t,const char *name,uintptr_t base,size_t) {
  if(!strcmp(name,"__ZN17IGHardwareContext10beginResetEv"))return base+0x7c8ec;
  if(!strcmp(name,"__ZN26IGHardwareCommandStreamer515processGPUResetEv"))return base+0x3a396;
  return 0;
 }
 void clearError(){}
 Error getError(){return Error::NoError;}
 void routeBlock(uintptr_t a,const uint8_t *p,size_t n){memcpy((void*)a,p,n);}
};
HELPER
static void adlnCaptureOwnedGolden(void*){assert(false && "ADL-N path outside this fixture");}
static bool tglAlderLakeNGoldenRestore(void*){assert(false && "ADL-N path outside this fixture");return false;}
alignas(4096) static uint8_t page[0x40000];
static uint8_t saved[0x40000],descriptor[8];static void *descriptorVT[100];
static void *savedAddress(void *d){assert(d==descriptor);return saved;}
static uint8_t buffer[0x48],map[0x100];static void *vtable[64];
static uint64_t addr=0x34567000;static unsigned allocations=0;static bool allocFail=false,cpuFail=false;static void *expectedTask;
static void *alloc(void *task,size_t n,unsigned options,unsigned fill){assert(task==expectedTask&&n==(tglContextCacheEnabled?8192U:4096U)&&options==3&&fill==0);++allocations;return allocFail?nullptr:buffer;}
static void *cpu(void *b){assert(b==buffer);return cpuFail?nullptr:page;}
static uint64_t gpu(void *m){assert(m==map);return addr;}
static bool initOK=true;
static bool fakeInit(void*,void*,const void*,uint8_t){return initOK;}
extern "C" void consume(void*,void*,void*);
asm(".text\n_globl_dummy:\n.globl _consume\n_consume:\npushq %r13\npushq %r15\nsubq $8,%rsp\nmovq %rdi,%r13\nmovq %rsi,%r15\ncallq *%rdx\naddq $8,%rsp\npopq %r15\npopq %r13\nretq\n");
static void put(void *base,size_t off,void *p){memcpy((char*)base+off,&p,8);}
static uint8_t *ram;
alignas(16) static uint8_t streamer[0x2000],sched[0x1400],rcs[0x180],hwsp[0x100],
 ring[0x200],slot[32],desc[0x80],ringVT[0x180],schedVT[0x190],pmap[32],pmapVT[0x180];
static unsigned rebuilds,resumes;
static void fakePDP(void*,void *out){memset(out,0,32);}
static void rebuilt(void *r){assert(r==ring);++rebuilds;}
static void resumed(void *s){assert(s==sched);++resumes;}
static bool reset(void *r,void *c){
 assert(r==ring && c==*(void**)slot);
 ((void(*)(void*))(ram+0x3a396))(streamer);
 return true; // The hardware reset succeeded even on a failed replay.
}
static void jump(uint8_t *p,void *target){
 p[0]=0x48;p[1]=0xb8;memcpy(p+2,&target,8);p[10]=0xff;p[11]=0xe0;
}
static void branch(uint8_t *p,uint8_t op,uint8_t *dest){
 int32_t rel=dest-(p+5);p[0]=op;memcpy(p+1,&rel,4);
}
int main(int argc,char**argv){
 assert(argc==2);std::ifstream f(argv[1],std::ios::binary);std::vector<char>d((std::istreambuf_iterator<char>(f)),{});
 auto code=(uint8_t*)mmap(nullptr,d.size(),7,MAP_PRIVATE|MAP_ANON,-1,0);assert(code!=MAP_FAILED);memcpy(code,d.data(),d.size());
 assert(code[0x7c21f]==1);code[0x7c21f]=5;code[0x7c263]=0xc3;
 tglCPSAllocate=(uintptr_t)alloc;tglCPSCPUAddress=(uintptr_t)cpu;tglCPSGPUAddress=(uintptr_t)(code+0x13e7c);
 put(buffer,0x30,map);put(map,0,vtable);vtable[0x128/8]=(void*)gpu;
 uint8_t owner[0x1500]={},task[0x300]={},manager[0x100]={},ctx[0x100]={};void *link[3]={manager,nullptr,nullptr};
 put(owner,0x150,task);put(owner,0x1260,manager);put(task,0x10,owner);put(task,0x268,link);put(manager,0x98,manager);expectedTask=task;put(ctx,0x50,owner);
 memset(page,0xA5,sizeof(page));assert(tglCPSPrepare(owner));assert(allocations==1&&released==0);
 const uint32_t payload[]={0,0x11000005,0x7304,0x02000200,0x6604,0xE0040000,0xE4F4,0x40004000,0x05000000};assert(!memcmp(page,payload,sizeof(payload)));
 for(unsigned i=sizeof(payload);i<4096;++i)assert(page[i]==0);
 for(unsigned i=4096;i<8192;++i)assert(page[i]==0xA5);
 assert(*(void**)(owner+0x13f8)==buffer);assert(tglCPSCounts[2]==addr&&tglCPSCounts[3]==(addr|5));
 uint8_t image[0x1200];memset(image,0x5A,sizeof(image));consume(ctx,image,code+0x7c208);
 assert(*(uint32_t*)(image+0x104c)==(addr|5));for(unsigned i=0;i<sizeof(image);++i)if(i<0x104c||i>=0x1050)assert(image[i]==0x5A);
 page[4000]=0x42;assert(tglCPSPrepare(owner));assert(allocations==1&&page[4000]==0x42); // reuse never rewrites
 put(owner,0x13f8,nullptr);memset(image,0x5A,sizeof(image));consume(ctx,image,code+0x7c208);for(auto b:image)assert(b==0x5A);
 for(auto bad:{0ULL,1ULL,0x100000000ULL}){addr=bad;auto n=released;assert(!tglCPSPrepare(owner));assert(released==n+1&&*(void**)(owner+0x13f8)==nullptr);}
 addr=0x34567000;cpuFail=true;assert(!tglCPSPrepare(owner));cpuFail=false;
 allocFail=true;auto n=released;assert(!tglCPSPrepare(owner));assert(n==released);allocFail=false;
 link[0]=nullptr;n=allocations;assert(!tglCPSPrepare(owner));assert(n==allocations);link[0]=manager;
 assert(!tglCPSPrepare(nullptr));
 // Execute actual native safe-image clone with its two imported memcpy calls
 // directed to libc. The real descriptor size is read from the native table.
 code[0x1000]=0x48;code[0x1001]=0xb8;void *memcpyPtr=(void*)memcpy;memcpy(code+0x1002,&memcpyPtr,8);code[0x100a]=0xff;code[0x100b]=0xe0;
 for(unsigned at:{0x7c3f6U,0x7c450U}){assert(code[at]==0xe8);int32_t delta=0x1000-(at+5);memcpy(code+at+1,&delta,4);}
 const auto imageSize=*(uint32_t*)(code+0xdc5b0+0x55);assert(imageSize>0x1400&&imageSize<=sizeof(page));
 put(descriptor,0,descriptorVT);descriptorVT[0x2e0/8]=(void*)savedAddress;
 put(owner,0x1268,descriptor);put(owner,0x13f8,buffer);put(ctx,0x98,buffer);put(buffer,0x38,page);
 *(uint64_t*)(buffer+0x20)=sizeof(page);memset(saved,0x3B,sizeof(saved));*(uint32_t*)(saved+0x1048)=0x21c0;*(uint32_t*)(saved+0x104c)=0;
 tglCPSRestoreOriginal=(uintptr_t)(code+0x7c392);tglCPSRestoreCaller=0x7c131;
 auto nativeRestore=(bool(*)(void*))(code+0x7c392);assert(nativeRestore(ctx));assert(*(uint32_t*)(page+0x104c)==0);
 std::vector<uint8_t> before(page,page+sizeof(page));assert(tglCPSRestorePointer(ctx,0x7c131));assert(*(uint32_t*)(page+0x104c)==(addr|5));
 for(unsigned i=0;i<sizeof(page);++i)if(i<0x104c||i>=0x1050)assert(page[i]==before[i]);
 assert(tglCPSCounts[12]==1&&tglCPSCounts[13]==1&&tglCPSCounts[15]==1);
 assert(nativeRestore(ctx));before.assign(page,page+sizeof(page));assert(tglCPSRestorePointer(ctx,0x7c91e));assert(!memcmp(page,before.data(),sizeof(page)));
 // Wrapper still executes the original for unknown callers; no mutation.
 assert(tglCPSRestore(ctx));assert(!memcmp(page,before.data(),sizeof(page)));
 *(uint32_t*)(page+0x1048)=0x9999;assert(!tglCPSRestorePointer(ctx,0x7c131));assert(tglCPSCounts[16]==1);
 put(owner,0x1268,nullptr);assert(!tglCPSRestore(ctx));
 printf("Native safe clone size0x%x: pointer reinstated, all other bytes preserved; reset/unknown callers unchanged\n",imageSize);

 // Native streamer entry through beginReset, restore and the first
 // replay consumer. No graphics hardware is mapped. Stop after resetRing.
 // Give the modeled kext an ordinary rel32 placement near the bridge.
 ram=(uint8_t*)mmap((void*)(((uintptr_t)tglNoPOSHBeginBridge&~4095ULL)+0x1000000),
                    d.size(),7,MAP_PRIVATE|MAP_ANON,-1,0);
 assert(ram!=MAP_FAILED);
 memcpy(ram,code,d.size());
 auto base=(uintptr_t)ram;
 KernelPatcher patcher;
 assert(tglQualifyNoPOSH(base,d.size()));
 for(auto off:{0x3a3c8,0x3a421,0x3a422,0x3a423,0x3a427,0x3a52b,0x3a539,0x7c920,0x7c995}){
  ram[off]^=1;assert(!tglInstallNoPOSHReset(patcher,0,base,d.size()));ram[off]^=1;
 }
 // Call the real restore via the wrapper, preserving its true return PC.
 tglCPSRestoreOriginal=base+0x7c392;
 jump(ram+0x1100,(void*)tglCPSRestore);
 branch(ram+0x7c919,0xe8,ram+0x1100);
 uint64_t cookie=12;put(ram,0xc8200,&cookie);
 branch(ram+0x7c90a,0xe8,ram+0x1200);ram[0x1200]=0xc3; // initRingControl
 jump(ram+0x4322e,(void*)rebuilt);branch(ram+0x3a42f,0xe9,ram+0x3a52b);
 put(streamer,0x10,owner);put(streamer,0x20,sched);put(streamer,0x28,desc);
 put(streamer,0x30,slot);put(streamer,0x68,hwsp);put(slot,0,ctx);
 put(ctx,0x58,task);put(task,0x260,pmap);put(pmap,0,pmapVT);put(pmapVT,0x148,(void*)fakePDP);
 put(owner,0x1240,hwsp);put(owner,0x1250,sched);put(sched,0,schedVT);put(schedVT,0x180,(void*)resumed);
 put(ctx,0xb8,rcs);put(rcs,0x130,ring);put(rcs,0x18,owner);
 put(ring,0,ringVT);put(ring,0x20,ctx);put(ringVT,0x168,(void*)reset);
 TGLRecovery::StampOps ops{nullptr,nullptr,tglCheckedRCSReset};
 auto attempt=[&](bool ok){
  rebuilds=resumes=0;
  auto prior=TGLRecovery::field<uint32_t>(rcs,0x17c);
  auto result=TGLRecovery::resetAndResume(rcs,ops);
  assert(rebuilds==unsigned(ok) && resumes==1);
  assert(result.resetOK==ok && result.failuresAfter==prior+unsigned(!ok));
 };
 // Native ignores beginReset=false for a missing safe image.
 attempt(true);
 assert(!tglInstallNoPOSHReset(patcher,0,base,0x7c998));
 assert(tglInstallNoPOSHReset(patcher,0,base,d.size()));
 attempt(true); // installed but disabled
 tglNoPOSHEnabled=true;
 attempt(false); // missing safe image
 put(owner,0x1268,descriptor);
 *(uint32_t*)(saved+0x1008)=0x2244;*(uint32_t*)(saved+0x10d4)=0x21b0;
 *(uint32_t*)(saved+0x100c)=0xffff0011;*(uint32_t*)(saved+0x10d8)=0x402b4000;
 ctx[0x6e]=0x1c;
 attempt(true);
 assert(ctx[0x6e]==0xc && *(uint32_t*)(page+0x100c)==0xffff0001 && !*(uint32_t*)(page+0x10d8));
 for(auto off:{0x1008,0x10d4}){saved[off]^=1;attempt(false);saved[off]^=1;}
 cpuFail=true;attempt(false);cpuFail=false;
 attempt(true); // no stale error
 ctx[0x6c]=ring[0x40]=1;attempt(true);ctx[0x6c]=ring[0x40]=0;
 tglNoPOSHEnabled=false;
 puts("Native reset consumer, invalid safe images, successful retry and non-RCS control PASS");
 for(uint32_t old:{0U,0x800U,0xffffU}){auto word=payload[3],mask=word>>16;assert(((old&~mask)|(word&mask))==(old|0x200));}
 assert((payload[1]&0xff)+2==7 && payload[8]==0x05000000); // 3 LRI pairs + batch end
 for(uint32_t old=0;old<65536;++old){auto word=payload[7],mask=word>>16;assert(((old&~mask)|(word&mask))==(old|0x4000));}
 tglContextCacheEnabled=true;put(owner,0x13f8,nullptr);memset(page,0xA5,sizeof(page));assert(tglCPSPrepare(owner));
 assert(!memcmp(page,payload,sizeof(payload)));const uint32_t indirect[]={0x11000001,0x20D8,0x00400040};
 assert(!memcmp(page+4096,indirect,sizeof(indirect)));for(unsigned i=4108;i<8192;++i)assert(!page[i]);
 for(unsigned i=8192;i<sizeof(page);++i)assert(page[i]==0xA5);
 const auto allocBefore=allocations;page[4200]=0x73;assert(tglCPSPrepare(owner));assert(allocations==allocBefore&&page[4200]==0x73);
 tglContextCacheInitOriginal=(uintptr_t)fakeInit;const uint32_t fields[]={0x21c0,uint32_t(addr|5),0x21c4,0,0x21c8,0};
 memcpy(page+0x1048,fields,sizeof(fields));assert(tglContextCacheInit(ctx,task,nullptr,0));
 assert(*(uint32_t*)(page+0x1054)==(addr+4096+1));assert(*(uint32_t*)(page+0x105c)==0x340);
 before.assign(page,page+sizeof(page));assert(tglContextCacheInit(ctx,task,nullptr,0));assert(!memcmp(page,before.data(),sizeof(page)));
 *(uint32_t*)(page+0x1054)=0x12345678;before.assign(page,page+sizeof(page));assert(!tglContextCacheInit(ctx,task,nullptr,0));assert(!memcmp(page,before.data(),sizeof(page)));
 ctx[0x6c]=1;assert(tglContextCacheInit(ctx,task,nullptr,0));assert(!memcmp(page,before.data(),sizeof(page)));ctx[0x6c]=0;
 initOK=false;assert(!tglContextCacheInit(ctx,task,nullptr,0));initOK=true;tglContextCacheEnabled=false;
 assert(tglContextCacheInit(ctx,task,nullptr,0));assert(!memcmp(page,before.data(),sizeof(page)));
 puts("PASS: optional 8KiB allocation keeps native batch, separate indirect page, immutable reuse, constructor failure/non-RCS/no-op paths");
 puts("PASS: native per-context pointer consumer; GGTT prerequisite, 4KiB extent, valid/force bits, reuse and failure release; CPS plus early-read masked bit14, FF timer and 3-pair LRI extent");
}
""".replace('HELPER',helper)
with tempfile.TemporaryDirectory(prefix='tgl-cps-context-') as t:
 p=Path(t);(p/'test.cpp').write_text(code)
 subprocess.run(['clang++','-arch','x86_64','-std=c++14','-O2','-I'+str(Path(__file__).resolve().parents[1]/'WhateverXe'),str(p/'test.cpp'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test'),sys.argv[1]],check=True)
print('CPU contract validation; GPU execution and pixel effects are not established by this test.')
