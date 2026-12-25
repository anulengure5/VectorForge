#include "snapshot.hpp"
#include "response.hpp"
#include <iomanip>
#include <iostream>
#include <sstream>

using namespace vf;
using std::string;
using Queries = vector<vector<float>>;

#ifndef __EMSCRIPTEN__
struct Run {
    Method method;
    int budget;
    int threads;
    string name() const {
        switch (method) {
            case Method::Exact: return "Exact";
            case Method::HNSW: return "HNSW";
            case Method::IVF: return "IVF-Flat";
            case Method::PQ: return "IVF-PQ";
        }
        throw std::invalid_argument("Unknown method");
    }
};
void benchmark(const Index& index, const Queries& queries, const string& path) {
    std::ofstream file(path);
    file.exceptions(std::ios::badbit|std::ios::failbit);
    file << "method,budget,workers,pass,query,us,hits,examined,wall_s,index_bytes,vector_bytes,ids\n";
    int count=200;
    vector<Result> truth(count);
    for (int i=0; i<count; ++i) truth[i]=index.query(queries[i+20],Method::Exact,10);
    vector<Run> runs={{Method::Exact,0,1}};
    if (index.graph.entry>=0) {
        for (int ef : {16,32,64,128}) runs.push_back({Method::HNSW,ef,1});
        for (int threads : {2,4}) runs.push_back({Method::HNSW,64,threads});
    }
    for (auto method : {Method::IVF,Method::PQ})
        for (int probes : {1,4,16,32}) if (probes<=index.ivf.cells) runs.push_back({method,probes,1});
    for (int repeat=0; repeat<3; ++repeat) {
        if (repeat) std::reverse(runs.begin(),runs.end());
        for (auto run : runs) {
            vector<Result> batch(count);
            vector<double> latency(count);
            size_t extra=0;
            if (run.method==Method::HNSW) extra=index.graph.bytes();
            if (run.method==Method::IVF || run.method==Method::PQ)
                extra=index.ivf.bytes(run.method==Method::PQ);
            vector<Graph::Visited> scratch(run.threads);
            auto search=[&](int i, int worker) {
                return index.query(queries[i],run.method,10,run.budget,false,&scratch[worker]);
            };
            for (int i=0; i<20; ++i) search(i,i%run.threads);
            auto begin=Clock::now();
            parallel(run.threads,run.threads,[&](int worker) {
                for (int i=worker; i<count; i+=run.threads) {
                    auto start=Clock::now();
                    batch[i]=search(i+20,worker);
                    latency[i]=seconds(start)*1e6;
                }
            });
            double wall=seconds(begin);
            for (int i=0; i<count; ++i) {
                const auto& r=batch[i];
                file << run.name() << ',' << run.budget << ',' << run.threads << ',' << repeat
                     << ',' << i+20 << ',' << latency[i] << ',' << overlap(truth[i],r)
                     << ',' << r.examined << ',' << wall << ',' << extra << ',' << index.data.bytes() << ',';
                for (auto hit : r.hits) file << hit.id << ' ';
                file << '\n';
            }
        }
    }
    file.close();
    std::cerr << "Measured " << index.data.size() << " rows\n";
}

#endif
string answer(const Index& index, const Queries& queries, string line, Graph::Visited& scratch) {
    std::istringstream request(line);
    int id,method,k,budget;
    require(bool(request>>id>>method>>k>>budget) && id>=0 && id<int(queries.size())
            && method>=0 && method<=3 && k>=1 && k<=50,"Invalid query");
    const auto& q=queries[id];
    auto algorithm=Method(method);
    auto start=Clock::now();
    Result found=index.query(q,algorithm,k,budget,false,&scratch);
    double us=seconds(start)*1e6;
    auto truth=method ? index.query(q,Method::Exact,k) : found;
    auto detail=index.query(q,algorithm,k,budget,true,&scratch);
    std::ostringstream out;
    out << std::setprecision(9) << "{\"us\":" << us << ",\"examined\":" << found.examined
        << ",\"probes\":" << found.probes << ",\"matches\":" << overlap(found,truth)
        << ",\"query\":";
    numbers(out,q.data(),q.size());
    out << ",\"exact\":[";
    for (int i=0; i<k; ++i) {
        if (i) out << ',';
        out << truth.hits[i].id;
    }
    out << "],\"hits\":[";
    for (int i=0; i<k; ++i) {
        if (i) out << ',';
        auto h=found.hits[i];
        out << "{\"id\":" << h.id << ",\"distance\":" << index.data.score(h.cost)
            << ",\"vector\":";
        numbers(out,index.data.row(h.row),index.data.d);
        out << '}';
    }
    out << "],\"events\":[";
    events(out,index,detail);
    out << "]}";
    return out.str();
}

#ifndef __EMSCRIPTEN__
int main(int argc, char** argv) try {
    require(argc==3 || argc==4,"engine snapshot.vf queries.f32 [results.csv]");
    auto index=load(argv[1]);
    std::ifstream input(argv[2],std::ios::binary);
    Queries queries(10000,vector<float>(index.data.d));
    for (auto& q : queries)
        require(bool(input.read(reinterpret_cast<char*>(q.data()),q.size()*sizeof(float))),"Short query input");
    if (argc==4) benchmark(index,queries,argv[3]);
    else {
        string line;
        Graph::Visited scratch;
        while (std::getline(std::cin,line)) {
            try { std::cout << answer(index,queries,line,scratch) << std::endl; }
            catch (const std::exception&) { std::cout << "{\"error\":\"Invalid search settings\"}" << std::endl; }
        }
    }
} catch(const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
#endif
