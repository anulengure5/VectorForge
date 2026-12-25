#pragma once
#include "engine.hpp"

namespace vf {
// Input hits are ordered by decreasing cosine. The first pick anchors the query.
// Update just one new similarity per remaining candidate at every step.
inline vector<Hit> diversify(const Store& store, const vector<Hit>& pool, int k, float diversity) {
    require(store.metric==Metric::Cosine && diversity>=0 && diversity<=1 && k>=0,
            "Invalid MMR settings");
    vector<Hit> selected;
    vector<bool> used(pool.size());
    vector<float> redundant(pool.size(),-1.f);
    while (int(selected.size())<k && selected.size()<pool.size()) {
        int best=-1;
        float value=-std::numeric_limits<float>::infinity();
        for (int i=0; i<int(pool.size()); ++i) {
            if (used[i]) continue;
            if (!selected.empty()) {
                float similarity=dot(store.row(pool[i].row),store.row(selected.back().row),store.d);
                redundant[i]=std::max(redundant[i],similarity);
            }
            float relevance=store.score(pool[i].cost);
            float score=selected.empty()?relevance:(1-diversity)*relevance-diversity*redundant[i];
            if (score>value) { best=i; value=score; }
        }
        require(best>=0,"Non-finite MMR scores");
        selected.push_back(pool[best]);
        used[best]=true;
    }
    return selected;
}

inline double pair_distance(const Store& s,const vector<Hit>& hits) {
    double sum=0;
    int pairs=0;
    for (size_t i=0;i<hits.size();++i)
        for (size_t j=0;j<i;++j) {
            sum+=1-std::clamp(dot(s.row(hits[i].row),s.row(hits[j].row),s.d),-1.f,1.f);
            ++pairs;
        }
    return pairs ? sum/pairs : 0;
}
} // namespace vf
