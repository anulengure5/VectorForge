#pragma once
#include "engine.hpp"

namespace vf {
inline int nearest(const float* x, const float* centers, int n, int d) {
    int best = 0;
    float minimum = std::numeric_limits<float>::infinity();
    for (int i=0; i<n; ++i) {
        float dist = l2(x,centers+i*d,d);
        if (dist < minimum) { minimum = dist; best = i; }
    }
    return best;
}

// Strided training data lets every subquantizer use the same residual matrix.
inline vector<float> kmeans(const float* data, int n, int stride, int d, int count, int threads) {
    require(count>0 && count<=n, "Too few training points");
    vector<float> centers(count*d);
    for (int i=0; i<count; ++i)
        std::copy_n(data + (i*n/count)*stride, d, centers.data()+i*d);
    vector<int> assignment(n), previous(n,-1);
    for (int iteration=0; iteration<10; ++iteration) {
        parallel(n,threads,[&](int i) {
            assignment[i] = nearest(data+i*stride,centers.data(),count,d);
        });
        if (assignment==previous) break;
        previous = assignment;
        vector<int> sizes(count);
        std::fill(centers.begin(),centers.end(),0);
        for (int i=0; i<n; ++i) {
            int cell = assignment[i];
            ++sizes[cell];
            for (int j=0; j<d; ++j) centers[cell*d+j] += data[i*stride+j];
        }
        for (int cell=0; cell<count; ++cell) {
            float* center = centers.data()+cell*d;
            if (!sizes[cell]) {
                int replacement = (cell*31+iteration*17)%n;
                std::copy_n(data+replacement*stride,d,center);
            } else {
                for (int j=0; j<d; ++j) center[j] /= sizes[cell];
            }
        }
    }
    return centers;
}

struct Inverted {
    int cells=0, blocks=0, words=0;
    vector<float> centers, books;
    vector<int> offsets, rows;
    vector<uint8_t> codes;
    double flatSeconds=0, pqSeconds=0;

    void build(const Store& s, int clusters, int parts, int workers) {
        require(s.metric==Metric::L2 && parts>0 && s.d%parts==0, "PQ requires L2 and equal blocks");
        auto begin=Clock::now();
        int d=s.d, width=d/parts, train=std::min(10000,s.size());
        cells=clusters;
        blocks=parts;
        words=std::min(256,train);
        vector<float> sample(size_t(train)*d);
        std::mt19937 rng(42);
        vector<int> order(s.size());
        std::iota(order.begin(),order.end(),0);
        std::shuffle(order.begin(),order.end(),rng);
        for (int i=0; i<train; ++i) std::copy_n(s.row(order[i]),d,sample.data()+i*d);
        centers=kmeans(sample.data(),train,d,d,cells,workers);
        vector<int> assignment(s.size());
        parallel(s.size(),workers,[&](int i) {
            assignment[i]=nearest(s.row(i),centers.data(),cells,d);
        });
        offsets.assign(cells+1,0);
        for (int c : assignment) ++offsets[c+1];
        std::partial_sum(offsets.begin(),offsets.end(),offsets.begin());
        auto cursor=offsets;
        rows.resize(s.size());
        for (int i=0; i<s.size(); ++i) rows[cursor[assignment[i]]++]=i;
        flatSeconds=seconds(begin);
        begin=Clock::now();
        for (int i=0; i<train; ++i)
            for (int j=0; j<d; ++j) sample[i*d+j]-=centers[assignment[order[i]]*d+j];
        books.resize(words*d);
        codes.resize(size_t(s.size())*blocks);
        parallel(blocks,workers,[&](int b) {
            auto book=kmeans(sample.data()+b*width,train,d,width,words,1);
            std::copy(book.begin(),book.end(),books.begin()+b*words*width);
            vector<float> residual(width);
            for (int i=0; i<s.size(); ++i) {
                for (int j=0; j<width; ++j) {
                    int offset=b*width+j;
                    residual[j]=s.row(i)[offset]-centers[assignment[i]*d+offset];
                }
                codes[size_t(i)*blocks+b]=uint8_t(nearest(residual.data(),book.data(),words,width));
            }
        });
        pqSeconds=seconds(begin);
    }
    void search(const Store& s, const float* q, int k, int probes, bool compress, Result& out, bool trace) const {
        require(probes>0 && probes<=cells, "Invalid probe count");
        int d=s.d, width=d/blocks;
        vector<Hit> ranks;
        for (int c=0; c<cells; ++c) ranks.push_back({l2(q,centers.data()+c*d,d),c,c});
        std::sort(ranks.begin(),ranks.end());
        Top best(k);
        vector<float> table(blocks*words), residual(d);
        for (auto h : ranks) {
            if (out.probes>=probes && int(best.heap.size())>=k) break;
            int c=h.row;
            ++out.probes;
            if (compress) {
                for (int j=0; j<d; ++j) residual[j]=q[j]-centers[c*d+j];
                for (int b=0; b<blocks; ++b)
                    for (int w=0; w<words; ++w) {
                        int index=b*words+w;
                        table[index]=l2(residual.data()+b*width,books.data()+index*width,width);
                    }
            }
            for (int p=offsets[c]; p<offsets[c+1]; ++p) {
                int i=rows[p];
                if (!compress) best.push(s.hit(q,i));
                else {
                    float cost=0;
                    for (int b=0; b<blocks; ++b)
                        cost+=table[b*words+codes[size_t(i)*blocks+b]];
                    best.push({cost,s.ids[i],i});
                }
                ++out.examined;
            }
            if (trace) out.trace.push_back({-1,c,out.examined,h.cost,{}});
        }
        out.hits=best.sorted();
    }
    size_t bytes(bool pq) const {
        return sizeof(float)*centers.size()+sizeof(int)*(rows.size()+offsets.size())
             + (pq ? books.size()*sizeof(float)+codes.size() : 0);
    }
};

struct Index {
    Store data;
    Graph graph;
    Inverted ivf;
    explicit Index(Store store) : data(std::move(store)) {}
    Result query(vector<float> q, Method method, int k, int budget=64, bool trace=false,
                 Graph::Visited* scratch=nullptr) const {
        require(int(q.size())==data.d && k>=1 && k<=data.size(),"Invalid query dimension or K");
        data.prepare(q.data());
        Result result;
        if (method==Method::Exact) {
            Top top(k);
            for (int i=0; i<data.size(); ++i) top.push(data.hit(q.data(),i));
            result.hits=top.sorted();
            result.examined=data.size();
        } else if (method==Method::HNSW) {
            Graph::Visited local;
            graph.search(data,q.data(),k,budget,result,trace,scratch ? *scratch : local);
        } else {
            require(ivf.rows.size()==data.ids.size(),"Build IVF first");
            ivf.search(data,q.data(),k,budget,method==Method::PQ,result,trace);
        }
        return result;
    }
};
} // namespace vf
