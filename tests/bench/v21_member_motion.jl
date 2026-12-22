# Load the original unissued ticket and replay only the already paid
# member facts. Compare both methods without requesting a successor.
include("v21_member_prefix.jl")
using Test

function member_at_ticket(public,output)
    store=T.RunStore(public)
    head=T.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]
    m=T.parse_json(String(T.read_blob(store,head)))
    run=T.unpack_epoch_graph(store,m["graph"])["run"]
    ticket=run.ticket
    @test ticket.before==m["event"]
    @test isnothing(T.verify_cognitive_decision(store,ticket;verify_storage=true))
    state=run.state
    index=state.knowledge.dependencies
    use=only(c.control_use for c in ticket.arbitration.contracts if
        T.motion_application_use(get(c,:control_use,nothing)))
    before=ticket.before
    event=T.experiment_event(store,before)
    obs=T.experiment_entry(store,event).observation
    groups=state.confirmations.seen
    action=use.definition.action
    @test use.before_ref==before
    @test !haskey(index.owners,T.MEMBER_CURSOR)
    replay=member_prefix(public,event["sequence"];revise=true,reuse=true,index)
    @test last(replay.rows).event==before
    forecast(ix)=T.member_forecast(ix,Set{String}(),obs,before,action;revise=true,reuse=true)
    f=forecast(index)
    function apply(ix,members)
        offers=Dict{String,NamedTuple}(use.question=>use)
        T.freeze_spatial_replications!(offers,store;application=(index=ix,groups=groups,members=members))
        frozen=offers[use.question]
        @test isnothing(T.check_motion_application(ix,frozen,true;members,obs))
        return frozen
    end
    original=apply(index,nothing)
    upgraded=apply(index,f)
    a=upgraded.application
    route=last(a.rows).member
    decision=T.parse_json(T.JSON.json((;question_contracts=[(;control_use=upgraded)])))
    request=Dict("before_ref"=>before,"action"=>action)
    @test isnothing(T.verify_member_motion!(index,obs,f,request,decision))
    @test !hasproperty(first(a.rows),:member)
    @test first(a.rows)==first(original.application.rows)
    @test route.method==only(f.reopenings).reuse.method
    @test a.preferred=="displacement" && original.application.preferred=="same_site"
    @test !a.separate && original.application.separate
    @test last(a.rows).prediction==last(original.application.rows).prediction
    @test last(a.rows).scope!=last(original.application.rows).scope
    @test_throws ErrorException T.check_motion_application(index,upgraded,true;members=nothing,obs)
    @test_throws ErrorException T.check_motion_application(index,original,true;members=f,obs)
    @test_throws ErrorException T.check_motion_application(index,upgraded,true;members=f)
    for key in route.evidence
        cut=deepcopy(index)
        T.invalidate_dependents!(cut,[key])
        @test_throws ErrorException T.check_motion_application(cut,upgraded,true;members=f,obs)
        @test apply(cut,forecast(cut))==original
    end
    cut=deepcopy(index)
    T.invalidate_dependents!(cut,[a.grant])
    @test forecast(cut)==f
    @test_throws ErrorException apply(cut,f)
    unaffected=deepcopy(index)
    T.invalidate_dependents!(unaffected,["missing"])
    @test apply(unaffected,forecast(unaffected))==upgraded
    println((;route.changes,route.translated,route.repainted,a.preferred,a.separate,withdrawals=length(route.evidence)))
    isfile(output) && error("Preserve old results")
    T.atomic_json(output,(;head,seal=ticket.decision_sha256,before,members=f,application=a,
        original=original.application,issued=0))
end

@testset "用已独立验证的成员预测改写真实重遇票的整帧求值" begin
    member_at_ticket(ARGS...)
end
