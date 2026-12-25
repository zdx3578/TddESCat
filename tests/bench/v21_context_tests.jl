# Pure operator checks on arrays. No environment, game-specific rules or solver session.
using Test
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: Command, Memory, EffectArchive, boundary!, concrete, observe!,
    remember_effect!, context_forecast, spatial_forecast, patch_scan!, TemporalKey
include(joinpath(@__DIR__,"../../scripts/v21_progress.jl"))

const Ordinary = (1,-1,-1)
const Undo = (7,-1,-1)
const NoSites = Set{Tuple{Int,Int}}()

function input_pair(left=2; row=2, marker=0)
    frame=zeros(UInt8,5,12)
    frame[row,left:left+1] .= [1,2]
    frame[row,left+2]=marker
    frame
end

function record_pair!(archive,event,frame; values=(2,1),timed=false,command=Ordinary)
    outcome=copy(frame)
    outcome[findfirst(==(1),frame)]=values[1]
    outcome[findfirst(==(2),frame)]=values[2]
    change=concrete(string(event),string(event-1),command,frame,[outcome])
    clock=timed ? [(0,edit...) for edit in change.endpoint] : Stroke[]
    remember_effect!(archive,frame,change,clock)
    change
end

@testset "Translation requires one complete match and prior evidence" begin
    archive=EffectArchive()
    memory=Memory()
    source=input_pair()
    pending=input_pair(8;row=4)
    request()=context_forecast(archive,memory,pending,Ordinary,falses(size(pending)))
    initial=request()
    @test isempty(initial.prediction.edits) && isempty(initial.prediction.reads)
    record_pair!(archive,1,source)
    source .= 0
    frozen=request()
    @test frozen.context.spatial.choice.offset==(6,2)
    @test frozen.prediction.edits==[(0,7,3,1,2),(0,8,3,2,1)]
    @test isempty(frozen.original.edits) && isempty(frozen.prediction.confirmed)
    @test Set(frozen.prediction.reads)==Set(["0","1"])
    @test request()==frozen && length(archive.events)==1
    @test isempty(initial.prediction.edits) && isempty(initial.prediction.reads)
    pending[1,3:4] .= [1,2]
    @test isempty(request().prediction.edits)
    pending[1,3:4] .= 0
    pending[4,9]=0
    @test isempty(request().prediction.edits)
    @test_throws ErrorException record_pair!(archive,1,input_pair())
    @test_throws ErrorException record_pair!(archive,2,input_pair();command=Undo)
    @test archive.events==Set(["1"])
end

@testset "Contradictions need a held-out success and all tied guards" begin
    archive=EffectArchive()
    success=input_pair(;marker=7)
    failure=input_pair(;marker=3)
    evaluate(frame)=spatial_forecast(archive.cases[1],frame,NoSites)
    record_pair!(archive,8,success)
    record_pair!(archive,9,failure;values=(1,2))
    before=evaluate(success)
    @test before.opposed==before.mixed==1 && isempty(before.added)
    record_pair!(archive,10,success)
    validated=evaluate(success)
    @test validated.choice.positive==["8","10"] && validated.choice.negative==["9"]
    @test validated.choice.guards==[(3,1,7)]
    @test validated.recovered==1 && length(validated.added)==2
    @test isempty(evaluate(failure).added) && isempty(before.added)
    record_pair!(archive,11,failure;timed=true)
    @test evaluate(success).choice.positive==["8","10"]
    record_pair!(archive,12,success;values=(1,2))
    @test isempty(evaluate(success).added)

    tied=EffectArchive()
    success[2,1]=7
    failure[2,1]=3
    record_pair!(tied,1,success)
    record_pair!(tied,2,failure;values=(1,2))
    record_pair!(tied,3,success)
    @test length(spatial_forecast(tied.cases[1],success,NoSites).choice.guards)==2
    success[2,1]=3
    @test isempty(spatial_forecast(tied.cases[1],success,NoSites).added)
end

@testset "Equally supported translations must agree regardless of insertion order" begin
    for alternative in ((3,4),(2,4))
        archive=EffectArchive()
        record_pair!(archive,1,input_pair())
        record_pair!(archive,2,input_pair(5);values=alternative)
        pending=input_pair(8)
        expected=alternative[1]==2 ? [(7,1,1,2)] : AdjacentEffects.Edit[]
        for pool in (archive.cases[1],reverse(archive.cases[1]))
            @test spatial_forecast(pool,pending,NoSites).added==expected
        end
    end
    # A repeated partial observation cannot silently refill the disputed addresses.
    archive=EffectArchive()
    record_pair!(archive,1,input_pair(4))
    record_pair!(archive,2,input_pair(4))
    other=input_pair(5)
    other[1,5]=7
    record_pair!(archive,3,other;values=(3,4))
    pending=input_pair(8)
    partial=patch_scan!(archive.local_index[1],pending,nothing,nothing,Ordinary;require_repeated=true)
    @test partial[2,8:9]==[2,1]
    answer=context_forecast(archive,Memory(),pending,Ordinary,falses(size(pending)))
    @test answer.context.spatial.ambiguous==[(7,1),(8,1)]
    @test isempty(answer.context.local_edits) && isempty(answer.prediction.edits)
end

@testset "Local agreement requires distinct settled events" begin
    archive=EffectArchive()
    frame=input_pair()
    local_values()=patch_scan!(archive.local_index[1],frame,nothing,nothing,Ordinary;require_repeated=true)
    record_pair!(archive,1,frame)
    @test all(==(-1),local_values())
    record_pair!(archive,2,frame)
    @test local_values()[2,2:3]==[2,1]
    record_pair!(archive,3,frame;values=(1,2))
    @test local_values()[2,2:3]==[-1,-1]
    @test isempty(context_forecast(archive,Memory(),frame,Ordinary,falses(size(frame))).prediction.edits)
end

@testset "Clock evidence cannot reappear as ownership after a boundary" begin
    archive=EffectArchive()
    frame=input_pair()
    for event in 1:2
        record_pair!(archive,event,frame;timed=true)
        observed=last(archive.cases[1])
        @test observed.outcome[2,2:3]==[2,1]
        @test isempty(observed.transferable) && isempty(observed.support)
    end
    for query in (frame,input_pair(8))
        mask=trues(size(query))
        answer=context_forecast(archive,Memory(),query,Ordinary,mask)
        @test isempty(answer.prediction.edits) && isempty(answer.prediction.confirmed)
        @test !any(mask)
    end
end

@testset "Only a previously confirmed prediction retains confirmation" begin
    archive=EffectArchive()
    record_pair!(archive,1,input_pair())
    memory=Memory()
    frame=input_pair(8;row=5)
    for event in 2:5
        outcome=copy(frame)
        outcome[3,event]=9
        change=concrete(string(event),string(event-1),Ordinary,frame,[outcome])
        observe!(memory,change,frame)
        frame=outcome
        event<4 && continue
        mask=trues(size(frame))
        answer=context_forecast(archive,memory,frame,Ordinary,mask)
        @test answer.original.confirmed==answer.prediction.confirmed
        @test answer.prediction.proven==answer.original.proven
        @test answer.prediction.predicted==answer.original.predicted+2
        @test !any(mask[5,8:9])
        @test all(source->parse(Int,source)<=event,answer.prediction.reads)
        if event==4
            @test answer.prediction.confirmed==[(0,4,2,0,9)]
        else
            @test isempty(answer.prediction.confirmed)
            @test haskey(memory.fibers[TemporalKey].sequence.forecast,(5,2))
        end
    end
    # The same current temporal address blocks speculative insertions, even on a pause.
    memory.fibers[TemporalKey].sequence.forecast[(7,4)]=(1,1)
    answer=context_forecast(archive,memory,frame,Ordinary,trues(size(frame)))
    @test all(edit->edit[1:3]!=(0,7,4),answer.prediction.edits)
    track=Exploration(;archive)
    routed=pursue!(track,memory,frame,[7],pairs->error("undo must not compare forecasts"))
    @test routed.forecast.command==Undo && isempty(routed.forecast.edits)
    @test isempty(routed.route.target) && isempty(routed.route.reads)
    mask=trues(size(frame))
    undone=context_forecast(archive,memory,frame,Undo,mask)
    @test isempty(undone.prediction.edits) && isempty(undone.prediction.reads) && !any(mask)
    boundary!(memory)
    @test isnothing(memory.previous) && isempty(memory.fibers)
    restored=context_forecast(archive,memory,frame,Ordinary,mask)
    @test restored.prediction.edits==[(0,7,4,1,2),(0,8,4,2,1)]
    @test isempty(restored.prediction.confirmed)
end
