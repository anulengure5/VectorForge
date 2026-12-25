#include "snapshot.hpp"
#include <iostream>
using namespace vf;

template<class F> void fails(F fn) {
    try { fn(); }
    catch (const std::exception&) { return; }
    throw std::runtime_error("Expected rejection");
}

void equal(const Result& a, const Result& b) {
    require(a.hits.size()==b.hits.size(),"Hit count");
    for (size_t i=0; i<a.hits.size(); ++i)
        require(a.hits[i].id==b.hits[i].id && a.hits[i].cost==b.hits[i].cost,"Ranking");
}

int main() try {
    for (auto metric : {Metric::L2,Metric::Dot,Metric::Cosine}) {
        Store data(2,metric);
        data.insert({12,3,5,1},{1,0,3,1,0,1,-1,0});
        fails([&]{ data.insert({7,3},{2,3,4,5}); });
        fails([&]{ data.insert({7,7},{2,3,4,5}); });
        fails([&]{ data.insert({7},{1}); });
        fails([&]{ data.insert({7},{NAN,1}); });
        require(data.size()==4,"Batch rollback");
        Index index(std::move(data));
        index.graph.build(index.data,2,4);
        auto r=index.query({1,0},Method::Exact,2);
        vector<Id> ids=metric==Metric::L2 ? vector<Id>{12,5} :
                       metric==Metric::Cosine ? vector<Id>{12,3} : vector<Id>{3,12};
        float score=metric==Metric::L2 ? std::sqrt(2.f) : metric==Metric::Dot ? 1 : 3/std::sqrt(10.f);
        require(r.hits[0].id==ids[0] && r.hits[1].id==ids[1],"Metric order");
        require(std::abs(index.data.score(r.hits[1].cost)-score)<1e-5,"Metric score");
        equal(r,index.query({1,0},Method::HNSW,2,4));
        if (metric==Metric::Cosine) fails([&]{index.query({0,0},Method::Exact,1);});
        fails([&]{index.query({1},Method::Exact,1);});
        fails([&]{index.query({1,0},Method::Exact,0);});
        fails([&]{index.query({1,0},Method::Exact,5);});
    }
    Store data(8);
    vector<float> values;
    vector<Id> ids;
    std::mt19937 rng(81);
    for (int i=0; i<640; ++i) {
        ids.push_back(9500-i);
        for (int j=0; j<8; ++j) values.push_back(i<2 ? 0 : rng()%100);
    }
    data.insert(ids,values);
    Index index(std::move(data));
    require(index.query(vector<float>(8),Method::Exact,1).hits[0].id==9499,"Ties");
    index.graph.build(index.data,8,48);
    index.ivf.build(index.data,16,4,2);
    Archive::validate(index);
    for (const auto& node : index.graph.links) for (const auto& level : node)
        require(std::unordered_set<int>(level.begin(),level.end()).size()==level.size(),"Duplicate edge");
    auto path=(std::filesystem::temp_directory_path()/("vf-test-"+std::to_string(Clock::now().time_since_epoch().count()))).string();
    Archive(path,false).transfer(index);
    auto copy=load(path);
    std::filesystem::resize_file(path,std::filesystem::file_size(path)-1);
    fails([&]{load(path);});
    std::filesystem::remove(path);
    vector<float> q{1,4,8,16,32,64,70,88};
    for (int k : {1,10,640}) {
        auto exact=index.query(q,Method::Exact,k);
        equal(exact,index.query(q,Method::HNSW,k,640));
        equal(exact,index.query(q,Method::IVF,k,16));
        for (auto method : {Method::Exact,Method::HNSW,Method::IVF,Method::PQ}) {
            int budget=method==Method::HNSW ? std::max(k,32) : 2;
            auto before=index.query(q,method,k,budget);
            equal(before,copy.query(q,method,k,budget,true));
            require(int(before.hits.size())==k,"Probe expansion");
        }
    }
    const auto& ivf=index.ivf;
    auto approx=index.query(q,Method::PQ,640,16);
    vector<int> clusters(640);
    for (int i=0; i<16; ++i)
        for (int p=ivf.offsets[i]; p<ivf.offsets[i+1]; ++p) clusters[ivf.rows[p]]=i;
    for (auto hit : approx.hits) {
        float reconstructed[8];
        for (int j=0; j<8; ++j) {
            int b=j/2;
            int code=ivf.codes[hit.row*4+b];
            reconstructed[j]=ivf.centers[clusters[hit.row]*8+j]+ivf.books[(b*256+code)*2+j%2];
        }
        require(std::abs(l2(q.data(),reconstructed,8)-hit.cost)<0.02,"ADC error");
    }
    auto baseline=index.query(q,Method::HNSW,10,32);
    parallel(100,4,[&](int){equal(baseline,index.query(q,Method::HNSW,10,32));});
    std::cout << "PASS metrics, validation, ties, graph, IVF, PQ, persistence, concurrency\n";
} catch(const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
