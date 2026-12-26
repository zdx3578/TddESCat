module V22ReaderRuntime
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../bench/v22_response_fixture.jl"))

N.with_backend(N.contract()) do
    @testset "真实签发前的同距反例、生成程序、冻结与竞争贡献" begin
        k=T.OnlineKnowledge()
        m=A.Memory(solve=N.solve)
        initial=fill(UInt8(9),6,7)
        initial[2:3,3].=1
        after=copy(initial); after[2:3,3].=0
        for (i,(x,image)) in enumerate(((3,after),(1,initial)))
            root=observation("s$i",nothing,initial,Dict("id"=>0),2i-1)
            step=observation("e$i","s$i",image,Dict("id"=>6,"x"=>x,"y"=>1),2i)
            record!(k,root,step)
        end
        shifted=observation("u",nothing,circshift(initial,(1,1)),Dict("id"=>0),5)
        prefix=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        @test prefix.stamp.settled==2 && (4,2) in prefix.points
        @test prefix.plan.counts[:reader_uses]==1
        decision=T.ranked_public_actions(k,shifted.observation,[0],Dict{T.PublicActionKey,Int}(),1;
            role_points=prefix.points)
        assigned=T.admit_response_roles(prefix,m,k,shifted,decision,1)
        report=T.freeze_response_domain(assigned,decision.ranked)
        p=only(report.programs)
        @test p.axes==["generated"] && ["offsets"] in p.alternatives
        @test p.obstruction==(1,2) && p.reader.definitions==29
        @test !isempty(p.reader.policies)
        contract=only(assigned.allowed)
        frame=last(shifted.observation.frames)
        claim=T.operational_claim(m.quotient.responses,contract,frame,shifted.observation.available_actions,0)
        @test claim.command==(6,4,2) && claim.opponent==(6,2,2)
        @test claim.targets==[(3,2,1,0),(3,3,1,0)]
        if !isempty(ARGS)
            pack(t)=(;before=t.sample.before_id,event=t.sample.event_id,command=T.action_key(t.action),
                 prior=collect.(eachrow(t.sample.before)),after=collect.(eachrow(t.sample.after)))
            T.atomic_json(only(ARGS),(;report,history=pack.(k.trials),
                frame=collect.(eachrow(frame)),candidates=[(;row.action) for row in decision.ranked]))
        end
        # Withdrawing a future binding must fail before issuing a command.
        e=contract.offer
        delete!(e.role.reader.observed,(e.command[2]-e.origin[1],e.command[3]-e.origin[2]))
        @test_throws ErrorException T.operational_claim(m.quotient.responses,contract,frame,shifted.observation.available_actions,0)
    end
end
end
