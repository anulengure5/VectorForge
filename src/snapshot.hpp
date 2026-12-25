#pragma once
#include "index.hpp"
#include <filesystem>

namespace vf {
// Numeric little-endian snapshot. FNV-1a detects accidental damage.
class Archive {
    std::fstream stream;
    bool loading;
    uint64_t remaining=0, hash=14695981039346656037ULL;
public:
    Archive(const std::string& path, bool load) : loading(load) {
        stream.exceptions(std::ios::badbit|std::ios::failbit);
        stream.open(path, std::ios::binary | (load ? std::ios::in : std::ios::out|std::ios::trunc));
        if (load) remaining=std::filesystem::file_size(path);
    }
    void bytes(void* data, uint64_t n) {
        if (!n) return;
        if (loading) {
            require(n<=remaining,"Truncated snapshot");
            stream.read(static_cast<char*>(data),n);
            remaining-=n;
        } else stream.write(static_cast<char*>(data),n);
        auto b=static_cast<uint8_t*>(data);
        for (uint64_t i=0; i<n; ++i) hash=(hash^b[i])*1099511628211ULL;
    }
    template<class T> void scalar(T& v) { bytes(&v,sizeof(T)); }
    template<class T> void array(vector<T>& values, uint64_t limit, bool exact=true) {
        uint64_t n=values.size();
        scalar(n);
        require(n<=limit && (!exact || n==limit),"Invalid array size");
        if (loading) {
            require(n<=remaining/sizeof(T),"Truncated array");
            values.resize(n);
        }
        bytes(values.data(),n*sizeof(T));
    }
    void transfer(Index& index) {
        auto& s=index.data;
        auto& g=index.graph;
        auto& v=index.ivf;
        uint32_t version=0x56460003;
        scalar(version);
        require(version==0x56460003,"Unsupported snapshot");
        scalar(s.d);
        scalar(s.metric);
        require(s.d>=1 && s.d<=65536 && s.metric>=Metric::L2 && s.metric<=Metric::Dot,"Invalid header");
        array(s.ids,100000000,false);
        uint64_t n=s.ids.size();
        require(n>0,"Empty snapshot");
        array(s.x,n*s.d);
        scalar(g.entry);
        scalar(g.m);
        scalar(g.efBuild);
        require(g.entry>=-1 && g.entry<s.size() && g.m>=2 && g.m<=128,"Invalid graph header");
        if (g.entry>=0) {
            if (loading) g.links.resize(n);
            require(g.links.size()==n,"Stale graph");
            for (auto& node : g.links) {
                int layers=int(node.size());
                scalar(layers);
                require(layers>=1 && layers<=25,"Invalid graph layer count");
                if (loading) node.resize(layers);
                for (auto& links : node) array(links,2*g.m,false);
            }
        }
        scalar(v.cells);
        if (v.cells) {
            scalar(v.blocks);
            scalar(v.words);
            require(v.cells>=1 && v.cells<=s.size() && v.blocks>0 && s.d%v.blocks==0
                    && v.words>0 && v.words<=256,"Invalid PQ settings");
            array(v.centers,size_t(v.cells)*s.d);
            array(v.books,size_t(v.words)*s.d);
            array(v.offsets,v.cells+1);
            array(v.rows,n);
            array(v.codes,n*v.blocks);
        }
        uint64_t checksum=hash, saved=hash;
        scalar(saved);
        require(saved==checksum && remaining==0,"Damaged snapshot");
        stream.close();
        if (loading) validate(index);
    }
    static void validate(const Index& index) {
        auto& s=index.data;
        auto& g=index.graph;
        auto& v=index.ivf;
        if (!std::is_sorted(s.ids.begin(),s.ids.end()) ||
            std::adjacent_find(s.ids.begin(),s.ids.end())!=s.ids.end()) {
            std::unordered_set<Id> unique(s.ids.begin(),s.ids.end());
            require(unique.size()==s.ids.size(),"Duplicate IDs");
        }
        for (int i=0; i<int(g.links.size()); ++i) {
            require(g.links[i].size()<=g.links[g.entry].size(),"Invalid entry");
            for (size_t l=0; l<g.links[i].size(); ++l) {
                const auto& edges=g.links[i][l];
                require(edges.size()<=size_t(l ? g.m : 2*g.m),"Degree exceeded");
                for (int j : edges)
                    require(j>=0 && j<s.size() && i!=j && g.links[j].size()>l,"Invalid edge");
            }
        }
        if (v.cells) {
            require(v.offsets.front()==0 && v.offsets.back()==s.size()
                    && std::is_sorted(v.offsets.begin(),v.offsets.end()), "Invalid list offsets");
            vector<bool> used(s.size());
            for (int i : v.rows) {
                require(i>=0 && i<s.size() && !used[i],"Invalid row");
                used[i]=true;
            }
            for (auto code : v.codes) require(code<v.words,"Invalid PQ code");
        }
    }
};
inline Index load(const std::string& path) {
    Index index(Store(1));
    Archive(path,true).transfer(index);
    return index;
}
} // namespace vf
