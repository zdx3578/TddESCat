module RepeatedCoverage
using TddESCat,Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
const f=fill(UInt8(4),3,4)
function entry(id,previous,frame;action=1)
    obs=T.PublicObservation("unknown","run",[frame],"NOT_FINISHED",0,1,Dict("id"=>action),[1,2,3],nothing)
    (;event=Dict("event_id"=>id,"before_ref"=>previous),observation=obs)
end
function add!(k,label;v=9)
    dest=copy(f);dest[2,2]=v
    start=entry("p"*label,nothing,copy(f))
    finish=entry(label,start.event["event_id"],dest)
    push!(k.trials,T.PublicTrial(T.motion_example(start,finish),finish.observation.action,T.observed_effects(start,finish)))
end
offer(id;chosen=nothing,rank=(3,0))=(;rank,action=Dict("id"=>id),follow=nothing,experiment=nothing,
                                   chosen,unvisited=true)
function select(m,k,entry,offers;locked)
    prefix=T.prepare_response_prefix!(m,k,entry,Dict();locked,require_sources=false)
    T.adjacent_selection(m,k,entry,offers;locked,prefix)
end
function test_coverage()
    m=A.Memory(;solve=N.solve)
    k=T.OnlineKnowledge()
    head=entry("now",nothing,copy(f))
    choices=[offer(1),offer(2),offer(3)]
    run(offers=choices;locked=false)=select(m,k,head,offers;locked)
    @test isnothing(run().coverage)
    add!(k,"a")
    @test isnothing(run().coverage)
    add!(k,"b")
    @test isnothing(run(;locked=true).coverage)
    @test isnothing(run([choices[1],offer(2;rank=(4,0))]).coverage)
    @test isnothing(run([offer(1;chosen=(;control=true)),choices[2]]).coverage)
    @test isnothing(run([merge(choices[1],(;unvisited=false)),choices[2]]).coverage)
    pick=run()
    @test pick.coverage.index==2 && pick.item==choices[2]
    @test pick.coverage.query.mode==:repeated && pick.coverage.query.sources==["a","b"]
    @test pick.route.proposal==pick.route.baseline==(1,-1,-1)
    @test isnothing(T.coverage_proposal(m,f,[1,2],pick.route))
    @test isnothing(T.coverage_proposal(m,f,[1,2,3],merge(pick.route,(;changed=true))))
    ticket=T.adjacent_commitment(m,head,pick.item.action,pick,:base)
    @test ticket.coverage.issued && ticket.coverage.base && !ticket.adopted
    @test ticket.forecast.command==(2,-1,-1) && issubset(["a","b"],ticket.reads)
    if haskey(ENV,"TDDE_COVERAGE_CASE")
        T.atomic_json(ENV["TDDE_COVERAGE_CASE"],ticket)
    end
    other=T.adjacent_commitment(m,head,choices[3].action,run(),:endpoint)
    @test !other.coverage.issued && !other.coverage.base && !other.adopted
    @test other.forecast.command==(3,-1,-1)
    pop!(k.trials)
    @test isnothing(run().coverage)
    add!(k,"c";v=10)
    @test isnothing(run().coverage)
end
@testset "同一公开输入已由独立开局确认时优先尝试同分开放命令" begin
    N.with_backend(test_coverage,N.contract())
end
function public_entry(row)
    observation=T.PublicObservation(row["game_id"],"public",T.matrix_frame.(row["frame"]),
        row["state"],row["levels_completed"],row["win_levels"],row["action"],
        row["available_actions"],row["full_reset"])
    (;event=row,observation)
end
function public_replay()
    data=T.read_json(joinpath(@__DIR__,"../../docs/changelog/2026-12-26-V21共同程序与参照系/evidence/reset-coverage/public.json"))
    m=A.Memory(;solve=N.solve)
    k=T.OnlineKnowledge()
    choices=[merge(offer(6),(;action=Dict{String,Int}(c["action"]),rank=Tuple(c["rank"])))
             for c in data["choices"]]
    @test length(choices)==28
    for sample in data["samples"]
        start,finish=public_entry.(sample)
        @test isnothing(select(m,k,start,choices;locked=false).coverage)
        push!(k.trials,T.PublicTrial(T.motion_example(start,finish),finish.observation.action,
                                     T.observed_effects(start,finish)))
    end
    head=public_entry(data["head"])
    pick=select(m,k,head,choices;locked=false)
    @test pick.route.baseline==(6,9,52)
    @test pick.coverage.index==2 && pick.coverage.alternative==(6,10,51)
    @test pick.coverage.query.sources==[s[2]["event_id"] for s in data["samples"]]
    ticket=T.adjacent_commitment(m,head,pick.item.action,pick,:base)
    @test ticket.coverage.issued && ticket.coverage.base && !ticket.adopted
    if haskey(ENV,"TDDE_COVERAGE_CASE")
        T.atomic_json(ENV["TDDE_COVERAGE_CASE"]*".public",ticket)
    end
end
@testset "真实重开局回执只恢复到发令前" begin
    N.with_backend(public_replay,N.contract())
end
@testset "模型诊断不能代替可签发的共同控制" begin
    @test T.proposal_reason([],String[],false)=="uncovered"
    @test T.proposal_reason([],["published_joint_effects"],false)=="unqualified_joint_effects"
    @test T.proposal_reason([],["published_joint_effects","unresolved_condition"],false)==
        "unqualified_joint_effects,unresolved_condition"
    @test T.proposal_reason([1],["published_joint_effects"],true)=="published_joint_effects"
    @test T.proposal_reason([1],String[],false)=="competing_predictions"
end
end
