module VisibleDiagramTests
using Test, Random, TddESCat
const A=TddESCat.AdjacentEffects
const N=TddESCat.NativeActionCategory
const R=A.RegisteredReading

function same(a,b)
    all(k->getproperty(a,k)==getproperty(b,k),(:common,:equal,:residual,:entered,:lost,:classes))
end

function run_cases(diagram)
    rng=MersenneTwister(529)
    left=R[R((2,t,i),(3,-1),5) for i in 1:2 for t in 1:2]
    right=R[left[4],R((2,1,1),(3,-1),0),R((1,1,1),(3,-1),5),R((2,1,2),(2,-1),5)]
    result=A.registered_section(left,right,diagram)
    @test result.common==[(1,2),(4,1)]
    @test result.equal==[(4,1)]
    @test result.residual==[(1,2)]
    @test result.lost==[2,3] && result.entered==[3,4]
    @test result.classes==[1,2,3,4,4,5,6,7]
    @test_throws ArgumentError A.registered_section([left;left],right,diagram)
    @test_throws ArgumentError A.registered_section(left,right,diagram;block=33)
    @test A.registered_section(R[],R[],diagram).blocks==0
    @test A.registered_section(R[],right,diagram).entered==collect(eachindex(right))
    @test A.registered_section(left,R[],diagram).lost==collect(eachindex(left))
    members=[(;role=1,window=2,occurrence=3,site=(2,0),value=6)]
    shifted=[merge(first(members),(;site=(0,3)))]
    @test TddESCat.visible_members(members,shifted,(-2,3),diagram).equal==[(1,1)]
    @test isempty(TddESCat.visible_members(members,shifted,(2,3),diagram).common)
    for i in 1:25
        a=rand(rng,UInt8[0,1,4,9],rand(rng,1:17),rand(rng,1:20))
        b=rand(rng,UInt8[0,1,4,9],rand(rng,1:17),rand(rng,1:20))
        move=(rand(rng,-8:8),rand(rng,-7:7))
        exact=A.aligned_section(a,b,move)
        actual=A.aligned_section(a,b,move,diagram;block=rand(rng,2:21))
        @test same(exact,actual)
        @test length(actual.common)+length(actual.lost)==length(a)
        @test length(actual.common)+length(actual.entered)==length(b)
        @test all(a[x]==b[y] for (x,y) in actual.equal)
        @test all(a[x]!=b[y] for (x,y) in actual.residual)
        @test length(actual.equal)+maximum(actual.classes)==length(a)+length(b)
        @test all(Tuple(CartesianIndices(a)[x]).+reverse(move)==Tuple(CartesianIndices(b)[y])
                  for (x,y) in actual.common)
    end
end

@testset "位移仅比较同一交域，平手保留未知" begin
    rng=MersenneTwister(283)
    for (h,w) in ((2,3),(3,2),(5,7),(8,16)), i in 1:7
        a=rand(rng,UInt8[0,4,9],h,w)
        b=rand(rng,UInt8[0,4,9],h,w)
        dirs=[(x,y) for x in 1-w:w-1 for y in 1-h:h-1 if x*y==0 && (x,y)!=(0,0)]
        gains=map(dirs) do shift
            match=A.aligned_section(a,b,shift)
            length(match.equal)-count(p->a[last(p)]==b[last(p)],match.common)
        end
        best=findall(==(maximum(gains)),gains)
        result=A.estimate_registration(a,b)
        if maximum(gains)<=0 || length(best)!=1
            @test isnothing(result)
        else
            @test result.shift==dirs[only(best)] && result.gain==maximum(gains)
        end
    end
    frame=rand(rng,UInt8,16,14)
    frames=[circshift(frame,(i,0)) for i in 1:3]
    @test only(A.registered_runs(frame,frames))==(;start=1,stop=3,shift=(0,1))
    @test A.estimate_registration(frame,circshift(frame,(1,-2));directions=[(-2,1)]).shift==(-2,1)
    @test isnothing(A.estimate_registration(frame,frame))
    @test A.relative_displacement((3,6),(3,4))==(0,2)
end

@testset "按实际角色与可见范围恢复对应" begin
    run_cases(nothing)
    left=R[R((1,0,i),(1,i),i) for i in 1:2]
    key=A.section_columns(left,reverse(left),[1,2],[1,2])
    record=(;feature=[2,1,1,2],cover=2,common=[(2,1),(1,2)],equal=[(1,2),(2,1)],classes=[4,2,2,4])
    @test A.check_section_block(key,record)
    for wrong in ((;feature=[1,1,1,1]),(;cover=1),(;common=[(2,1),(2,1)]),
                  (;equal=[(2,1)]),(;classes=[2,2,2,2]))
        @test_throws ErrorException A.registered_section(left,reverse(left),_->merge(record,wrong))
    end
end

@testset "原生积、像、拉回、等化子与商的分块复查" begin
    @test_throws ErrorException N.SectionMemo()
    if isnothing(N.contract())
        @test_skip N.contract()
    else
        memo=N.with_backend(N.contract()) do
            m=N.SectionMemo()
            run_cases(m)
            rows=R[R((1,0,i),(2,i),i) for i in 1:2]
            key=A.section_columns(rows,rows,[1,2],[1,2])
            first=m(key)
            old=m.queries
            empty!(first.common)
            @test length(m(key).common)==2 && m.queries==old
            a=fill(UInt8(2),64,64)
            res=A.aligned_section(a,a,(0,-6),m)
            @test length(res.equal)==58*64 && length(res.entered)==6*64
            @test N.section_cost(m).sent>0 && m.received>0 && m.calls>m.queries
            @test_throws ErrorException m(merge(key,(;n=-1)))
            m
        end
        @test_throws ErrorException memo(nothing)
    end
end
end
