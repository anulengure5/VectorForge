#pragma once
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <functional>
#include <limits>
#include <numeric>
#include <queue>
#include <random>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_set>
#include <vector>

namespace vf {
using std::vector;
using Id = int64_t;
using Clock = std::chrono::steady_clock;
inline double seconds(Clock::time_point t) {
    return std::chrono::duration<double>(Clock::now() - t).count();
}
inline void require(bool ok, const std::string& message) {
    if (!ok) throw std::runtime_error(message);
}

enum class Metric { L2, Cosine, Dot };
enum class Method { Exact, HNSW, IVF, PQ };

inline float dot(const float* a, const float* b, int d) {
    float sum = 0;
    #pragma omp simd reduction(+:sum)
    for (int i = 0; i < d; ++i) sum += a[i] * b[i];
    return sum;
}
inline float l2(const float* a, const float* b, int d) {
    float sum = 0;
    #pragma omp simd reduction(+:sum)
    for (int i = 0; i < d; ++i) {
        float delta = a[i] - b[i];
        sum += delta * delta;
    }
    return sum;
}

// All heaps minimize cost. Only convert to the public score after ranking.
struct Hit {
    float cost;
    Id id;
    int row;
    bool operator<(const Hit& b) const {
        return cost == b.cost ? id < b.id : cost < b.cost;
    }
};
struct Top {
    size_t limit;
    std::priority_queue<Hit> heap;
    explicit Top(int k) : limit(k) { require(k>0,"Top K must be positive"); }
    bool accepts(Hit h) const { return heap.size() < limit || h < heap.top(); }
    bool push(Hit h) {
        if (!accepts(h)) return false;
        if (!heap.empty() && heap.size() == limit) heap.pop();
        heap.push(h);
        return true;
    }
    vector<Hit> sorted() {
        vector<Hit> result(heap.size());
        for (size_t i = result.size(); i; --i) {
            result[i-1] = heap.top();
            heap.pop();
        }
        return result;
    }
};
struct Event {
    int level, row, examined;
    float cost;
    vector<int> neighbors;
};
struct Result {
    vector<Hit> hits;
    vector<Event> trace;
    int examined = 0;
    int probes = 0;
};
struct Store {
    int d;
    Metric metric;
    vector<Id> ids;
    vector<float> x;
    explicit Store(int dimension, Metric m = Metric::L2) : d(dimension), metric(m) {
        require(d > 0 && d <= 65536, "Invalid dimension");
    }
    int size() const { return static_cast<int>(ids.size()); }
    const float* row(int i) const { return x.data() + size_t(i) * d; }
    void prepare(float* v) const {
        double norm = 0;
        for (int j = 0; j < d; ++j) norm += double(v[j]) * v[j];
        require(std::isfinite(norm) && norm < std::numeric_limits<float>::max()/8, "Invalid vector");
        if (metric == Metric::Cosine) {
            require(norm > 0, "Cosine requires a nonzero vector");
            double length = std::sqrt(norm);
            for (int j = 0; j < d; ++j) v[j] = float(v[j] / length);
        }
    }
    void insert(const vector<Id>& keys, vector<float> values) {
        require(!keys.empty() && values.size() == keys.size() * d, "Wrong batch shape");
        require(keys.size() + ids.size() <= 100000000, "Too many rows");
        std::unordered_set<Id> known(ids.begin(), ids.end());
        for (size_t i = 0; i < keys.size(); ++i) {
            require(known.insert(keys[i]).second, "Duplicate id");
            prepare(values.data() + i*d);
        }
        ids.reserve(ids.size()+keys.size());
        if (x.empty()) x = std::move(values);
        else {
            size_t start=x.size();
            x.resize(start+values.size());
            std::copy(values.begin(),values.end(),x.begin()+start);
        }
        ids.insert(ids.end(), keys.begin(), keys.end());
    }
    float cost(const float* a, const float* b) const {
        if (metric == Metric::L2) return l2(a,b,d);
        return -dot(a,b,d);
    }
    float score(float cost) const {
        return metric == Metric::L2 ? std::sqrt(cost) : -cost;
    }
    Hit hit(const float* q, int i) const { return {cost(q,row(i)),ids[i],i}; }
    size_t bytes() const { return x.size()*sizeof(float) + ids.size()*sizeof(Id); }
};

// Independent read-only queries share the store. Each worker owns its scratch space.
template<class F> void parallel(int count, int workers, F work) {
    require(workers >= 1 && workers <= 64, "Invalid thread count");
    if (workers == 1) {
        for (int i = 0; i < count; ++i) work(i);
        return;
    }
    std::atomic<int> next{0};
    vector<std::thread> threads;
    vector<std::exception_ptr> errors(workers);
    for (int t=0; t<workers; ++t) threads.emplace_back([&,t] {
        try {
            for (;;) {
                int i = next.fetch_add(1);
                if (i >= count) break;
                work(i);
            }
        } catch (...) { errors[t] = std::current_exception(); }
    });
    for (auto& thread : threads) thread.join();
    for (auto& error : errors) if (error) std::rethrow_exception(error);
}

struct Graph {
    using Layers = vector<vector<int>>;
    vector<Layers> links;
    int entry = -1;
    int m = 12;
    int efBuild = 100;

    struct Visited {
        vector<unsigned> marks;
        unsigned epoch = 0;
        void reset(size_t size) {
            if (marks.size() < size) marks.resize(size);
            if (++epoch == 0) {
                std::fill(marks.begin(), marks.end(), 0);
                ++epoch;
            }
        }
        bool first(int i) {
            if (marks[i] == epoch) return false;
            marks[i] = epoch;
            return true;
        }
    };
    vector<Hit> layer(const Store& s, const float* q, int start, int level, int ef,
                      Result& stats, bool trace, Visited& seen) const {
        seen.reset(links.size());
        auto closer = [](Hit a, Hit b) { return b < a; };
        std::priority_queue<Hit,vector<Hit>,decltype(closer)> frontier(closer);
        Top best(ef);
        auto visit = [&](int i) {
            ++stats.examined;
            auto h = s.hit(q,i);
            if (best.push(h)) frontier.push(h);
        };
        seen.first(start);
        visit(start);
        while (!frontier.empty()) {
            auto current = frontier.top();
            if (best.heap.top() < current) break;
            frontier.pop();
            const auto& edges = links[current.row][level];
            for (int j : edges) if (seen.first(j)) visit(j);
            if (trace && stats.trace.size() < 512)
                stats.trace.push_back({level,current.row,stats.examined,current.cost,edges});
        }
        return best.sorted();
    }
    // Prefer links in different directions. Fill remaining slots from rejected neighbors.
    vector<int> select(const Store& s, const vector<Hit>& candidates, int limit) const {
        vector<int> selected, spare;
        for (auto h : candidates) {
            bool diverse = true;
            for (int j : selected) {
                if (s.cost(s.row(h.row),s.row(j)) < h.cost) {
                    diverse = false;
                    break;
                }
            }
            if (diverse) selected.push_back(h.row);
            else spare.push_back(h.row);
            if (int(selected.size()) == limit) break;
        }
        for (int j : spare) {
            if (int(selected.size()) >= limit) break;
            selected.push_back(j);
        }
        return selected;
    }
    void build(const Store& s, int degree, int breadth) {
        require(s.size() && degree >= 2 && degree <= 128 && breadth >= degree, "Bad graph options");
        m = degree;
        efBuild = breadth;
        links.clear();
        links.reserve(s.size());
        std::mt19937 rng(42);
        Visited seen;
        seen.marks.reserve(s.size());
        entry = -1;
        for (int i=0; i<s.size(); ++i) {
            int level = 0;
            while (level < 24 && rng() % m == 0) ++level;
            links.emplace_back(level+1);
            if (entry < 0) { entry = i; continue; }
            int highest = int(links[entry].size())-1;
            int start = entry;
            Result stats;
            for (int l=highest; l>=0; --l) {
                auto near = layer(s,s.row(i),start,l,l>level ? 1 : efBuild,stats,false,seen);
                start = near.front().row;
                if (l > level) continue;
                links[i][l] = select(s,near,m);
                int cap = l ? m : 2*m;
                for (int j : links[i][l]) {
                    auto& back = links[j][l];
                    back.push_back(i);
                    if (int(back.size()) > cap) {
                        vector<Hit> candidates;
                        for (int v : back) candidates.push_back(s.hit(s.row(j),v));
                        std::sort(candidates.begin(),candidates.end());
                        back = select(s,candidates,cap);
                    }
                }
            }
            if (level > highest) entry = i;
        }
        // Protect reachability after pruning with a directed ring at the bottom.
        if (s.size() > 1) for (int i=0; i<s.size(); ++i) {
            auto& edges = links[i][0];
            int next = (i+1)%s.size();
            if (std::find(edges.begin(),edges.end(),next)==edges.end()) {
                if (int(edges.size()) == 2*m) edges.pop_back();
                edges.push_back(next);
            }
        }
    }
    void search(const Store& s, const float* q, int k, int ef, Result& out, bool trace, Visited& seen) const {
        require(entry>=0 && int(links.size()) == s.size() && ef>=k, "Check HNSW index or efSearch");
        int start = entry;
        for (int l=int(links[entry].size())-1; l>0; --l)
            start = layer(s,q,start,l,1,out,trace,seen).front().row;
        out.hits = layer(s,q,start,0,ef,out,trace,seen);
        out.hits.resize(k);
    }
    size_t bytes() const {
        size_t n = links.capacity()*sizeof(Layers);
        for (const auto& node : links) {
            n += node.capacity()*sizeof(vector<int>);
            for (const auto& level : node) n += level.capacity()*sizeof(int);
        }
        return n;
    }
};
} // namespace vf
