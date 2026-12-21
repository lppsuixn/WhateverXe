"""Compile the actual timeout and (with a pinned accelerator) both installers."""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root/'WhateverXe/kern_xe.cpp').read_text()
def section(start, end):
    pos = source.index(start)
    return source[pos:source.index(end, pos)]

code = r'''
#include "kern_tgl_gpurec.hpp"
#include <cassert>
#include <fstream>
#include <map>
#include <string>
#include <vector>
using mach_vm_address_t = uintptr_t;
struct {void *owner;} tglHost;
#define FunctionCast(fn, addr) reinterpret_cast<decltype(&fn)>(addr)
''' + section('struct TGLGpuRecState {', 'inline uint32_t tglGpuRecRead') + section(
    'void tglGpuRecCount(', 'void tglGpuRecStore(') + section(
    'void *tglGpuRecEventTimeout(', 'bool tglGpuRecSerialize(') + r'''
alignas(8) uint8_t owner[0x1300],machine[32],scheduler[0xd00];
uintptr_t table[64];
uint32_t stamps[64][16];
uint8_t normal[60],sci[6];
unsigned calls,queries,signals,expectedEngine=1,expectedIndex=25;
void *channel;
enum Action {Idle,Active,Advance,Submit,Reenter} action;
void *timeout(void *m,int) {assert(m==machine);return channel;}
volatile uint32_t *get(void *task) {assert(task==owner);++calls;return stamps[0];}
void active(void *s,uint32_t engine,void **a,uint64_t *,void **b) {
 assert(s==scheduler && engine==expectedEngine);++queries;
 if(action==Active)*b=s;
 if(action==Advance)stamps[25][0]=3921;
 if(action==Submit)stamps[25][2]=3922;
 if(action==Reenter) {action=Idle;tglGpuRecEventTimeout(machine,25);}
}
void signalUpdate(void *o,const uint64_t *bits) {
 assert(o==owner && *bits==(1ULL<<expectedIndex));
 assert(stamps[expectedIndex][0]==stamps[expectedIndex][2]);++signals;
}
template<class T> void put(uint8_t *base,unsigned offset,T value) {
 memcpy(base+offset,&value,sizeof(value));
}
void replay() {
 auto &g=tglGpuRec;
 tglHost.owner=owner;put(machine,16,owner);put(owner,0x150,owner);
 put(owner,0x1250,scheduler);put(scheduler,0,table);
 put(scheduler,0xca8,owner);put(scheduler,0xcc8,owner);
 put(owner,0x11a0,60);put(owner,0x11a4,63);
 g.stamps=true;g.lut=normal;g.lutSCI=sci;normal[25]=1;sci[5]=5;
 g.getStamps=uintptr_t(get);g.signal=uintptr_t(signalUpdate);
 table[0x198/8]=g.activeContexts=uintptr_t(active);
 tglGpuRecOrgTimeout=uintptr_t(timeout);
 auto run=[](int i=25){assert(tglGpuRecEventTimeout(machine,i)==channel);};
 for(int i:{-1,60,61,62,63,64})run(i);
 // Exercise the owner-provided range independently of the table capacity.
 put(owner,0x11a0,25);put(owner,0x11a4,25);run();
 put(owner,0x1190,uint64_t(0x18000));put(owner,0x11a0,6);put(owner,0x11a4,9);
 for(int i:{6,7,8,9,25})run(i);
 assert(!calls && !queries && !signals);
 put(owner,0x1190,uint64_t(0x20));put(owner,0x11a0,60);put(owner,0x11a4,63);
 run();put(owner,0x1190,uint64_t(0));
 table[0x198/8]=0;run();table[0x198/8]=g.activeContexts;
 put(scheduler,0xca8,uintptr_t(0));run();put(scheduler,0xca8,owner);
 assert(!calls && !queries);
 auto &row=stamps[25];row[0]=3909;row[2]=3920;
 run();channel=owner;run();channel=nullptr;run();assert(!signals);
 action=Active;run();action=Idle;run();assert(!signals);
 row[0]=3910;run();assert(!signals);
 action=Advance;run();assert(row[0]==3921 && !signals);
 row[0]=3909;action=Idle;run();action=Submit;run();assert(row[0]==3909 && !signals);
 row[2]=3920;action=Idle;run();assert(!signals);
 action=Reenter;run();assert(row[0]==3920 && signals==1);
 run();assert(signals==1 && g.counts[TGLGpuRec::StampFixes]==1);
 put(owner,0x1190,uint64_t(0x8000));put(owner,0x11a0,6);put(owner,0x11a4,9);
 expectedEngine=expectedIndex=5;stamps[5][2]=7;run(5);run(5);
 assert(signals==2 && stamps[5][0]==7);
}
'''
args = []
if len(sys.argv) > 1:
    donor = Path(sys.argv[1])
    assert hashlib.sha256(donor.read_bytes()).hexdigest() in {
        'bd1a21f5e622aadabdab6441f6b5c38ed73fa3053c783fdf0fb7e4b309f273d0',
        '6c8ab6cce50b9529679ee4fdf5b1c37d091677d945076f41cb4b7f8196c51449',
    }
    args = [str(donor)]
    symbols = {}
    for line in subprocess.check_output(['nm','-n',str(donor)],text=True).splitlines():
        fields = line.split()
        if len(fields)==3 and fields[2] in source:
            symbols[fields[2]] = int(fields[0],16)
    code += 'std::map<std::string,uintptr_t> symbols={' + ','.join(
        '{"%s",%d}' % item for item in symbols.items()) + '};\n'
    code += r'''
bool tglCSB12Enabled,tglNoPOSHEnabled;
void tglHangPreStopBridge() {}
void tglGpuRecResetGraphicsEngine() {}
struct KernelPatcher {
 struct RouteRequest {
  uintptr_t &org;
  template<class T> RouteRequest(const char *,T,uintptr_t &o):org(o){}
 };
 template<class T> T solveSymbol(size_t,const char *name,uintptr_t base,size_t) {
  return symbols.count(name)?base+symbols.at(name):0;
 }
 bool routeMultiple(size_t,RouteRequest *r,int,uintptr_t,size_t) {r->org=1;return true;}
 void clearError(){}
};
struct IORegistryEntry {
 static IORegistryEntry *getRegistryRoot(){static IORegistryEntry r;return &r;}
 void setProperty(const char *,bool){}
};
int tglGpuRecSerialize;
struct OSSerializer {
 static OSSerializer *forTarget(void *,int){return nullptr;}
 void release(){}
};
''' + section('static __attribute__((noinline)) bool tglInstallGpuRegisters(', '\n}\n\nbool XE::installTGLCSB12') + r'''
void install(const char *path) {
 std::ifstream f(path,std::ios::binary);
 std::vector<uint8_t> image((std::istreambuf_iterator<char>(f)),{});
 KernelPatcher patcher;
 auto check=[&](bool regs,bool fix,bool wantRegs,bool wantFix){
  tglGpuRec={};tglGpuRecOrgReset=tglGpuRecOrgTimeout=0;
  tglInstallGpuRec(patcher,1,uintptr_t(image.data()),image.size(),regs,fix,false);
  assert(bool(tglGpuRecOrgReset)==wantRegs && tglGpuRec.registers==wantRegs);
  assert(bool(tglGpuRecOrgTimeout)==wantFix && tglGpuRec.stamps==wantFix);
 };
 check(true,true,true,true);
 for(unsigned offset:{0x15F5D,0x16066,0x380F6,0x38105,0x2AB86,0x2ABDE,0xA0290+25}) {
  image[offset]^=1;check(true,true,true,false);check(true,false,true,false);image[offset]^=1;
 }
 image[0x43769]^=1;check(true,true,false,true);image[0x43769]^=1;
 // Same mapping relocated inside the image, then an invalid signed displacement.
 memcpy(image.data()+0x90000,image.data()+0xA0290,60);
 put(image.data(),0x15F6A,0x90000-0x15F6E);check(false,true,false,true);
 put(image.data(),0x15F6A,-0x15F70);check(true,true,true,false);
}
'''
code += 'int main(int argc,char **argv){replay();' + ('install(argv[1]);' if args else '') + '}'
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp)/'replay'
    subprocess.run(['clang++','-std=c++17','-O2','-I',str(root/'WhateverXe'),
                    '-x','c++','-','-o',str(exe)],input=code,text=True,check=True)
    subprocess.run([str(exe),*args],check=True)
