// Fixed six-byte histories plus up to three previously induced partitions.
// Keep a sufficient statistic at each frontier node, update only the smaller child.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <memory>
#include <numeric>
#include <queue>
#include <vector>

namespace {
#ifndef GRADIENT_WIDTH
#define GRADIENT_WIDTH 24
#endif
constexpr int width=GRADIENT_WIDTH;
using Vector=std::array<double,width>;
struct Stats{
    int count=0;
    Vector grad{};
    void add(const double *value) {
        ++count;
        for(int k=0;k<width;k++) grad[k]+=value[k];
    }
    void merge(const Stats &other,int sign=1) {
        count+=sign*other.count;
        for(int k=0;k<width;k++) grad[k]+=sign*other.grad[k];
    }
    Stats minus(const Stats &other) const {Stats result=*this;result.merge(other,-1);return result;}
    Vector contrast(const Stats &parent) const {
        Vector result{};
        double mass=double(count)/std::max(1,parent.count);
        for(int k=0;k<width;k++)result[k]=grad[k]-mass*parent.grad[k];
        return result;
    }
};
double dot(const Vector &left,const Vector &right) {
    double total=0;
    for(int k=0;k<width;k++)total+=left[k]*right[k];
    return total;
}
struct Bucket {
    Stats discovery,check;
    int count() const {return discovery.count+check.count;}
    void merge(const Bucket &other,int sign=1) {
        discovery.merge(other.discovery,sign);
        check.merge(other.check,sign);
    }
    Stats all() const {Stats result=discovery;result.merge(check);return result;}
};
struct Leaf{
    std::vector<int> samples;
    std::vector<Bucket> table;
    Bucket parent;
    explicit Leaf(int dims):table(dims*256){}
    void collect(int dims,const uint8_t *data,const double *gradient,int midpoint){
        for(int index:samples){
            bool earlier=index<midpoint;
            (earlier?parent.discovery:parent.check).add(gradient+index*width);
            for(int col=0;col<dims;col++){
                auto &element=table[col*256+data[index*dims+col]];
                (earlier?element.discovery:element.check).add(gradient+index*width);
            }
        }
    }
    void remove(const Leaf &other){
        parent.merge(other.parent,-1);
        for(size_t pos=0;pos<table.size();pos++)
            if(other.table[pos].count())table[pos].merge(other.table[pos],-1);
    }
};
using Set=std::array<uint8_t,32>;
void setbit(Set &bits,int id){bits[id/8]|=uint8_t(1u<<(id%8));}
bool contains(const Set &bits,int id){return (bits[id/8]>>(id%8))&1;}
struct Split{
    int node=0,column=0;
    double gain=-1;
    Set set{};
    bool pooled=false;
    bool operator<(const Split &other) const {
        return gain==other.gain?node>other.node:gain<other.gain;
    }
};
double separation(const Stats &child,const Stats &parent,double ridge){
    auto centered=child.contrast(parent);
    return dot(centered,centered)*(1.0/(child.count+ridge)+1.0/(parent.count-child.count+ridge));
}
// Out-of-window reduction in squared error from forecasting centered gradients.
double repeat_gain(const Bucket &child,const Bucket &parent,double ridge){
    if(child.discovery.count==0||child.discovery.count==parent.discovery.count||
       child.check.count==0||child.check.count==parent.check.count)return -1.e90;
    auto left=child.discovery.contrast(parent.discovery);
    auto test=child.check.contrast(parent.check);
    double direct=1.0/(child.discovery.count+ridge);
    double other=1.0/(parent.discovery.count-child.discovery.count+ridge);
    return 2*dot(left,test)*(direct+other)-dot(left,left)*
       (child.check.count*direct*direct+(parent.check.count-child.check.count)*other*other);
}
Split proposal(const Leaf &leaf,int node,int dims,int minimum,double ridge,int mode){
    Split single,group;
    single.node=group.node=node;
    double single_check=-1.e90,group_check=-1.e90;
    const auto &parent=leaf.parent;
    Stats total=parent.all();
    if(total.count<2*minimum)return single;
    for(int col=0;col<dims;col++){
        const auto *row=&leaf.table[col*256];
        std::vector<int> seen;
        for(int value=0;value<256;value++){
            int mass=row[value].count();
            if(mass>0)seen.push_back(value);
            if(mass<minimum||total.count-mass<minimum)continue;
            double score=separation(row[value].all(),total,ridge);
            if(score>single.gain){
                single={node,col,score,{},false};
                setbit(single.set,value);
                single_check=repeat_gain(row[value],parent,ridge);
            }
        }
        if(mode==0||seen.size()<4||parent.discovery.count<2*minimum)continue;
        // Maximum-variance contrast of discovery gradients, with no preassigned groups.
        Vector axis{};
        Vector centers[256];
        double scale[256]={},rank[256]={};
        double high=-1;
        for(int value:seen){
            centers[value]=row[value].discovery.contrast(parent.discovery);
            scale[value]=1./(row[value].discovery.count+ridge);
            double norm=dot(centers[value],centers[value])*scale[value];
            if(norm>high){axis=centers[value];high=norm;}
        }
        for(int iteration=0;iteration<5;iteration++){
            Vector next{};
            for(int value:seen){
                double weight=dot(centers[value],axis)*scale[value];
                for(int k=0;k<width;k++)next[k]+=weight*centers[value][k];
            }
            double magnitude=std::max(1.e-16,std::sqrt(dot(next,next)));
            for(int k=0;k<width;k++)axis[k]=next[k]/magnitude;
        }
        for(int value:seen)rank[value]=dot(axis,centers[value])*scale[value];
        std::stable_sort(seen.begin(),seen.end(),[&](int left,int right){return rank[left]<rank[right];});
        Bucket running;
        Set bits{};
        for(size_t pos=0;pos+2<seen.size();pos++){
            int value=seen[pos];
            running.merge(row[value]);
            setbit(bits,value);
            if(!pos||running.count()<minimum||parent.count()-running.count()<minimum)continue;
            double score=separation(running.discovery,parent.discovery,ridge);
            if(score>group.gain){
                group={node,col,score,bits,true};
                group_check=repeat_gain(running,parent,ridge);
            }
        }
    }
    if(group.gain>=0&&group_check>std::max(0.,single_check)){
        // All proposals compete in the same pooled training units after the check.
        Bucket approved;
        for(int value=0;value<256;value++)
            if(contains(group.set,value)) approved.merge(leaf.table[256*group.column+value]);
        group.gain=separation(approved.all(),total,ridge);
        if(group.gain>single.gain)return group;
    }
    return single;
}
}
extern "C" int learn(const uint8_t *data,const double *gradient,int count,int dims,
                    int limit,int minimum,double ridge,int mode,uint8_t *columns,
                    uint8_t *members,int16_t *jump,int16_t *labels,uint8_t *pooled,
                    double *gains,int64_t *visits){
    if(dims<1||dims>9||limit<2||limit>256||count<2*minimum||ridge<=0)return -1;
    std::vector<std::unique_ptr<Leaf>> open(2*limit);
    open[0]=std::make_unique<Leaf>(dims);
    open[0]->samples.resize(count);
    std::iota(open[0]->samples.begin(),open[0]->samples.end(),0);
    int midpoint=mode==0?count:count/2;
    open[0]->collect(dims,data,gradient,midpoint);
    *visits=count;
    std::priority_queue<Split> queue;
    queue.push(proposal(*open[0],0,dims,minimum,ridge,mode));
    int used=1;
    while(used<2*limit-1){
        if(queue.empty())return -2;
        auto split=queue.top();queue.pop();
        if(split.gain<0)return -3;
        int index=split.node,col=split.column;
        auto large=std::move(open[index]);
        int left=0;
        for(int k=0;k<256;k++)if(contains(split.set,k))left+=large->table[col*256+k].count();
        if(left>int(large->samples.size())/2){
            Set flip{};
            for(int k=0;k<256;k++)if(large->table[col*256+k].count()&&!contains(split.set,k))setbit(flip,k);
            split.set=flip;
        }
        auto small=std::make_unique<Leaf>(dims);
        int kept=0;
        for(int sample:large->samples){
            if(contains(split.set,data[sample*dims+col]))small->samples.push_back(sample);
            else large->samples[kept++]=sample;
        }
        large->samples.resize(kept);
        small->collect(dims,data,gradient,midpoint);
        *visits+=small->samples.size();
        large->remove(*small);
        columns[index]=col;
        jump[index]=used;
        std::copy(split.set.begin(),split.set.end(),members+32*index);
        pooled[index]=split.pooled;
        gains[index]=split.gain;
        open[used]=std::move(small);
        open[used+1]=std::move(large);
        for(int child=used;child<=used+1;child++){
            auto candidate=proposal(*open[child],child,dims,minimum,ridge,mode);
            if(candidate.gain>0)queue.push(candidate);
        }
        used+=2;
    }
    int assigned=0;
    for(int node=0;node<used;node++)if(open[node])labels[node]=assigned++;
    return assigned;
}
extern "C" void apply_tree(const uint8_t *data,int count,int dims,const uint8_t *columns,
                           const uint8_t *members,const int16_t *jump,const int16_t *labels,int16_t *result){
    for(int index=0;index<count;index++){
        int node=0;
        while(labels[node]<0){
            int value=data[index*dims+columns[node]];
            node=jump[node]+1-((members[node*32+value/8]>>(value%8))&1);
        }
        result[index]=labels[node];
    }
}
