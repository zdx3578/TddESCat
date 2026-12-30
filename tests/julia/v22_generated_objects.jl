module GeneratedObjectTests
using TddESCat, Test
const T=TddESCat
const G=T.GeneratedReads
const O=T.GeneratedObjects
const A=T.AdjacentEffects
const N=T.NativeActionCategory

obs(frames,action;state="NOT_FINISHED",level=0,guid="episode")=T.PublicObservation("anonymous",guid,
    frames,state,level,1,action,[1,2,3,4,5,6],false)
event(n,action)=Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,
    "action"=>action,"response_blob"=>"blob$n","completion"=>"confirmed")

function start(frame)
    history=G.History()
    G.begin!(history,"e0",frame)
    (;history,index=T.DependencyIndex())
end

function issue(state,n,action)
    e=event(n,action)
    before=obs([state.history.frame],Dict("id"=>0))
    read=G.freeze(state.history,state.index,before,e["before_ref"],action)
    plan=O.freeze(state.history,state.index,before,e["before_ref"],read)
    @test O.permissions(state.history,state.index,before,e["before_ref"],read,plan)
    (;before,read,plan,e)
end

function turn!(state,n,frames,code=1;collecting=nothing)
    action=code isa Int ? Dict("id"=>code) : code
    (;before,read,plan,e)=issue(state,n,action)
    after=obs(frames,action)
    settlement=G.settle!(state.index,before,after,e,read)
    result=O.settle!(state.index,before,after,e,read,plan)
    generation=state.index.generation
    @test result==O.settle!(state.index,before,after,e,read,plan)
    @test generation==state.index.generation
    if !isnothing(collecting)
        frame(f)=[Int.(collect(r)) for r in eachrow(f)]
        row=(;event=e,prior=(;frame=frame.(before.frames),available_actions=before.available_actions),
            data=(;frame=frame.(frames),),decision=(;generated_reads=read,generated_objects=plan,generated_read_version=1),
            check=(;generated_reads=settlement,generated_objects=result))
        push!(collecting,row)
    end
    delta=A.action_frame_diff(e["event_id"],e["before_ref"],T.action_key(action),last(before.frames),frames)
    G.advance!(state.history,delta)
    (;before,read,plan,e,after,result,settlement)
end

function situation(;collecting=nothing)
    frame(a,r)=UInt8[a a r; 0 0 0]
    state=start(frame(1,0))
    source=turn!(state,1,[frame(2,0),frame(3,0)];collecting)
    @test isempty(source.plan.calls)
    @test only(source.settlement.candidates).members==[(0,0),(1,0)]
    reset=turn!(state,2,[frame(1,4)],2;collecting)
    @test isempty(reset.plan.calls)
    changed=turn!(state,3,[frame(1,4),frame(3,4)];collecting)
    @test length(changed.plan.calls)==1
    q=only(changed.plan.calls)
    @test q.members==[1,2] && q.word==[(1,1,2),(2,2,3)]
    @test q.sources==q.bound==[1]
    @test q.outside==[(3,0,4)]
    @test q.status=="issued" && !changed.plan.control && !changed.plan.identity
    v=only(changed.result.verdicts)
    @test v.terminal.status=="supported"
    @test v.process.status=="refuted" && v.process.wrong==[1,2]
    @test v.preservation.status=="supported" && v.outside==0
    @test q.path in state.index.invalid && v.process.id in state.index.invalid
    @test q.hold ∉ state.index.invalid && v.preservation.id ∉ state.index.invalid
    @test !any(in(state.index.invalid),changed.read.reads)
    @test_throws ErrorException O.settle!(state.index,changed.before,obs([frame(3,4)],Dict("id"=>1)),
        changed.e,changed.read,changed.plan)
    turn!(state,4,[frame(1,5)],2;collecting)
    (;history=state.history,index=state.index)
end

@testset "跨场合完整旧作用保留成员、分开终点和过程并局部撤证" begin
    situation()
end

frame(a,r)=UInt8[a a r; 0 0 0]
function initial(;first=2,second=first,collecting=nothing)
    state=start(frame(1,0))
    turn!(state,1,[frame(first,0),frame(3,0)];collecting)
    turn!(state,2,[frame(1,0)],2;collecting)
    twice=turn!(state,3,[frame(second,0),frame(3,0)];collecting)
    @test isempty(twice.plan.calls) && twice.plan.counts.same==1
    turn!(state,4,[frame(1,4)],2;collecting)
    state
end

function positive(;collecting=nothing)
    state=initial(;collecting)
    s=turn!(state,5,[UInt8[2 2 4;0 0 9],frame(3,4)];collecting)
    q=only(s.plan.calls)
    @test q.bound==[1,3] && q.preserve
    v=only(s.result.verdicts)
    @test v.process.status=="supported" && v.terminal.status=="supported"
    @test v.preservation.wrong==[6] && v.outside==1
    @test q.hold in state.index.invalid && q.path ∉ state.index.invalid
    @test state.index.owners[v.process.id].origin.proof_paths==[["e0","e1"],["e2","e3"]]
    T.invalidate_dependents!(state.index,["e3"])
    @test v.process.id ∉ state.index.invalid
    T.invalidate_dependents!(state.index,["e1"])
    @test v.process.id in state.index.invalid
    s.result
end

@testset "旧域保护按逐窗作用，多个完整证明只撤回最后失据的投影" begin
    paid=positive()
    N.with_backend(N.contract()) do
        @test positive()==paid
    end
end

@testset "同端点异过程不强选，短窗口分开未读与确凿违反" begin
    state=initial(;second=4)
    paid=turn!(state,5,[frame(2,4),frame(3,4)])
    @test length(paid.plan.calls)==2
    @test all(r->r.status=="ambiguous",paid.plan.calls)
    @test all(r->r.terminal.status=="supported" && isnothing(r.process),paid.result.verdicts)
    state=initial()
    paid=turn!(state,5,[frame(2,4)])
    v=only(paid.result.verdicts)
    @test v.process.status=="unknown" && v.process.missing==2
    @test v.terminal.status=="refuted"
    @test only(paid.plan.calls).path ∉ state.index.invalid
    state=initial()
    paid=turn!(state,5,[UInt8[2 3 4;0 0 0]])
    v=only(paid.result.verdicts)
    @test v.process.status=="refuted" && v.process.wrong==[2] && v.process.missing==1
    @test v.terminal.wrong==[1] && v.terminal.correct==1
end

@testset "整组消失、缩域重签、反向角色、伪造前驱和越界支付拒绝" begin
    state=initial()
    (;before,read,plan,e)=issue(state,5,Dict("id"=>1))
    original=only(plan.calls)
    reseal(p)=merge(p,(;seal=T.semantic_hash(Base.structdiff(p,(;seal=nothing)))))
    for bad in (merge(plan,(calls=NamedTuple[],)),merge(plan,(control=true,)),
                merge(plan,(calls=[merge(original,(members=[1],))],)),
                merge(plan,(calls=[merge(original,(bound=[1],))],)),
                merge(plan,(calls=[merge(original,(roles=[99],))],)),
                merge(plan,(domains=[[(1,3)]],)))
        @test_throws ErrorException O.permissions(state.history,state.index,before,"e4",read,reseal(bad))
    end
    after=obs([frame(3,4)],e["action"];level=1)
    @test_throws ErrorException O.settle!(state.index,before,after,merge(e,Dict("before_ref"=>"e0")),read,plan)
    @test_throws ErrorException O.settle!(state.index,before,after,merge(e,Dict("completion"=>"sent")),read,plan)
    boundary=O.settle!(state.index,before,after,e,read,plan)
    @test boundary.status!="settled" && isempty(boundary.verdicts)
    @test !haskey(state.index.owners,original.path)
end

@testset "点击坐标、外部条件与局部角色保留" begin
    state=start(frame(1,0))
    click=Dict("id"=>6,"x"=>2,"y"=>0)
    turn!(state,1,[frame(3,0)],click)
    turn!(state,2,[frame(1,1)],2)
    trial=issue(state,3,merge(click,Dict("x"=>1)))
    @test isempty(trial.plan.calls)
    turn!(state,3,[frame(1,1)],click)
    turn!(state,4,[UInt8[1 1 0;0 1 0]],2)
    old=issue(state,5,click)
    q=only(old.plan.calls)
    @test !isempty(q.guards) && any(g->g[3]==3 && g[4]==0 && g[5]==3,q.guards)
    @test q.outside==[(5,0,1)]
    role=(;rows=[(;sites=[1],status="known",value=2),(;sites=[2],status="known",value=3)],extent=(1,2),untouched=0)
    @test O.terminal(role,O.assignment(role),q,obs([UInt8[2 3]],click)).exchange==(1,2)
end

if !isempty(ARGS)
    @assert length(ARGS)==1 && !ispath(ARGS[1])
    rows=NamedTuple[]
    situation(;collecting=rows)
    T.atomic_json(ARGS[1],rows)
end

end
