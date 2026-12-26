module V21InverseControl
using Test, TddESCat
const T=TddESCat
const G=T.CommonControl
const A=T.AdjacentEffects
include("../bench/v21_common_history.jl")
const archive=joinpath(@__DIR__,"../../docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/joint/live/lp85-305b61c3.jsonl.gz")

@testset "相对位移、零轴、联动循环与不可整除次数" begin
    @test G.translation_count((2,1),(8,4),(3,1);reference=(1,0)).first==3
    @test isnothing(G.translation_count((2,1),(8,5),(2,1)))
    @test isnothing(G.translation_count((2,1),(2,0),(0,1)))
    @test isnothing(G.translation_count((2,1),(2,0),(0,0)))
    @test G.phase_count(3,0,-1,20).first==3
    @test G.phase_count(3,0,2,7;reference=3).first==3
    @test isnothing(G.phase_count(2,0,1,7;reference=1))
    @test isnothing(G.phase_count(1,0,4,6))
    @test G.phase_count(2,2,1,7;reference=1).period==1
    @test G.common_schedule((;first=1,period=4),(;first=3,period=6))==(;first=9,period=12)
    @test isnothing(G.common_schedule((;first=1,period=4),(;first=2,period=6)))
    move=[2,3,4,1,6,7,8,9,10,5]
    op=(;move,cycles=A.directed_cycles(move))
    q=(;start=[1,5],targets=[2,8])
    times=G.linked_times(q,op)
    @test times.first==9 && times.period==12
    @test isnothing(G.linked_times((;start=[1,5],targets=[2,7]),op))
    symmetry=G.linked_times((;start=[1,3],targets=[2,4]),op)
    @test symmetry.first==1 && symmetry.period==2
    @test A.phase_map(op.cycles,10000)==A.phase_map(op.cycles,mod(10000,12))
end

function instance(n,rebound)
    history=load_history(archive,n)
    frame=rebound ? first(history.history.events).frame : history.frame
    model=A.common_model(history.history,frame,last(history.history.events).menu)
    q=only(G.goals(history.history,model,frame))
    (;model,q,frame,history=history.history)
end

@testset "只靠静止同形参照也可提出待验的接触与对齐目的" begin
    for x in (3,4)
        frame=zeros(UInt8,4,6)
        frame[2,[1,3,x+1]]=[2,1,3]
        sites=[(0,1),(2,1)]
        model=(;sites,members=[[p] for p in sites])
        history=A.CommonHistory()
        for p in sites
            history.leader[p]=p
        end
        q=only(G.goals(history,model,frame))
        @test q.color==2 && q.targets==[2] && isempty(q.supported)
        @test q.relation==(x==3 ? :shape_contact : :shape_alignment)
        @test only(q.refs).color==3 && G.reference_present(frame,q)
        frame[2,x+1]=2
        @test !G.reference_present(frame,q)
    end
end

@testset "存在、可见分支保证与全串同令保证互不替代" begin
    function transition(i,k;visible=true)
        destinations=i==1 && k==1 ? [2,3] : i==2 && k==1 ? [4] :
            i==3 && k==2 ? [4] : Int[]
        (;legal=!isempty(destinations),failed=false,complete=true,
            outcomes=[(;state=j,read=visible ? j : 0) for j in destinations])
    end
    plan(mode;kwargs...)=G.belief_control([1],[1,2],transition,==(4);mode,kwargs...)
    @test plan(:possible).status==:possible && plan(:possible).plan==[1,1]
    feedback=plan(:feedback)
    @test feedback.status==:guaranteed && feedback.depth==2 && length(feedback.policy)==3
    @test feedback.keys==[1] && isempty(feedback.plan)
    @test plan(:frozen).status==:unreachable
    hidden=(i,k)->transition(i,k;visible=false)
    @test G.belief_control([1],[1,2],hidden,==(4)).status==:unreachable
    @test G.belief_control(Int[],[1],hidden,==(4)).status==:conflict
    @test plan(:feedback;limit=1).status==:unknown
    row=(;legal=true,complete=true,failed=false,outcomes=[(;state=4,read=4)])
    uncertain=(i,k)->merge(row,(;complete=false))
    @test G.belief_control([1],[1],uncertain,==(4)).status==:unknown
    @test G.belief_control([1],[1],uncertain,==(4);mode=:possible).status==:possible
    for r in (merge(row,(;failed=true)),merge(row,(;outcomes=NamedTuple[])))
        @test G.belief_control([1],[1],(i,k)->r,==(4)).status==:unreachable
    end
    priced(i,k)=merge(row,(;outcomes=[(;state=k==1 ? i+1 : 4,read=0)]))
    cheap=G.belief_control([1],[1,2],priced,==(4);costs=[0,2],mode=:frozen)
    @test cheap.cost==0 && cheap.plan==[1,1,1]
    @test_throws ArgumentError G.belief_control([1],[1],priced,==(4);costs=[-1])
    # The same binding must be used at both depths. Intermediate
    # positions disagree even though the endpoint is unanimous.
    maps=[[[2,1,4,3]],[[3,4,1,2]]]
    q=(;start=[1],targets=[4])
    @test G.binding_control(maps,q;mode=:possible).status==:unreachable
    op=A.position_map([(0,0),(1,0),(2,0),(3,0)],
        [A.MatchBlock([1,4],[2,3]),A.MatchBlock([2,3],[1,4])])
    @test A.path_answers([op],[1,1],[1],[4]).status==:conflict
    @test A.path_answers([op],[1,1,1,1],[1],[1]).status==:yes
    @test A.path_answers([op],[1,1,1,1],[1],[1];expected=[[2],[1],[2],[1]]).status==:conflict
end

@testset "保持用途的关系闭合、商与局部撤证" begin
    (;model,q,history)=instance(36,true)
    result=G.hold_view!(history,model,q)
    (;graph,summary)=result.cache
    @test summary.domain==80 && summary.reachable==18 && summary.exchanges==4
    @test summary.concepts.positive==18 && summary.concepts.unknown==0
    @test summary.concepts.status==:closed
    @test summary.concepts.support==[80,84,84,178]
    @test Set(Tuple(g.reads) for g in summary.concepts.generators)==
        Set([(:fixed,:other),(:fixed,:changed)])
    @test summary.reach_classes==2 && summary.distance_classes==10
    @test summary.partition.rounds==[1,7,10,12,14,16,18,20,22,24]
    N=T.NativeActionCategory
    N.with_backend(N.contract()) do
        refined=G.continuation_classes(graph)
        @test refined.rounds==summary.partition.rounds
        @test refined.labels==summary.partition.labels
        @test refined.quotient==summary.partition.quotient
        @test first(refined.native_partition).members==80
        @test first(refined.native_partition).classes==7
        full=G.hold_view!(deepcopy(history),model,q)
        @test full.cache.summary.partition==refined
        if haskey(ENV,"TDDE_CONTINUATION_CASE")
            holding=(;domain=length(graph.rows),classes=length(refined.quotient),
                partition_checks=refined.examined,refined.rounds,refined.native_partition)
            T.atomic_json(ENV["TDDE_CONTINUATION_CASE"],(;model.sites,moves=getproperty.(model.maps,:move),
                question=q,purpose=(;holding)))
        end
    end
    @test G.hold_view!(history,model,q).update.mode==:reused
    for (i,row) in pairs(graph.rows),k in eachindex(row)
        previous=row[k]
        update=G.replace_edge!(graph,i,k,-2)
        unknown=G.uncertain_sources(graph)
        @test i in unknown
        concepts=G.hold_concepts(graph,result.cache.attributes,result.cache.posts)
        @test concepts.unknown==length(unknown)*length(row)
        @test concepts.raw_support==summary.concepts.support
        @test concepts.support==[count(j->cld(j,length(row)) ∉ unknown,p) for p in result.cache.posts]
        @test i in update.changed
        full=G.continuations(graph.rows)
        @test graph.distances==full.distances && graph.tight==full.tight
        G.replace_edge!(graph,i,k,previous)
        full=G.continuations(graph.rows)
        @test graph.distances==full.distances && graph.tight==full.tight
    end
    @test G.hold_summary(result.cache)==summary
    dummy=G.continuations([[0,0],[1,3],[2,-1],[3,-1]])
    @test dummy.distances==[1,2,3,4]
    @test isempty(G.replace_edge!(dummy,1,1,-1).invalidated)
    @test Set(G.replace_edge!(dummy,1,2,-1).invalidated)==Set(1:4)
    @test all(==(-1),dummy.distances)
    G.replace_edge!(dummy,3,2,0)
    @test dummy.distances==[-1,2,1,2]
    @test G.hold_concepts(G.continuations([[0,-1]]),
        fill((;fixed=true,other=false,covered=true,changed=false),2)).status==:conflict
end

@testset "受条件约束的正向命令和共同前驱" begin
    separated=(;maps=[(;move=[2,1,3,4]),(;move=[1,2,4,3])])
    blocked=G.solve_inverse(separated,(;start=[1,2],targets=[1,4]),nothing)
    @test blocked.method==:orbit_counts && blocked.status=="unreachable"
    @test blocked.generated==0 && blocked.expanded==0
    model=(;maps=[(;move=[1,2,4,3]),(;move=[4,3,2,1])])
    q=(;start=[1],targets=[4])
    carry=(initial=[0],advance=(i,ctx)->i==1 ? [1] : only(ctx)==1 ? [0] : nothing)
    solution=G.solve_inverse(model,q,carry)
    @test solution.path==[1,2] && solution.count=="1"
    @test solution.blocked>0 && solution.coverage==:unresolved_conditions
    unknown=(initial=[0],advance=(i,ctx)->nothing)
    @test G.solve_inverse(model,q,unknown).status=="unknown_guard"
    @test G.solve_inverse(model,q,carry;limit=1).status=="budget"
end

@testset "从公开前缀反推全部最短边，保留抵达状态与后续控制能力" begin
    for (rebound,distance) in ((true,5),(false,3))
        (;model,q)=instance(4,rebound)
        @test G.linked_times(q,only(model.maps)).first==distance
        search=G.inverse_search(model,q)
        @test search.path==fill(1,distance)
        @test search.count=="1" && search.scope==:conditional_binding
        @test G.inverse_search(model,q;limit=1).status=="budget"
    end
    for (rebound,distance,stable) in ((true,15,10),(false,11,6))
        (;model,q)=instance(36,rebound)
        report=G.inverse_search(model,q;keep_graph=true)
        @test report.complete && report.states==861
        @test report.distance==distance && report.count=="35"
        @test length(G.answer_path(model,q).path)==distance
        @test G.inverse_search(model,q).path==report.path
        @test length(report.path)==distance
        @test length(report.frontier.rows)<sum(length,report.paths;init=0)+length(report.graph.states)
        lower=argmax(r->model.sites[r.site][2],report.relations)
        upper=argmin(r->model.sites[r.site][2],report.relations)
        @test lower.stable.at==stable && lower.stable.remaining==5 && lower.stable.count=="1"
        @test lower.stable.path==report.path
        @test lower.remaining.distance+stable==distance
        if rebound
            @test lower.first==9 && upper.first==12
            @test all(r->r.free.distance+lower.first==22 && r.holding.status==:unreachable,lower.arrivals)
            @test sort([r.free.distance for r in upper.arrivals])==[13,17]
        end
        for (i,state) in pairs(report.graph.states)
            for (key,j) in report.graph.edges[i]
                @test sort(model.maps[key].move[state])==report.graph.states[j]
                @test report.graph.distance[i]==report.graph.distance[j]+1
            end
            if i!=1
                @test report.graph.counts[i]==sum(report.graph.counts[j] for (_,j) in report.graph.edges[i])
            end
        end
    end
end
end
