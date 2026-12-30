module V22ReadRequirementTests
using TddESCat, Test
const A=TddESCat.AdjacentEffects

# Independent enumerator over the productions enabled for the measured type.
# These formulas are a check of the returned language, never an input to search.
function brute(sites,columns,answers,now)
    groups=Dict{Int,Int}()
    for i in eachindex(sites)
        columns[i]==answers || continue
        groups[now[i]]=get(groups,now[i],0)+1
    end
    isempty(groups) || return groups
    for j in eachindex(sites),i in 1:j,l in eachindex(sites),r in eachindex(sites)
        all(k->columns[columns[i][k]==columns[j][k] ? l : r][k]==answers[k],eachindex(answers)) || continue
        v=now[now[i]==now[j] ? l : r]
        groups[v]=get(groups,v,0)+1
    end
    groups
end

function verify(plan,sites,columns,answers,now)
    @test plan.complete
    expected=brute(sites,columns,answers,now)
    @test Dict(v.value=>v.count for v in plan.variants)==expected
    @test plan.status== (isempty(expected) ? :no_match : length(expected)==1 ? :agreed : :split)
    @test plan.value==(length(expected)==1 ? only(keys(expected)) : nothing)
    for (i,g) in pairs(plan.variants),n in 1:g.count
        v=A.read_requirement_variant(plan,i,n)
        @test v.value==g.value && v.support==plan.support
        @test issubset(v.sites,sites) && allunique(v.sites)
        @test length(v.graph.ports)==length(v.sites)
        for j in 0:length(answers)
            label=j==0 ? "next" : plan.support[j]
            data=Dict(k.name=>A.ReadDatum(j==0 ? now[p] : columns[p][j],:before,label)
                for (k,site) in zip(v.graph.ports,v.sites) for p in (findfirst(==(site),sites),))
            result=A.evaluate_read(v.graph,v.root,data)
            @test result.known && result.reads==[label] && result.value==(j==0 ? g.value : answers[j])
        end
    end
end

@testset "历史异答触发递归求前提，保留所有等价绑定" begin
    @test isdefined(A,:solve_read_requirements)
    sites=[9,12,31,35,0]
    columns=[[1,1,1,1],[1,1,2,2],[4,5,2,8],[9,9,6,7],[4,5,2,8]]
    answers=[4,5,6,7]
    now=[1,1,4,6,4]
    sources=["e$j" for j in eachindex(answers)]
    solve(t=now;kw...)=A.solve_read_requirements(:colour,sites,columns,answers,t,sources;kw...)
    plan=solve()
    @test plan.status===:agreed && plan.value==4
    @test plan.work.solutions==2 && plan.work.classes<length(sites)
    @test plan.support==sources
    verify(plan,sites,columns,answers,now)
    split=copy(now);split[5]=8
    rival=solve(split)
    @test rival.status===:split && isnothing(rival.value)
    verify(rival,sites,columns,answers,split)
    # A failed binding must not remove a valid equivalent expression.
    for i in eachindex(sites)
        surviving=setdiff(eachindex(sites),[i])
        remade=A.remask_read_requirements(rival,sites[i])
        @test remade.status==solve(split;excluded=[sites[i]]).status
        verify(remade,sites[surviving],columns[surviving],answers,split[surviving])
    end
    @test A.remask_read_requirements(rival,0).value==4
    @test A.remask_read_requirements(rival,31).value==8
    @test A.remask_read_requirements(A.remask_read_requirements(rival,31),0).status==:no_match
    @test_throws ArgumentError A.remask_read_requirements(rival,82)
    @test_throws ArgumentError A.read_requirement_variant(plan,1,3)
    @test_throws ArgumentError A.read_requirement_variant(plan,0,1)
    short=solve(;budget=1)
    @test !short.complete && isempty(short.variants) && isnothing(short.value) && short.status===:incomplete
    @test isempty(solve(;excluded=sites).variants)
    @test_throws ArgumentError solve(;excluded=[sites[1],sites[1]])
    @test_throws ArgumentError solve(;budget=0)
    @test_throws ArgumentError A.solve_read_requirements(:colour,sites,columns,answers,now,fill("e1",4))
    @test_throws ArgumentError A.solve_read_requirements(:colour,sites,columns,answers,now,["","e2","e3","e4"])
    @test_throws ArgumentError A.solve_read_requirements(:colour,fill(0,5),columns,answers,now,sources)
    @test_throws ArgumentError A.solve_read_requirements(:colour,sites,columns,[1,2,3,256],now,sources)
    @test_throws ArgumentError A.solve_read_requirements(:colour,sites,columns,answers,now[1:4],sources)
    @test_throws ArgumentError A.solve_read_requirements(:ignored,sites,columns,answers,now,sources)
    @test_throws ArgumentError A.solve_read_requirements(:colour,sites,columns,answers,Any[0,1,2,3,true],sources)
end

@testset "重复读数压缩、单个端口撤回与迟到证据" begin
    n=1024
    names=collect(1:4n)
    signal=[[1,1,1,1],[1,1,2,2],[4,5,2,8],[9,9,6,7]]
    training=repeat(signal,n)
    current=repeat([1,1,4,6],n)
    labels=[4,5,6,7]
    supports=["a","b","c","d"]
    plan=A.solve_read_requirements(:colour,names,training,labels,current,supports)
    @test plan.complete && plan.status===:agreed && plan.work.classes==4
    @test plan.work.solutions==big(n)^4
    small=A.solve_read_requirements(:colour,1:4,signal,labels,current[1:4],supports)
    @test plan.work.spent==small.work.spent+5*(length(names)-4)
    @test plan.work.calls==small.work.calls
    last=A.read_requirement_variant(plan,1,big(n)^4)
    @test last.sites==collect(4n-3:4n) && last.value==4
    # The detached request survives later caller mutation. A new veto removes
    # all and only derivations containing the vetoed address.
    fill!(labels,0);fill!(current,2);fill!(supports,"z")
    fill!(signal[1],42)
    drop=A.remask_read_requirements(plan,4n-1)
    @test drop.value==4 && drop.work.solutions==big(n)^3*(n-1)
    @test drop.support==["a","b","c","d"]
    @test 4n-1 ∉ A.read_requirement_variant(drop,1,drop.work.solutions).sites
    unavailable=A.solve_read_requirements(:colour,[1,2],Any[nothing,[2,3]],[2,3],Any[nothing,3],["r","s"];excluded=[1])
    @test unavailable.status===:agreed && only(unavailable.variants).sites==[2]
    @test_throws ArgumentError A.read_requirement_variant(plan,true,1)
    @test_throws ArgumentError A.read_requirement_variant(plan,1,true)
end

@testset "完整性、直接读数与换序" begin
    sources=["obs1","obs2"]
    direct=A.solve_read_requirements(:colour,[5,0,7],[[3,2],[3,2],[1,0]],[3,2],[5,9,1],sources)
    @test direct.status===:split && direct.work.depth==0 && direct.work.solutions==2
    @test all(v->isempty(v.graph.ops),direct.variants)
    @test A.remask_read_requirements(direct,0).value==5
    unknown=A.solve_read_requirements(:colour,[1,2],[[1,2],[1,2]],[1,2],Any[1,nothing],sources)
    @test unknown.status===:unknown && isnothing(unknown.value)
    missing=A.solve_read_requirements(:colour,[1],[[1,2]],Any[1,nothing],[1],sources)
    @test missing.status===:unknown && !missing.complete && isempty(missing.variants)
    @test A.solve_read_requirements(:colour,Int[],Vector{Int}[],Int[],Int[],String[]).status===:unknown
    impossible=A.solve_read_requirements(:colour,[1],[[1,2]],[1,3],[1],sources)
    @test impossible.complete && impossible.status===:no_match && isempty(impossible.variants)
    # Replacing the caller's sort selects different catalogue entries. No
    # palette-specific expression is prescribed to the search.
    sites=[2,4,5,9]
    training=[[1,1,1,1],[1,1,2,2],[3,4,2,5],[2,2,5,6]]
    labels=[3,4,5,6]
    current=[2,3,5,4]
    ids=["1","2","3","4"]
    plan=A.solve_read_requirements(:action,sites,training,labels,current,ids)
    @test plan.work.depth==2 && plan.value==4
    @test all(p->p.graph.kinds[p.root]===:action,plan.variants)
    for perm in ([1,2,3,4],[4,1,3,2])
        renamed=A.solve_read_requirements(:action,[6,5,4,2],training[perm],labels,current[perm],ids)
        @test renamed.status==plan.status && renamed.value==plan.value && renamed.work.solutions==plan.work.solutions
    end
    short=A.solve_read_requirements(:action,sites,training,labels,current,ids;budget=plan.work.spent-1)
    @test short.status===:incomplete && !short.complete && isempty(short.variants) && isnothing(short.work.solutions)
end

@testset "按直接枚举独立复算小表" begin
    # Real ties in historical columns can split on a new input.
    columns=[[1,1,1],[1,2,2],[2,1,2],[2,1,2]]
    labels=[2,2,2]
    sites=[1,3,5,7]
    for live in Iterators.product(fill(1:2,4)...)
        now=collect(live)
        plan=A.solve_read_requirements(:colour,sites,columns,labels,now,["a","b","c"])
        expected=brute(sites,columns,labels,now)
        @test Dict(v.value=>v.count for v in plan.variants)==expected
        @test plan.complete && !isempty(expected)
    end
end

@testset "按解释器实际依赖求前提，未读分支不影响结果" begin
    cols=[[1,1,1,1],[1,1,2,2],[4,5,2,8],[9,9,6,7]]
    run(now)=A.solve_read_requirements(:colour,1:4,cols,[4,5,6,7],now,["a","b","c","d"])
    @test run(Any[1,1,4,nothing]).value==4
    unknown=run(Any[1,2,4,nothing])
    @test unknown.status===:unknown && isnothing(unknown.value)
    # The unordered diagonal of an equivalent class is triangular.
    diag=A.solve_read_requirements(:number,[2,3,5],fill([1,2],3),[2,4],[3,3,3],["p","q"])
    @test diag.complete && diag.value==6 && diag.work.solutions==6
    @test Set(Tuple(A.read_requirement_variant(diag,1,k).sites) for k in 1:6)==
        Set([(2,),(3,),(5,),(2,3),(2,5),(3,5)])
end

@testset "两种可见值的三个读口和两份历史全部输入" begin
    sites=[1,2,3]
    for bits in 0:2047
        raw=[(bits>>j)&1 for j in 0:10]
        cols=[raw[i:i+1] for i in 1:2:5]
        labels=raw[7:8];now=raw[9:11]
        plan=A.solve_read_requirements(:colour,sites,cols,labels,now,["first","second"])
        expected=brute(sites,cols,labels,now)
        @test plan.complete && Dict(v.value=>v.count for v in plan.variants)==expected
    end
end
end
