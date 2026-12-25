// The WebAssembly build uses the same search handlers as the native processes.
#include <emscripten/bind.h>
#include <memory>
#include "snapshot.hpp"

using namespace vf;
using std::string;
using Queries = vector<vector<float>>;
string answer(const Index&,const Queries&,string,Graph::Visited&);
string answer(const Index&,const string&);

namespace {
std::unique_ptr<Index> active;
Queries queries;
Graph::Visited visited;

void readIndex() {
    active.reset();
    active=std::make_unique<Index>(load("/snapshot"));
    if (active->data.metric==Metric::L2 && queries.empty()) {
        std::ifstream in("/queries",std::ios::binary);
        queries.resize(10000,vector<float>(128));
        for (auto& q:queries)
            require(bool(in.read(reinterpret_cast<char*>(q.data()),128*sizeof(float))),"Incomplete queries");
    }
}

string runQuery(string line) {
    require(bool(active),"No active snapshot");
    if (active->data.metric==Metric::L2) return answer(*active,queries,line,visited);
    return answer(*active,line);
}
}
EMSCRIPTEN_BINDINGS(vectorforge) {
    emscripten::function("readIndex",&readIndex);
    emscripten::function("search",&runQuery);
}
