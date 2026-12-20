#!/usr/bin/env python3
"""Execute donor render-tail emitter on CPU memory; no GPU or completion proof."""
from pathlib import Path
import hashlib,re,subprocess,sys,tempfile
repo=Path(__file__).resolve().parents[1]
source=(repo/'WhateverXe/kern_xe.cpp').read_text()
data=Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(data).hexdigest() in {
 '890735a93a19d3ddda24ff31bda3075dbd145fb7b26c11769f33c4564a8027ac',
 # Sequoia host installation, also pinned by tgl_native_sleep_abi.
 '6c8ab6cce50b9529679ee4fdf5b1c37d091677d945076f41cb4b7f8196c51449',
 # Same donor with deployed r98 import aliases; emitter bytes guarded below.
 'bd1a21f5e622aadabdab6441f6b5c38ed73fa3053c783fdf0fb7e4b309f273d0',
}
def arrays(name):
 text=re.search(r'const uint8_t '+name+r'\[\]\[10\] \{(.*?)\};',source,re.S).group(1)
 return [bytes(int(v.strip(),0) for v in row.split(',')) for row in re.findall(r'\{([^}]+)\}',text)]
find,replace=arrays('flushFind'),arrays('flushReplace')
sites=[int(v.strip(),0) for v in re.search(r'const uint32_t flushSites\[\] \{([^}]+)',source).group(1).split(',')]
assert sites==[0x84e5d,0x85406,0x51a20,0x51a3a]
for off,old,new in zip(sites,find,replace):
 assert data[off:off+10]==old
 expected=bytearray(old)
 if off!=0x51a3a:
  expected[3]|=2;expected[7]|=0x20 # HDC + DepthStall
  if off==0x51a20: expected[9]|=0x10 # retained r128 tile flush
 else:
  expected[3]|=2 # HDC
  expected[6]=(expected[6]&~8)|4 # constant -> state invalidation
  expected[9]|=0x20 # command cache invalidation for state redirect
 assert bytes(expected)==new
assert data[0x51a3a:0x51a44]==bytes.fromhex('48bb0400007a98441000')
installer=source[source.index('const uint32_t flushSites[]'):source.index('IORegistryEntry::getRegistryRoot()->setProperty("TGLRCSCompletionFlushReady"')]
with tempfile.TemporaryDirectory(prefix='tgl-render-flush-') as tmp:
 p=Path(tmp)
 code=r'''
#include <sys/mman.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <fstream>
#include <vector>
#include "kern_xelp_platform.hpp"
#include "kern_xelp_os.hpp"
using mach_vm_address_t=uintptr_t;
#define arrsize(x) (sizeof(x)/sizeof((x)[0]))
bool enabled,hostScheduler;
bool checkKernelArgument(const char *name){return (enabled && !strcmp(name,"-wex-tgl-split-hdc")) ||
 (hostScheduler && !strcmp(name,"-disablegfxfirmware"));}
struct KernelPatcher {
 enum class Error {NoError, Failed};
 Error error=Error::NoError;
 struct LookupPatch {int graphics; const uint8_t *find,*replace; size_t length,count;};
 template<class T> T solveSymbol(int,const char *name,uintptr_t base,size_t){
  if(strstr(name,"commitStampCommand"))return base+0x84dc8;
  if(strstr(name,"writeFlush"))return base+0x853a6;
  if(strstr(name,"IntelMTLRenderFunctions7execute"))return base+0x4f1f0;
  return 0;
 }
 void clearError(){error=Error::NoError;}
 Error getError(){return error;}
 void applyLookupPatch(LookupPatch *p,uint8_t *site,size_t n){
  assert(p->length==10 && p->count==1 && n==11);
  if(memcmp(site,p->find,10))error=Error::Failed;
  else memcpy(site,p->replace,10);
 }
};
bool install(uint8_t *image,size_t size,unsigned control){
 KernelPatcher patcher;
 uintptr_t address=(uintptr_t)image;
 int index=0,currentGraphics=0;
 enabled=control!=0;hostScheduler=control!=10;
 bool hostOK=control!=2;
 const char *version=control==3?"Darwin Kernel Version 25.6.0: x/RELEASE_X86_64":
                                "Darwin Kernel Version 24.6.0: x/RELEASE_X86_64";
 XELP::Profile xeProfile{};
 xeProfile.identity=control==4?0x9a408086:0x9a498086;
 xeProfile.effectiveIdentity=control==5?0x9a408086:xeProfile.identity;
 xeProfile.revision=control==6?2:1;
 INSTALLER
 return flushOK;
}
extern "C" __attribute__((naked)) void runBlock(void*,uint64_t,void*) {
 asm("pushq %rbp\n pushq %rbx\n pushq %r14\n subq $128,%rsp\n"
 "leaq 128(%rsp),%rbp\n movq %rsi,%rax\n movq %rdx,%r14\n callq *%rdi\n"
 "addq $128,%rsp\n popq %r14\n popq %rbx\n popq %rbp\n retq");
}
int main(int argc,char**argv) {
 assert(argc==2);std::ifstream f(argv[1],std::ios::binary);
 std::vector<char>d((std::istreambuf_iterator<char>(f)),std::istreambuf_iterator<char>());
 auto mem=(uint8_t*)mmap(nullptr,d.size(),PROT_READ|PROT_WRITE|PROT_EXEC,MAP_ANON|MAP_PRIVATE,-1,0);
 assert(mem!=MAP_FAILED);memcpy(mem,d.data(),d.size());mem[0x51a6a]=0xc3;
 const uint8_t first[]={FIRST},old[]={OLD},patched[]={PATCHED};
 const uint8_t outerStamp[]={STAMP_BYTES},outerFlush[]={FLUSH_BYTES};
 const uint64_t addresses[]={0x40000010ULL,0x123400001010ULL,0x123456789abfULL,0xfffffffffffcULL};
 for(auto address:addresses) {
  memcpy(mem,d.data(),d.size());mem[0x51a6a]=0xc3;
  uint32_t a[20],b[20];memset(a,0xa5,sizeof(a));memset(b,0xa5,sizeof(b));
  memcpy(mem+0x51a20,first,10);memcpy(mem+0x51a3a,old,10);runBlock(mem+0x519e8,address,a);
  memcpy(mem+0x51a3a,patched,10);runBlock(mem+0x519e8,address,b);
  assert(a[0]==0x7a000204 && a[1]==0x50107221);
  assert(a[6]==0x7a000004 && a[7]==0x00104498);
  assert(a[2]==uint32_t(address+16)&~3U);
  assert(a[3]==uint32_t((address+16)>>32));
  assert(a[8]==a[2] && a[9]==a[3]);
  // Relative to r131 only the specified second-packet bits may change.
  assert(b[6]==0x7a000204 && b[7]==0x20104494);
  for(unsigned i=0;i<20;++i) if(i!=6 && i!=7) assert(a[i]==b[i]);
  // The preceding stalling packet satisfies the state-invalidate ordering.
  assert((b[1]&(1U<<20)) && (b[7]&4) && !(b[7]&8));
  for(unsigned control=0;control<=10;control++) {
   memcpy(mem,d.data(),d.size());
   if(control==7)mem[0x51a2a]^=1;
   if(control==8)mem[0x51a59]^=1;
   if(control==9)mem[0x51a20]^=1;
   bool ok=install(mem,d.size(),control);
   assert(ok==(control!=9));
   if(!ok){assert(!memcmp(mem+0x84e5d,d.data()+0x84e5d,10));continue;}
   for(unsigned off:{0x84e5d,0x85406})
    assert(!memcmp(mem+off, off==0x84e5d?outerStamp:outerFlush,10));
   // Never execute corrupted instructions. Verify fallback at the patch site.
   if(control==7 || control==8){assert(!memcmp(mem+0x51a3a,patched,10));continue;}
   mem[0x51a6a]=0xc3;
   uint32_t out[20];memset(out,0xa5,sizeof(out));runBlock(mem+0x519e8,address,out);
   for(unsigned i=0;i<20;i++)
    assert(out[i]==((control==1 && i==6)?0x7a000004:b[i]));
  }
  printf("scratch=%llx: r131 -> r134 cache alternative; addresses/order/suffix preserved PASS\n",(unsigned long long)address);
 }
 munmap(mem,d.size());
}
'''.replace('INSTALLER',installer).replace('FIRST',','.join(hex(v) for v in replace[2])).replace('OLD',','.join(hex(v) for v in find[-1])).replace('PATCHED',','.join(hex(v) for v in replace[-1]))
 for name,row in zip(('STAMP_BYTES','FLUSH_BYTES'),replace[:2]):
  code=code.replace(name,','.join(hex(v) for v in row))
 code=code.replace('a[2]==uint32_t(address+16)&~3U','a[2]==(uint32_t(address+16)&~3U)')
 (p/'test.cpp').write_text(code)
 subprocess.run(['clang++','-arch','x86_64','-std=c++17','-I'+str(repo/'WhateverXe'),'-O2',str(p/'test.cpp'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test'),sys.argv[1]],check=True)
print('All four exact source guards/replacements PASS; GPU effect untested')
