#pragma once
#include "index.hpp"
#include <ostream>

namespace vf {
inline int overlap(const Result& a, const Result& b) {
    int matches=0;
    for (auto x : a.hits) for (auto y : b.hits) matches+=x.id==y.id;
    return matches;
}

template<class T> void numbers(std::ostream& out, const T* a, size_t n) {
    out << '[';
    for (size_t i=0; i<n; ++i) {
        if (i) out << ',';
        out << a[i];
    }
    out << ']';
}

inline void events(std::ostream& out, const Index& index, const Result& detail) {
    for (size_t i=0; i<detail.trace.size(); ++i) {
        const auto& e=detail.trace[i];
        if (i) out << ',';
        out << '[' << e.level << ',' << e.row << ',' << e.examined << ',' << index.data.score(e.cost) << ',';
        numbers(out,e.neighbors.data(),e.neighbors.size());
        out << ']';
    }
}
} // namespace vf
