module ResponseSources
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory

function entry(i,frame)
    action=Dict("id"=>i==0 ? 0 : 1)
    observation=T.PublicObservation("response","test",[frame],"NOT_FINISHED",0,1,action,[1,2],false)
    event=Dict("event_id"=>"r$i","before_ref"=>i==0 ? nothing : "r$(i-1)","action"=>action,
        "response_blob"=>"frame$i","sequence"=>i+1,"command_ref"=>"command$i","completion"=>"confirmed")
    (;event,observation)
end

N.with_backend(N.contract()) do
    @testset "从原始动作对象来源限制、撤证、重并和恢复" begin
        knowledge=T.OnlineKnowledge()
        index=knowledge.dependencies
        frames=[UInt8[0 0 1;2 2 3],UInt8[1 1 1;2 2 3],UInt8[1 0 1;2 2 3],UInt8[1 0 1;2 2 3]]
        entries=[entry(i-1,f) for (i,f) in pairs(frames)]
        for i in 1:3
            a,b=entries[i],entries[i+1]
            facts=T.observed_effects(a,b)
            t=T.PublicTrial(T.motion_example(a,b),b.observation.action,facts)
            push!(knowledge.trials,t)
            @test_throws ErrorException T.response_source_roots(index,t)
            T.read_action_object!(index,a,b,facts.pattern,"d$i",(),Dict())
            @test Set(T.response_source_roots(index,t))==Set(["r$(i-1)","r$i","frame$(i-1)",
                "frame$i","d$i","action-object/r$i"])
        end
        refresh(m,id)=T.refresh_adjacent!(m,knowledge,id;require_sources=true).quotient.responses
        m=A.Memory(solve=N.solve)
        @test isempty(refresh(m,"r0").records)
        @test length(refresh(m,"r1").records)==1
        all=refresh(m,"r3")
        @test length(all.ports[:endpoint].groups)==2
        @test refresh(m,"r3")===all
        push!(index.invalid,"d2")
        trimmed=refresh(m,"r3")
        @test length(trimmed.ports[:endpoint].groups)==1
        @test !haskey(trimmed.roots,"r1") || trimmed.roots["r1"]==[1]
        @test trimmed.counters[:retired]==1
        @test length(trimmed.records)==2
        @test !haskey(trimmed.by_event,"r2")
        fresh=refresh(A.Memory(solve=N.solve),"r3")
        @test fresh.ports[:process].groups==trimmed.ports[:process].groups
        delete!(index.invalid,"d2")
        restored=refresh(m,"r3")
        @test length(restored.records)==3
        @test restored.ports[:endpoint].groups==all.ports[:endpoint].groups
        push!(index.invalid,T.action_object_owner("r1"))
        @test !haskey(refresh(m,"r3").by_event,"r1")
    end
end
end
