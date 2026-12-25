using Test,TddESCat
module GeneratedEffectTests
using Test,TddESCat
const T=TddESCat
const A=T.AdjacentEffects

function wave(k;turned=false,reverse=false,old=4,new=2)
    f=fill(UInt8(8),9,16)
    f[4,:].=old
    f[4,1:k].=new
    reverse && (f=f[:,end:-1:1])
    turned ? permutedims(f) : f
end

function sample!(bank,k,next;key=(2,-1,-1),options...)
    a,b=wave(k;options...),wave(next;options...)
    diff=A.edits(a,b)
    i=length(bank.history)
    A.sweep_learn!(bank,A.EffectTrial(a,b,key,string(i+1),string(i),length(diff),bank.segment),diff)
end

@testset "从动作反统一到新位置的前沿读取" begin
    for reverse in (true,false), turned in (true,false), (old,new) in ((4,2),(9,6))
        opts=(;reverse,turned,old,new)
        bank=A.SweepBank()
        for k in 0:3
            sample!(bank,k,k+1;opts...)
        end
        frame=wave(4;opts...)
        vals,defs=A.sweep_predict(bank,frame,(1,-1,-1),A.Edit[])
        @test A.sweep_apply(frame,A.Edit[],vals)==A.edits(frame,wave(5;opts...))
        @test length(defs)==1 && only(defs).distinct==4
        @test only(defs).q==4 && only(defs).delta==1
        @test isempty(first(A.sweep_predict(bank,frame,(7,-1,-1),A.Edit[])))
        @test isempty(first(A.sweep_predict(bank,frame[2:end,:],(1,-1,-1),A.Edit[])))
        sample!(bank,4,3;opts...)
        @test isempty(first(A.sweep_predict(bank,frame,(1,-1,-1),A.Edit[])))
    end
    @test A.sweep_rate([1,1,1])==1
    @test A.sweep_rate([1,0,1,0])==1
    @test A.sweep_rate([1,0,1,0],1)==0
    @test isnothing(A.sweep_rate([0,0,3]))
    @test isnothing(A.sweep_rate(Int[]))
    @test_throws ErrorException sample!(A.SweepBank(),0,1;key=(7,-1,-1))
    bank=A.SweepBank()
    for i in 0:4
        sample!(bank,i,i+1)
    end
    a=wave(5)
    b=wave(6)
    b[4,2]=13
    changes=A.edits(a,b)
    A.sweep_learn!(bank,A.EffectTrial(a,b,(2,-1,-1),"6","5",length(changes),bank.segment),changes)
    @test isempty(first(A.sweep_predict(bank,b,(2,-1,-1),A.Edit[])))
    bank.segment+=1
    sample!(bank,0,1)
    vals,_=A.sweep_predict(bank,wave(1),(2,-1,-1),A.Edit[])
    @test A.sweep_apply(wave(1),A.Edit[],vals)==A.edits(wave(1),wave(2))
end

function public_entry(label,prev,frame,id=1)
    obs=T.PublicObservation("test","run",[frame],"NOT_FINISHED",0,1,Dict("id"=>id),[1,2,7],nothing)
    (;event=Dict("event_id"=>label,"before_ref"=>prev),observation=obs)
end
function issue(memory,knowledge,prior)
    T.refresh_adjacent!(memory,knowledge,prior.event["event_id"])
    choices=[(2,-1,-1),(1,-1,-1)]
    prop=A.choose(memory,last(prior.observation.frames),choices)
    T.adjacent_commitment(memory,prior,Dict("id"=>1),prop,:other)
end

@testset "同关历史公开重建、隔离、撤证与恢复" begin
    memory=A.Memory()
    knowledge=T.OnlineKnowledge()
    before=public_entry("a",nothing,wave(0))
    for (i,ref) in enumerate(["b","c","d","e","f"])
        # A gap clears ordered training. Only independent, already settled
        # relations may still be applied to a newly bound public frame.
        if i==4
            before=public_entry("gap","d",wave(3),7)
        end
        next=public_entry(ref,before.event["event_id"],wave(i))
        effects=T.observed_effects(before,next)
        push!(knowledge.trials,T.PublicTrial(T.motion_example(before,next),next.observation.action,effects))
        before=next
        warm=issue(memory,knowledge,next)
        cold=issue(A.Memory(),knowledge,next)
        @test warm==cold
        @test warm.forecast.command==(1,-1,-1)
        @test length(warm.generation.programs.sweeps)==1
        @test all(e->first(e)!=0 || Base.tail(e) in A.edits(wave(i),wave(i+1)),warm.forecast.edits)
        @test warm.forecast.predicted==1
        @test length(memory.generated.sweeps.history)==i
        @test length(memory.history.events)==(i<=3 ? i : i-3)
    end
    original=issue(memory,knowledge,before)
    @test "c" in original.reads
    push!(knowledge.dependencies.invalid,"c")
    changed=issue(memory,knowledge,before)
    @test "c" ∉ changed.reads
    @test [r.event for r in memory.generated.sweeps.history]==["b","e","f"]
    @test changed==issue(A.Memory(),knowledge,before)
    delete!(knowledge.dependencies.invalid,"c")
    @test issue(memory,knowledge,before)==original
    A.boundary!(memory)
    @test isempty(memory.generated.sweeps.history)
end
end
