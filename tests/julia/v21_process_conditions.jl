module ProcessConditionTests
using Test,TddESCat
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory

function entry(label,previous,images,id=1)
    obs=T.PublicObservation("unknown","run",images,"NOT_FINISHED",0,1,Dict("id"=>id),[1,2,7],nothing)
    (;event=Dict("event_id"=>label,"before_ref"=>previous),observation=obs)
end

function dispatch(memory,knowledge,prior)
    T.refresh_adjacent!(memory,knowledge,prior.event["event_id"])
    prop=A.choose(memory,last(prior.observation.frames),[(2,-1,-1),(1,-1,-1)])
    T.adjacent_commitment(memory,prior,Dict("id"=>1),prop,:other)
end

function confirm!(knowledge,ticket,prior,images,label)
    after=entry(label,prior.event["event_id"],images)
    effects=T.observed_effects(prior,after)
    boundary=T.receipt_query_boundary(prior.observation,after.observation)
    verdict=T.adjacent_settlement(ticket,prior,after,effects.pattern,boundary)
    changes=NamedTuple[]
    T.process_learning!(changes,ticket,verdict,label)
    push!(knowledge.trials,T.PublicTrial(T.motion_example(prior,after),after.observation.action,effects))
    after,verdict,changes
end

function exercise()
    memory=A.Memory(;solve=N.solve)
    knowledge=T.OnlineKnowledge()
    f=fill(UInt8(4),4,6)
    g=copy(f)
    g[2,4]=8
    images=[g,f]
    start=entry("reset",nothing,[f])
    issued=dispatch(memory,knowledge,start)
    @test isnothing(issued.information)
    next,verdict,changes=confirm!(knowledge,issued,start,images,"1")
    @test isnothing(verdict.information) && isempty(changes)
    probe=dispatch(memory,knowledge,next)
    @test probe.information.mode==:candidate && !probe.information.separate
    after2,v2,two=confirm!(knowledge,probe,next,images,"2")
    @test v2.information.outcome==:unchanged && isempty(two)
    restart=entry("gap","2",[f],7)
    cross=dispatch(memory,knowledge,restart)
    @test cross.information.mode==:candidate && cross.information.separate
    @test cross.information.expected==T.semantic_hash([[(3,1,4,8)],[(3,1,8,4)]])
    @test cross.information.sources==["1","2"] && !cross.information.applied
    after3,v3,three=confirm!(knowledge,cross,restart,images,"3")
    @test v3.information.outcome==:repeated && only(three).consumer=="ordered_process_test"
    disposition=T.receipt_learning_effects(three,String[])
    @test disposition.primary=="protocol" && isempty(disposition.revisions) && isempty(disposition.reused)
    ready=dispatch(memory,knowledge,after3)
    @test ready.information.mode==:repeated && ready.information.applied
    @test ready.generation.ordered.status==:process && ready.generation.ordered.count==2
    @test Set(ready.information.support) ⊆ Set(ready.reads)
    @test ready.information==dispatch(A.Memory(),knowledge,after3).information
    @test isnothing(A.process_query(memory.generated,f,(1,-1,-1),[1,7],N.solve,N.equalize))
    @test isnothing(A.process_query(memory.generated,f,(7,-1,-1),[1,2,7],N.solve,N.equalize))
    @test isnothing(A.process_query(memory.generated,g,(1,-1,-1),[1,2,7],N.solve,N.equalize))
    push!(knowledge.dependencies.invalid,"3")
    revoked=dispatch(memory,knowledge,after3)
    @test revoked.information.mode==:candidate && "3" ∉ revoked.reads
    empty!(knowledge.dependencies.invalid)
    @test dispatch(memory,knowledge,after3).information==ready.information
    after4,v4,four=confirm!(knowledge,ready,after3,[f],"4")
    @test v4.information.outcome==:refuted && length(four)==1
    conflict=dispatch(memory,knowledge,after4)
    @test !conflict.information.applied
    @test conflict.information.labels==[1,1,1,2]
    @test conflict.information.mode==:ambiguous && isnothing(conflict.information.expected)
    @test !isempty(conflict.information.cuts)
    A.boundary!(memory;retain_level=true)
    @test A.process_register(memory.generated.ordered,5)==(-1,-1,-1,-1,-1,-1,0)
    again=A.process_query(memory.generated,f,(1,-1,-1),[2,7,1],N.solve,N.equalize)
    @test again.query.support==["1","3"] && again.query.mode==:repeated
    @test again.query.mask==1 && again.query.separate
    @test A.reuse_process(again,(;edits=[(0,3,1,4,8)]),:unchanged)==:unchanged
    if haskey(ENV,"TDDE_PROCESS_CASE")
        T.atomic_json(ENV["TDDE_PROCESS_CASE"],(;test=[cross.information,ready.information,conflict.information],
            changes=[three,four],outcomes=[v3.information,v4.information],category=conflict.category))
    end
end

@testset "跨段重复与过程分歧只改变对应条件" begin
    exercise()
    if !isnothing(N.contract())
        N.with_backend(N.contract()) do
            exercise()
        end
    end
end
end
