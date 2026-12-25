module CommonControlTests

using Test, TddESCat
const T=TddESCat
const A=T.AdjacentEffects
const G=T.CommonControl
include("../bench/v21_common_history.jl")
const archive=joinpath(@__DIR__,"../../docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/joint/live/lp85-305b61c3.jsonl.gz")

@testset "共同作用遵守原始命令重试截止点，原服务已有接触才能提前放行" begin
    schedule=Dict((2,1)=>(2,15),(2,3)=>(0,10),(3,2)=>(4,70))
    menu=[3,1,2,1,6,7]
    proposed=(;action=Dict("id"=>1),goal=nothing,reason="sample_action_alternative")
    early=G.primitive_admission([proposed],menu,2,schedule,10)
    @test early.eligible==[2,3]
    @test early.deferred==[(id=1,repeats=2,due=15,released=false)]
    @test G.primitive_admission([],menu,2,schedule,15).eligible==[1,2,3]
    @test G.primitive_admission([],menu,3,schedule,11).eligible==[1,3]
    function bound(sweeps; ordinal=10)
        probe=(;version=4,release=(;repeats=2,due=15,ordinal),sweeps)
        merge(proposed,(;operator_probe=probe))
    end
    contact=(;contact=:observed)
    for invalid in [bound([]),bound([contact];ordinal=9),bound([contact,(;other=true)])]
        @test G.primitive_admission([invalid],menu,2,schedule,10)==early
    end
    open=G.primitive_admission([bound([contact])],menu,2,schedule,10)
    @test open.eligible==[1,2,3] && only(open.deferred).released
    obs=(;levels_completed=2,frames=[zeros(UInt8,4,4)],available_actions=menu)
    book=G.Memory()
    proposal=G.attach!(NamedTuple[],book,A.CommonHistory(),obs,[],"e",nothing,Set{String}();schedule,ordinal=10)
    @test proposal.status==:need_history && proposal.admission==early
    @test G.commitment(proposal,nothing,(2,-1,-1)).admission==early
end

@testset "同一成员绑定运送有向邻接，保持颜色与结构各自结算" begin
    sites=[(0,0),(2,0)]
    members=[[(0,0),(0,1)],[(2,0),(2,1)]]
    op=A.position_map(sites,[A.MatchBlock([1],[2]),A.MatchBlock([2],[1])])
    proof=A.relation_transport(sites,members,op)
    @test proof.status==:commutes && proof.vertices==4 && proof.rows==4
    @test proof.templates==1 && proof.template_rows==2
    @test A.relation_transport(sites,[[p] for p in sites],op).status==:no_edges
    @test A.relation_transport(sites,[members[1],[(2,0),(3,0)]],op).first_conflict.reason==:arrow
    @test A.relation_transport(sites,[members[1],[(2,0),(2,0)]],op).first_conflict.reason==:multiplicity
    frame=UInt8[2 0 5; 2 0 5]
    @test A.inspect_relations(members,frame).status==:preserved
    frame[2,1]=0
    conflict=A.inspect_relations(members,frame)
    @test conflict.status==:split && conflict.broken==2 && conflict.split==[1]
    @test conflict.first_conflict.p==(0,0) && conflict.first_conflict.q==(0,1)
end

@testset "有限置换的共同位置、不同最短首令与恢复必要区别" begin
    sites=[(0,0),(2,0),(4,0),(6,0)]
    laws=[(;sites,move=[2,4,1,3]),(;sites,move=[3,1,4,2])]
    start,goal=sites[[1]],sites[[4]]
    result=T.shortest_slot_path(start,goal,laws;measured=true)
    @test result.path==[1,1] && result.paths==[[1,1],[2,2]]
    @test T.shortest_slot_path(start,goal,laws;limit=2).status=="limited"
    @test_throws ArgumentError T.shortest_slot_path(start,goal,[(;sites,move=[1,2,2,4])])
    # A preparatory command leaves occupancy unchanged. Its context
    # permits the second command and must survive visited-state merging.
    conditioned=[(;sites,move=[1,2,4,3]),(;sites,move=[4,3,2,1])]
    carry=(initial=[0],advance=(i,ctx)->i==1 ? [1] : only(ctx)==1 ? [0] : nothing)
    route=T.shortest_slot_path(start,goal,conditioned;context=carry,measured=true)
    @test route.path==[1,2] && route.blocked>0
    unknown=(initial=[0],advance=(i,ctx)->nothing)
    @test T.shortest_slot_path(start,goal,laws;context=unknown).status=="guard_pending"
    @test G.phase_solution([1],[3],(;cycles=[[1,4,3,2]]);limit=4).path==[1,1]
end

@testset "到位无进度只反驳单项目标充分性，增添另一个必要颜色" begin
    a=(;color=2,targets=[2],start=[1],refs=[],relation=:contact,negatives=["no-progress"],
        supported=String[],signature=(2,[2]),rare=true,overlap=0)
    b=merge(a,(;color=3,targets=[1],start=[2],negatives=String[],signature=(3,[1])))
    book=G.Memory()
    q=first(G.refine_goals!(NamedTuple[a,b],book))
    @test q.relation==:joint && q.refined_from==["no-progress"] && isempty(q.supported)
    @test G.projected_occupancy(q,[3,2])==q.targets==[2,1]
    sites=[(0,0),(1,0)]
    op=A.position_map(sites,[A.MatchBlock([1],[2]),A.MatchBlock([2],[1])])
    model=(;sites,maps=[op])
    @test G.answer_path(model,q).path==[1]
    @test G.prefix_proof(model,q,[1]).status==:yes
    @test G.prefix_proof(model,q,[1,1]).status==:no
    book.failures[q.signature]=["second-negative"]
    @test length(G.refine_goals!(NamedTuple[a,b],book))==2
end

@testset "未验证作用只使用原有干预资格，控制、续令与覆盖优先" begin
    base=(source=:base,action=Dict("id"=>1),reason="uncovered",question="a",ready=true,
        control=false,unit=:public_coverage,unvisited=true,comparison_scope="a")
    probe=(source=:intervention,action=T.click_action((7,4)),reason="probe_visible_object",question="b",
        ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",
        common_probe=(;purpose=:reach))
    ready=Set(["a","b"])
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    offers=NamedTuple[base,probe]
    rank(;kwargs...)=T.select_action_group(offers,ready,ready,0,merge(inputs,(;kwargs...)))
    chosen=rank()
    @test chosen.choice==probe && !probe.control
    @test chosen.comparison.common_experiment.changed_command
    @test chosen.comparison.common_experiment.without.action==base.action
    @test rank(;coverage_start=true).choice==base
    @test rank(;common_experiments=false).choice==base
    @test rank(;history=Set(["a"])).choice==base
    offers[1]=merge(base,(source=:repeat_confirmation,))
    @test rank().choice==offers[1]
    offers[1]=merge(base,(control=true,))
    @test rank().choice==offers[1]
end

function with_worker(test)
    binary=joinpath(@__DIR__,"../../target/release/factor-kernel")
    worker=T.ComputeWorker(Cmd([binary]))
    try
        T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        test(worker)
    finally
        close(worker)
    end
end

@testset "公开目标、分歧、Rust 工作进程与冻结承诺恢复" begin
    with_worker() do worker
        earlier=load_history(archive,4)
        t=load_history(archive,36)
        firstq=only(G.goals(earlier.history,earlier.model,earlier.frame))
        @test firstq.rare && firstq.relation==:center && isempty(firstq.supported)
        result=G.plan_for_question(earlier.history,earlier.model,earlier.frame,[6],firstq,"4",worker)
        @test result.status==:offered && length(result.plan.path)==3
        @test result.plan.answer.yes==result.plan.answer.no=="24"
        @test result.plan.answer.status==:conflict
        @test G.plan_for_question(earlier.history,earlier.model,earlier.frame,[6],
            firstq,"4",nothing).status==:worker_unknown
        scene=T.intervention_scene(t.frame,T.public_components(t.frame))
        book=T.OnlineDriver.CommonControl.Memory()
        @test book isa T.CommonActionJournal
        obs=(;frames=[t.frame],levels_completed=1,available_actions=[6])
        empty=Set{String}()
        @test G.attach!(NamedTuple[],book,t.history,obs,scene,"36",worker,empty;locked=true).status==:locked
        offers=NamedTuple[]
        offer=G.attach!(offers,book,t.history,obs,scene,"36",worker,empty)
        @test offer.status==:offered && offer.purpose==:reach
        @test offer.plan.purpose.baseline==[3,3,1,1,1,1,1,3,3,3,1]
        @test offer.plan.path==[3,3,1,3,3,3,1,1,1,1,1]
        @test offer.plan.purpose.changed_order && !offer.plan.purpose.changed_first
        @test offer.plan.purpose.count=="35"
        @test offer.backend.result.timing.best==offer.plan.purpose.stable.at==6
        @test offer.backend.result.timing.count=="1"
        @test offer.plan.projection.occupied==2 && offer.plan.projection.sites==42
        @test offer.plan.answer.status==:yes
        @test offer.backend.result.traces[1]==offer.plan.trace
        @test offer.backend.status==:completed && offer.backend.elapsed_ns>0
        @test offer.backend.scope["snapshot"]=="36"
        marker=only(offers)
        @test isnothing(marker.goal) && marker.reason=="probe_visible_object"
        chosen=G.commitment(offer,marker,offer.command)
        @test chosen.adopted
        restored=T.unpack_cognition(T.parse_json(JSON.json(T.pack_cognition(chosen))))
        @test T.parse_json(JSON.json(restored))==T.parse_json(JSON.json(chosen))
        row=last(read_prefix(archive,37))
        evidence=A.action_frame_diff("37","36",row.command,t.frame,row.frames;progress=(1,1))
        score=G.settle(restored,evidence,row.frames)
        @test score.continuation && only(score.windows).screen==0
        @test length(only(score.windows).relations)==2
        @test score.debate.retained==[1] && isempty(score.debate.rejected)
        @test score.relation==:in_transit && !score.advanced
        G.feedback!(book,restored,score)
        @test book.live.step==2
        @test_throws ErrorException G.feedback!(book,restored,score)
        journal=T.unpack_cognition(T.parse_json(JSON.json(T.pack_cognition(book))))
        @test journal.live.receipts==["37"] && journal.live.plan.id==offer.id
        next=load_history(archive,37)
        new_scene=T.intervention_scene(next.frame,T.public_components(next.frame))
        after=merge(obs,(frames=[next.frame],))
        continued=G.attach!(NamedTuple[],book,next.history,after,new_scene,"37",worker,empty)
        @test continued.purpose==:continue && continued.id==offer.id && continued.step==2
        @test continued.plan===restored.plan
        @test continued.plan==offer.plan
        @test G.continue_plan(book.live,next.history,next.model,next.frame,[6],
            G.legal_bindings([6],new_scene),Set(["37"]),"37",worker)==:withdrawn
        reloaded=G.attach!(NamedTuple[],journal,next.history,after,new_scene,"37",worker,empty)
        @test reloaded.purpose==:continue && reloaded.id==offer.id
        durable=G.commitment(reloaded,(;common_probe=reloaded.probe),reloaded.command)
        @test isnothing(durable.plan) && durable.current.origin=="36"
        nextrow=last(read_prefix(archive,38))
        @test durable.issued==nextrow.command
        following=A.action_frame_diff("38","37",nextrow.command,next.frame,nextrow.frames;progress=(1,1))
        G.feedback!(journal,durable,G.settle(durable,following,nextrow.frames))
        @test journal.live.step==3 && journal.live.receipts==["37","38"]
        @test G.continue_plan(book.live,next.history,next.model,next.frame,[6],
            G.legal_bindings([6],new_scene),Set(["36"]),"37",worker)==:withdrawn
        missed=G.commitment(offer,(;),(1,-1,-1))
        different=A.action_frame_diff("37","36",(1,-1,-1),t.frame,[t.frame])
        abstained=G.settle(missed,different,[t.frame])
        @test abstained.status==:not_dispatched && !hasproperty(abstained,:windows)
        @test_throws ErrorException G.settle(missed,evidence,row.frames)
        book=G.Memory()
        G.feedback!(book,missed,abstained)
        @test isnothing(book.live) && isempty(book.successes)
        movement=copy(last(row.frames))
        x,y=first(first(offer.plan.members))
        movement[y+1,x+1] ⊻= 0x01
        changed=A.action_frame_diff("37","36",row.command,t.frame,[movement])
        failure=G.settle(chosen,changed,[movement])
        @test failure.relation==:member_counterexample && !failure.continuation
        # The prefix is real. These two mutated micro-fixtures exercise
        # classification only and are never credited as public actions.
        side=copy(last(row.frames))
        side[1,1] ⊻= 0x01
        changed=A.action_frame_diff("37","36",row.command,t.frame,[side])
        partial=G.settle(chosen,changed,[side])
        @test partial.residual_only && partial.continuation && only(partial.windows).missed==0
        alternative=G.worker_selection(worker,"37",(;actions=[(1,-1,-1),(2,-1,-1)],costs=[2,1],
            changes=[1,1],predictions=[[(1,1),(1,1)],[(1,1),(1,1)],[(2,2),(1,2)],[nothing,(1,3)]],
            supported=false,proof=nothing))
        @test alternative.result.selected==1 && alternative.result.classes==3
        @test alternative.result.separated==[1,0] && alternative.result.unknown==[1,0]
    end
end
end
