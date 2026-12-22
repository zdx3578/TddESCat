# Re-evaluate the pre-dispatch inputs of an interrupted original transaction.
# This never issues a command and has no successor to settle.
using TddESCat, Test
const T = TddESCat

function replay(public,output)
    store=T.RunStore(public)
    head=T.read_json(joinpath(public,"learning","cognitive-current.json"))["manifest"]
    m=T.parse_json(String(T.read_blob(store,head)))
    run=T.unpack_epoch_graph(store,m["graph"])["run"]
    ticket=run.ticket
    @test ticket.before==m["event"]
    @test T.verify_cognitive_decision(store,ticket;verify_storage=true)===nothing
    state=run.state
    index=state.knowledge.dependencies
    use=only(c.control_use for c in ticket.arbitration.contracts if
        T.motion_application_use(get(c,:control_use,nothing)))
    offers=Dict{String,NamedTuple}(use.question=>use)
    T.freeze_spatial_replications!(offers,store;application=(;index,groups=state.confirmations.seen))
    upgraded=offers[use.question]
    @test Base.structdiff(upgraded,(application=nothing,))==use
    @test isnothing(T.check_motion_application(index,upgraded,true))
    a=upgraded.application
    @test all(r->r.prior.status==:new,a.rows)
    @test all(r->last(r.sources) in use.replication.witnesses,a.rows)
    for ref in (a.grant,a.payment.resolution,a.common...)
        cut=deepcopy(index)
        T.invalidate_dependents!(cut,[ref])
        @test_throws ErrorException T.freeze_spatial_replications!(copy(offers),store;
            application=(index=cut,groups=state.confirmations.seen))
    end
    ispath(output) && error("Use a fresh report file")
    T.atomic_json(output,(;head,seal=ticket.decision_sha256,before=ticket.before,application=a,issued=0))
end

@testset "在原始授权重遇票上分别复算两条画面预测" begin
    replay(ARGS...)
end
