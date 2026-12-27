#include "local_watch.h"
#include <cassert>
using namespace bdw_update;
int main() {
    MemoryLimits l;
    assert(l.accepts(1024,5120));
    assert(!l.accepts(1025,5120));
    assert(!l.accepts(1048577,0));
    assert(!l.accepts(-1,0));
    assert(l.apply({{"max_kb",100},{"max_perc","0.25"}}));
    assert(l.accepts(100,400));
    assert(!l.accepts(101,800));
    assert(!l.accepts(100,396));
    assert(!l.apply({{"max_kb",1},{"max_perc","invalid"}}));
    assert(!l.apply({{"max_kb",-1}}));
    assert(!l.apply({{"max_kb","12MB"}}));
    assert(!l.apply({{"max_perc","0.2bad"}}));
    assert(l.accepts(100,400));
    assert(l.apply({{"max_kb","128"},{"max_perc",0.5}}));
    assert(l.accepts(128,256));
    std::string row="45 (process ) name) S";
    for(int field=4;field<24;++field)row+=" 0";
    assert(residentKiB(row,4096)==-1);
    assert(residentKiB(row+" 17 1234",4096)==68);
    assert(residentKiB(row+" 17 1234",65536)==1088);
    assert(residentKiB(row+" -1",4096)==-1);
    assert(residentKiB("bad",4096)==-1);
}
