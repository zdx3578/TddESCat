using Test, TddESCat

module CommonActionTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects
include("../bench/v21_common_history.jl")
const archived=joinpath(@__DIR__,"../../docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/joint/live/lp85-305b61c3.jsonl.gz")

@testset "逐窗变化、保持、复原和不连续锚点" begin
    input=UInt8[1 2; 3 4]
    output=UInt8[4 2; 1 4]
    frames=[output,output,input]
    change=A.action_frame_diff("b","a",(2,-1,-1),input,frames)
    stats=A.pattern_counts(change)
    @test stats.counts==[2,0,2] && stats.net==0
    @test stats.restored==stats.held==2
    @test isempty(A.change_view(change).endpoint)
    @test A.replay(change;visit=(k,f)->(@test f==frames[k]))==input
    @test_throws ErrorException A.transition("b","a",(1,-1,-1),input,[[(0,0,1,2),(0,0,2,4)]])
    for (cmd,images,boundary) in [((0,-1,-1),[input,output],:reset),
                                   ((7,-1,-1),[output],:isolated),
                                   ((1,-1,-1),[output,zeros(UInt8,3,4)],:frame_domain_changed)]
        pattern=A.action_frame_diff("b","a",cmd,input,images)
        @test pattern.boundary==boundary
        @test A.replay(pattern)==last(images)
        @test_throws ArgumentError A.change_view(pattern)
    end
    missing=A.action_frame_diff("b",nothing,(1,-1,-1),nothing,[output])
    @test missing.boundary==:missing_predecessor && isnothing(missing.endpoint)
    @test A.replay(missing)==output
    boundary=A.action_frame_diff("b","a",(4,-1,-1),input,frames;progress=(0,1))
    @test boundary.boundary==:level_boundary && A.replay(boundary)==input
    @test_throws ArgumentError A.change_view(boundary)
end

@testset "偏序前沿共享参数、残差、缺失读数与非相邻复用" begin
    index=A.SimilarityIndex()
    frame=zeros(UInt8,7,8)
    function row(n,x,command=(6,0,0))
        after=copy(frame)
        after[2:4,x].=3
        A.concrete(string(n),string(n-1),command,frame,[after])
    end
    p,q,r,s=row(1,1),row(2,3,(6,2,0)),row(3,3,(1,-1,-1)),row(4,2)
    for (i,change) in enumerate((p,q,r))
        A.frontiers!(index,change,i)
    end
    front=A.frontiers!(index,s,4)
    @test A.comparable_frontiers(index,A.edit_features(s),1:3)==front
    @test only(A.comparable_frontiers(index,A.edit_features(s),[2])).ids==BitSet([2])
    @test sort!([i for b in front for i in b.ids])==[1,3]
    @test length(unique(b.scope for b in front))==2
    program=A.common_program(p,s,0)
    @test A.expand_program(program)==(p.endpoint,s.endpoint)
    @test only(program.programs).operation==(1,1)
    @test isnothing(A.common_program(p,s,2))
end

function assignments(n)
    n==1 && return [[1]]
    [insert!(copy(a),j,n) for a in assignments(n-1) for j in 1:n]
end

@testset "按投影分组求最少区别，不把同键矛盾并入许可" begin
    inputs=[ntuple(k->(i>>(k-1))&1,7) for i in 0:127]
    for width in (1,2,4,8,16,32,64,128), offset in (0,1,3,6,11)
        r=A.Revision()
        union!(r.accepted,inputs[1:width])
        union!(r.rejected,inputs[(1+offset):3:end])
        answer=A.grouped_cover(r)
        @test answer==only(A.julia_cover([r]))
        A.install_cover!(r,answer)
        @test all(t->!A.permits(r,t),r.rejected)
    end
end

@testset "最小位移、并列与有限双射的可反驳性" begin
    for n in 1:6, shift in 1:5
        source=[(i,mod(i*shift,3)) for i in 1:n]
        target=[(mod(shift+i,4),i) for i in 1:n]
        costs=[sum(A.squared_distance(source[i],target[p[i]]) for i in 1:n) for p in assignments(n)]
        result=A.least_motion(source,target)
        @test result.cost==minimum(costs)
        @test result.unique==(count(==(result.cost),costs)==1)
    end
    sites=[(0,0),(2,0),(1,-1),(1,1)]
    blocks=[A.MatchBlock([1,2],[3,4]),A.MatchBlock([3,4],[1,2])]
    ambiguous=A.position_map(sites,blocks)
    @test ambiguous.preference==:tie && isempty(ambiguous.move)
    @test A.position_map(sites,blocks;matching_work=0).preference==:deferred
    @test A.consensus(ambiguous,[5,5,1,2])==[nothing,nothing,5,5]
    @test A.path_answers([ambiguous],[1,1,1,1],[1],[1]).yes==4
    @test A.path_answers([ambiguous],[1,1],[1],[1]).status==:conflict
    @test A.path_answers([ambiguous],[1,1],[1],[1];limit=1).status==:pending
    @test_throws ArgumentError A.directed_cycles([2,2])
    @test A.common_stride([1,2,3,4],[2,3,4,1])==1
    @test isnothing(A.common_stride([1,2,3,4],[2,1,4,3]))
    @test A.phase_map(A.directed_cycles([2,3,1,5,4]),10^4)==[2,3,1,4,5]
end

@testset "同一作用同步推动多环并独立维护外部变化" begin
    f=UInt8[1 0 2 0 3; 0 0 0 0 0; 4 0 5 0 0]
    history=A.CommonHistory()
    for i in 1:3
        g=copy(f)
        g[1,[1,3,5]]=f[1,[5,1,3]]
        g[3,[1,3]]=f[3,[3,1]]
        g[3,5]=i+5
        A.index_change!(history,A.concrete(string(i),string(i-1),(3,-1,-1),f,[g]),f;menu=[3])
        f.=g
    end
    model=A.common_model(history,f,[3])
    @test sort!(length.(only(model.maps).cycles))==[2,3]
    frozen=A.common_forecast(history,f,(3,-1,-1),[3])
    @test frozen.validation=="3"
    base=A.freeze(A.Memory(),f,(3,-1,-1))
    @test A.joint_prediction(base,frozen)==:compatible
    @test length(A.apply_common(base,frozen).edits)==5
    claim=merge(base,(;edits=[(0,0,0,1,7)]))
    @test A.joint_prediction(claim,frozen)==:conflicting_read
    @test A.apply_common(claim,frozen)==claim
    extra=merge(base,(;edits=[(0,1,0,0,7),(0,3,0,0,7)]))
    @test A.joint_prediction(extra,frozen)==:unseen_joint_extent
    @test A.apply_common(extra,frozen)==extra
    @test A.apply_common(base,merge(frozen,(;validation=nothing)))==base
    @test length(frozen.writes)==5
    @test isnothing(A.common_forecast(history,f,(3,-1,-1),[4]))
    first=A.write_edits!(copy(f),frozen.writes)
    first[3,5]=9
    old=A.settle_motion(frozen,f,[first])
    @test only(old.frames).correct==5 && only(old.frames).outside==1
    # A later zero image change is a counterexample under the same command.
    change=A.concrete("4","3",(3,-1,-1),f,[f])
    A.index_change!(history,change,f;menu=[3])
    @test !isnothing(history.reports[change.command].correction)
    @test !isnothing(history.rules[change.command].guard)
    @test all(w->w.positive!=w.negative,history.rules[change.command].guard.witnesses)
    @test only(A.settle_motion(frozen,f,[f]).frames).wrong==5
    @test !isempty(history.pending)
    @test_throws ErrorException A.index_change!(history,change,f)
end

@testset "只读首个公开前缀，保留歧义并隔离切关外部误差" begin
    first=load_history(archived,4)
    rule=only(first.model.rules)
    @test length(first.history.pieces)==22 && length(rule.sites)==20
    @test rule.counts==[1990656,48]
    @test rule.map.cost==720 && rule.map.preference==:minimum
    @test length(only(rule.map.cycles))==20
    @test sum(length,rule.members)==320
    @test length(rule.map.blocks)>1
    start=findfirst(==((30,19)),rule.sites)
    goal=findfirst(==((12,19)),rule.sites)
    proof=A.path_answers(first.model.maps,[1,1,1],[start],[goal])
    @test (proof.yes,proof.no,proof.remaining)==(24,24,0)
    result=evaluate_repetition(first,1,3)
    after=read_prefix(archived,7)[6:8]
    @test [count(a .!= firstimage.frames[1]) for (a,firstimage) in zip(result.predicted,after)]==[0,0,5]
    @test last(after).level==1 && length(last(after).frames)==2
    @test all(A.pixel(last(result.predicted),p)==A.pixel(last(after).frames[1],p) for group in rule.members for p in group)
    @test evaluate_repetition(load_history(archived,4),1,3).digest==result.digest
    t=load_history(archived,36)
    @test length(t.model.sites)==42 && sum(length,t.model.members)==168
    @test [length.(r.map.cycles) for r in t.model.rules]==[[10],[10],[26]]
    @test [count(c->length(c)==1,m.cycles) for m in t.model.maps]==[32,32,16]
    @test all(m->sum(length,m.cycles)==42,t.model.maps)
    @test [r.counts[1:2] for r in t.model.rules[1:2]]==[[48,1],[72,1]]
    @test last(t.model.rules).counts==[11943936000,96,2,1]
    @test all(rule->rule.map.preference==:unique,t.model.rules)
    @test sum(length(r.sites) for r in t.model.rules)-length(t.model.sites)==4
    frozen=evaluate_repetition(t,3,13)
    suffix=read_prefix(archived,49)[38:end]
    @test all(last(row.frames)==prediction for (row,prediction) in zip(suffix,frozen.predicted))
    @test length(suffix)==length(frozen.steps)==13
    @test frozen.changed==1054 && frozen.net==102
    @test evaluate_repetition(load_history(archived,36),3,13).digest==frozen.digest
end
end
