module GeneratedConditionalTests
using TddESCat, Test
const T=TddESCat
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const producer=(6,3,0)
const caller=(2,-1,-1)
const frame=UInt8[8 8 4 5]
const domain=Set(["a","b","c","d","z","anchor"])

function proposal(;members=[(0,0),(1,0)],unknown=[producer],possible=G.Command[],holds=[(2,0,4)])
    wanted=[(x,y,1) for (x,y) in members]
    plan=(;caller,wanted,holds,candidates=[producer],unknown,possible,universal=G.Command[],blocked=G.Command[])
    counter=(;guard=(2,0,4),source="b",counterexample="c")
    effect=(;members,prior=1,value=9,sources=["b"],phase=0,guard_witnesses=[counter])
    (;plan,effect,command=producer)
end

function sample(ref;command=producer,start=frame,ends=[1,1,4,7],restored=Int[])
    writes=Dict(i=>D.token(Int(start[i]),v) for (i,v) in enumerate(ends) if v!=start[i])
    words=Dict(i=>1 for i in union(keys(writes),restored))
    D.Sample("anchor",ref,command,start,writes,words,2)
end

function held(;mask=domain,confirmations=Dict(k=>k for k in domain),claim=proposal(),first=sample("a"),
        rest=[],extra=G.Clause[],left=["a"],right=["a"],phase=0)
    predictions=Dict(k=>[(;phase,evidence=[(;value=1,sources=refs)])]
        for (k,refs) in [((0,0),left),((1,0),right)])
    history=D.Sample[first,sample("b";command=caller),sample("c";command=caller),rest...]
    context=G.conditional_context(confirmations,extra)
    active=G.purpose_evidence(context,mask,history)
    G.conditional_basis(claim,predictions,active,frame,history,mask,extra)
end

function suite()
    @testset "missing hold requires one verified unchanged occurrence" begin
        branch=held()
        @test branch.refs==["a","b","c"]
        @test branch.evidence.supports==["a"]
        @test branch.evidence.observed==["a"]
        @test branch.evidence.endpoint==1 && branch.evidence.touched==1
        @test isnothing(held(phase=1))
        @test isnothing(held(right=["d"],rest=[sample("d")]))
        @test isnothing(held(first=sample("a";command=(6,2,0))))
        @test isnothing(held(first=sample("a";start=UInt8[7 8 4 5])))
        @test isnothing(held(first=sample("a";restored=[3])))
        @test isnothing(held(first=sample("a";ends=[1,1,7,7])))
        @test isnothing(held(extra=[(3,0,5)]))
        @test isnothing(held(rest=[sample("d";ends=[1,8,4,7])]))
        @test isnothing(held(rest=[sample("d";restored=[3])]))
        @test !isnothing(held(rest=[sample("d";start=UInt8[9 8 4 5],restored=[3])]))
        @test isnothing(held(claim=proposal(unknown=G.Command[])))
        @test isnothing(held(claim=proposal(possible=[producer])))
        @test isnothing(held(claim=proposal(holds=G.Clause[])))
    end
    @testset "confirmation roles cannot be substituted by the same group" begin
        groups=Dict(k=>k for k in domain)
        @test isnothing(held(confirmations=merge(groups,Dict("a"=>"b"))))
        @test isnothing(held(confirmations=merge(groups,Dict("c"=>"a"))))
        @test isnothing(held(mask=setdiff(domain,["b"])))
        @test isnothing(held(mask=setdiff(domain,["a"])))
        @test isnothing(held(mask=setdiff(domain,["c"])))
        result=held(confirmations=merge(groups,Dict("a"=>"b")),rest=[sample("d")],
                    left=["a","d"],right=["a","d"])
        @test result.refs==["d","b","c"]
    end
end
function candidate(;qualified=true,adverse=false,protected=G.Clause[],invalid=Set{String}(),remaining=3)
    arm=(1,-1,-1)
    observations=D.Sample[sample("a"),sample("b";command=caller),sample("c";command=caller),
                          sample("u";command=arm),sample("v";command=caller)]
    adverse && push!(observations,sample("d";restored=[3]))
    reads=["anchor";[s.event for s in observations];"now"]
    groups=Dict(r=>r for r in reads)
    qualified || delete!(groups,"a")
    function effect(id,prior,value,members,ref;guards=G.Clause[],guard_witnesses=NamedTuple[])
        (;id,prior,value,members,guards,guard_witnesses,phase=0,rivals=Int[],sources=[ref],
          evidence=[(;value,sources=[ref])])
    end
    row(command,effects...)=(;command,before="now",reads,effects=NamedTuple[effects...])
    old=effect("old",5,6,[(3,0)],"u")
    preserve=effect("return",6,5,[(3,0)],"v";guards=[(3,0,6)])
    p=proposal()
    fresh=effect("fresh",8,1,p.effect.members,"a")
    goal=effect("goal",1,9,p.effect.members,"b";guards=[p.plan.wanted;p.plan.holds],
                guard_witnesses=p.effect.guard_witnesses)
    forecasts=[row(arm,old),row(producer,fresh)]
    demands=[row(caller,preserve,goal)]
    obs=T.PublicObservation("source","trial",[frame],"NOT_FINISHED",0,1,Dict("id"=>2),[1,2,6],false)
    book=G.Memory()
    build(ctx)=G.prepare(book,obs,"now",[arm,caller,producer],forecasts,demands,remaining;
                         observations,invalid,purpose=ctx)
    base=build(nothing)
    old=build(G.purpose_context(groups,protected))
    trial=build(G.conditional_context(groups,protected))
    @test build(nothing)==base
    @test isnothing(old.offer)
    trial
end

function controls()
    T.NativeActionCategory.begin_dispatch!()
    @testset "conditional proof does not acquire dispatch authority" begin
        trial=candidate()
        @test trial.offer.command==producer && trial.offer.plan.caller==caller
        @test trial.purpose.selection=="conditional" && !trial.purpose.control
        @test trial.purpose.admitted==0 && trial.purpose.missing_terminal==2
        @test trial.purpose.completion.held==[(2,0,4)]
        @test trial.purpose.previous_kind=="abstain"
        @test_throws ErrorException G.freeze(trial,nothing)
        @test isnothing(candidate(;qualified=false).offer)
        @test isnothing(candidate(;adverse=true).offer)
        @test isnothing(candidate(;remaining=1).offer)
        @test isnothing(candidate(;protected=[(3,0,5)]).offer)
        @test isnothing(candidate(;invalid=Set(["a"])).offer)
    end
end
suite()
controls()
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    controls()
end
end
