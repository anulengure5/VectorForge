#include "snapshot.hpp"
#include "response.hpp"
#include "mmr.hpp"
#include <iomanip>
#include <iostream>
#include <sstream>

using namespace vf;
constexpr int textDim=384, candidates=32, k=5;

#ifndef __EMSCRIPTEN__
void build(const std::string& dir,int dim) {
    require(dim>textDim && dim<=textDim+256,"Bad show dimension");
    auto path=dir+"/shows.f32";
    auto bytes=std::filesystem::file_size(path);
    require(bytes%(dim*sizeof(float))==0,"Bad vector file");
    size_t n=bytes/(dim*sizeof(float));
    require(n>=candidates+3 && n<=1000000,"Unexpected catalogue size");
    vector<float> matrix(n*dim);
    std::ifstream input(path,std::ios::binary);
    input.read(reinterpret_cast<char*>(matrix.data()),bytes);
    require(bool(input),"Cannot read show vectors");
    vector<Id> ids(n);
    std::iota(ids.begin(),ids.end(),0);
    Store data(dim,Metric::Cosine);
    data.insert(ids,std::move(matrix));
    Index index(std::move(data));
    index.graph.build(index.data,12,100);
    Archive(dir+"/shows.vf",false).transfer(index);
}

#endif
std::string answer(const Index& index,const std::string& line) {
    const auto& s=index.data;
    std::istringstream in(line);
    int budget,dial,nseeds,allowed;
    require(bool(in>>budget>>dial>>nseeds>>allowed) && budget>=candidates+3 && budget<=512
            && dial>=0 && dial<=100 && nseeds>=0 && nseeds<=3
            && allowed>=-1 && allowed<=s.size(),"Invalid show search");
    vector<bool> excluded(s.size());
    vector<float> q(s.d);
    auto readRow=[&]() {
        int row;
        require(bool(in>>row) && row>=0 && row<s.size(),"Invalid row");
        return row;
    };
    for (int i=0;i<nseeds;++i) {
        int id=readRow();
        require(!excluded[id],"Repeated show");
        excluded[id]=true;
        for (int j=0;j<s.d;++j) q[j]+=s.row(id)[j];
    }
    if (!nseeds) for (int j=0;j<textDim;++j) require(bool(in>>q[j]),"Bad description vector");
    s.prepare(q.data());
    vector<int> eligible;
    for (int i=0;i<allowed;++i) eligible.push_back(readRow());
    auto retrieve=[&](Method method,bool trace=false) {
        if (allowed>=0) {
            // An exact scan of the allowed subset also covers very rare languages.
            Result result;
            Top top(candidates);
            for (int row:eligible) if (!excluded[row]) {
                top.push(s.hit(q.data(),row));
                ++result.examined;
            }
            result.hits=top.sorted();
            return result;
        }
        auto result=index.query(q,method,candidates+nseeds,budget,trace);
        auto& hits=result.hits;
        hits.erase(std::remove_if(hits.begin(),hits.end(),
                   [&](Hit h){return excluded[h.row];}),hits.end());
        require(hits.size()>=candidates,"Insufficient HNSW hits");
        hits.resize(candidates);
        return result;
    };
    auto t=Clock::now();
    auto found=retrieve(Method::HNSW);
    double searchUs=seconds(t)*1e6;
    t=Clock::now();
    auto picks=diversify(s,found.hits,k,dial/100.f);
    double mmrUs=seconds(t)*1e6;
    bool filtered=allowed>=0;
    auto exact=filtered?found:retrieve(Method::Exact);
    auto trace=filtered?Result{}:retrieve(Method::HNSW,true);
    auto truth=diversify(s,exact.hits,k,dial/100.f);
    vector<Hit> baseline(found.hits.begin(),found.hits.begin()+picks.size());
    std::ostringstream out;
    out<<std::setprecision(9)<<"{\"us\":"<<searchUs<<",\"mmrUs\":"<<mmrUs
       <<",\"examined\":"<<found.examined<<",\"matches\":"<<overlap(found,exact)
       <<",\"poolSize\":"<<found.hits.size()<<",\"spread\":"<<pair_distance(s,picks)
       <<",\"originalSpread\":"<<pair_distance(s,baseline)<<",\"exact\":[";
    for (size_t i=0;i<truth.size();++i) out<<(i?",":"")<<truth[i].row;
    out<<"],\"hits\":[";
    for (size_t i=0;i<picks.size();++i) {
        auto h=picks[i];
        auto position=std::find_if(found.hits.begin(),found.hits.end(),
                                  [h](Hit a){return h.row==a.row;});
        out<<(i?",":"")<<"{\"id\":"<<h.row<<",\"score\":"<<s.score(h.cost)
           <<",\"rank\":"<<(position-found.hits.begin()+1)<<"}";
    }
    out<<"],\"events\":[";
    events(out,index,trace);
    out<<"]}";
    return out.str();
}

#ifndef __EMSCRIPTEN__
int main(int argc,char** argv) {
    try {
        require(argc==3 || argc==4,"Usage: shows build|serve directory [dimension]");
        std::string action=argv[1], dir=argv[2];
        if (action=="build" && argc==4) build(dir,std::stoi(argv[3]));
        else require(action=="serve","Unknown action");
        auto index=load(dir+"/shows.vf");
        require(index.data.d>textDim && index.data.metric==Metric::Cosine &&
                index.graph.entry>=0,"Invalid show index");
        if (action=="serve")
            for (std::string line;std::getline(std::cin,line);) std::cout<<answer(index,line)<<std::endl;
        else std::cout<<index.data.size()<<std::endl;
    } catch (const std::exception& e) {
        std::cerr<<e.what()<<'\n';
        return 1;
    }
}
#endif
