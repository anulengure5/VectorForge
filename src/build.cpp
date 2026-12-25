#include "snapshot.hpp"
#include <iostream>

using namespace vf;

int main(int argc, char** argv) try {
    require(argc==8,"build base.f32 output.vf rows degree efConstruction clusters blocks");
    int n=std::stoi(argv[3]), m=std::stoi(argv[4]), ef=std::stoi(argv[5]);
    int cells=std::stoi(argv[6]), blocks=std::stoi(argv[7]);
    require(n>=1 && n<=1000000,"Invalid size");
    Store store(128);
    vector<float> values(size_t(n)*128);
    std::ifstream input(argv[1],std::ios::binary);
    require(bool(input.read(reinterpret_cast<char*>(values.data()),values.size()*sizeof(float))),"Short input");
    vector<Id> ids(n);
    std::iota(ids.begin(),ids.end(),0);
    auto begin=Clock::now();
    store.insert(ids,std::move(values));
    Index index(std::move(store));
    double base=seconds(begin);
    std::cerr << "Stored " << n << " descriptors in " << base << "s" << std::endl;
    begin=Clock::now();
    if (m) index.graph.build(index.data,m,ef);
    double graph=seconds(begin);
    std::cerr << "HNSW " << graph << "s" << std::endl;
    if (cells) index.ivf.build(index.data,cells,blocks,4);
    std::cerr << "IVF " << index.ivf.flatSeconds << "s PQ " << index.ivf.pqSeconds << "s" << std::endl;
    Archive(argv[2],false).transfer(index);
    std::cout << base << ' ' << graph << ' ' << index.ivf.flatSeconds << ' ' << index.ivf.pqSeconds << std::endl;
} catch(const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
}
