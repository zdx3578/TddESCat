module PhaseStreamTests
using Test
include("../bench/v22_phase_stream.jl")
const P=PhaseStudy
const T=P.T
const G=P.G
const A=P.A
const N=P.N

@testset "只让先前已付命令参与逐阶段签发，实收后逐证撤回" begin
    prior=zeros(UInt8,4,4)
    edited=copy(prior)
    edited[1,3]=4
    frames=[prior,edited,prior]
    obs=T.PublicObservation("unknown","unknown",[prior],"NOT_FINISHED",0,2,Dict("id"=>0),[6],false)
    N.with_backend(N.contract()) do
        d=G.begin!(G.History(),"e0",prior)
        k=T.OnlineKnowledge()
        deltas=A.ActionFrameDiff[]
        for (i,(x,y)) in enumerate([(0,0),(3,3),(0,1),(1,0),(1,1)])
            before=d.before
            ref="e$i"
            N.begin_dispatch!()
            cmd=(6,x,y)
            offer=P.obligations(k,d,obs,cmd,i)
            binding=offer["action"]
            after=T.PublicObservation("unknown","unknown",frames,"NOT_FINISHED",0,2,binding,[6],false)
            event=Dict{String,Any}("event_id"=>ref,"sequence"=>i,"action"=>binding,"before_ref"=>before,
                "completion"=>"confirmed","response_blob"=>"public$i")
            result=P.payment!(k,d,obs,after,event,offer)
            proof=P.probe(k,deltas,obs,offer,result.check["generated_reads"],ref)
            if i==5
                @test proof.qualified && length(proof.changes)==2
                @test all(r->r.retired==proof.id,proof.changes)
                @test any(r->isnothing(r.restored),proof.changes)
                @test all(r->isnothing(r.restored) || !hasproperty(r.restored,:region),proof.changes)
                @test proof.id ∉ k.dependencies.invalid
            end
            push!(deltas,A.action_frame_diff(ref,before,cmd,prior,frames;menu=[6]))
        end
        @test_throws ErrorException P.matching(Dict("op"=>"ask","answer"=>1),("op",))
    end
end
end
