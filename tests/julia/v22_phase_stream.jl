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

module PhaseQuestionTests
using Test
using ..PhaseStreamTests: P,T,G,A,N

@testset "新命令仅由已见遗漏推导，整类撤证与重构均不污染实际账本" begin
    prior=zeros(UInt8,4,4)
    edited=copy(prior)
    edited[1,3]=4
    frames=[prior,edited,prior]
    obs=T.PublicObservation("unknown","unknown",[prior],"NOT_FINISHED",0,2,Dict("id"=>0),[6],false)
    N.with_backend(N.contract()) do
        d=G.begin!(G.History(),"e0",prior)
        k=T.OnlineKnowledge()
        deltas=A.ActionFrameDiff[]
        seeds=Set(["e1","e2"])
        paid=Set{G.Command}()
        for i in 1:7
            N.begin_dispatch!()
            study=P.discover(d,paid,seeds)
            if i<3
                @test isnothing(study)
                cmd=i==1 ? (6,0,0) : (6,3,3)
            else
                @test !isnothing(study)
                cmd=study.command
                @test cmd ∉ paid
                @test study.loss.site==3 && study.loss.phase==2 && study.loss.observed==4
                @test i!=3 || cmd==(6,0,3)
            end
            before=d.before
            ref="e$i"
            offer=P.obligations(k,d,obs,cmd,i)
            removed=i<3 ? nothing : P.cohort(d,offer,seeds)
            binding=offer["action"]
            after=T.PublicObservation("unknown","unknown",frames,"NOT_FINISHED",0,2,binding,[6],false)
            event=Dict{String,Any}("event_id"=>ref,"sequence"=>i,"action"=>binding,"before_ref"=>before,
                "completion"=>"confirmed","response_blob"=>"public$i")
            result=P.payment!(k,d,obs,after,event,offer)
            if i>2
                proof=P.challenge_group(k,deltas,obs,offer,result.check["generated_reads"],removed)
                @test proof.all.refs==["e$j" for j in 1:i-1]
                @test isnothing(proof.all.restored) && isnothing(proof.masked)
                @test proof.initial.refs==["e1","e2"]
                @test proof.all.retired ∉ k.dependencies.invalid
                @test i!=3 || isnothing(proof.initial.restored)
            end
            push!(paid,cmd)
            push!(deltas,A.action_frame_diff(ref,before,cmd,prior,frames;menu=[6]))
        end
        @test isnothing(P.discover(d,Set((6,x,y) for x=0:3 for y=0:3),seeds))
    end
end
end

module PhaseRenewalTests
using Test
using ..PhaseStreamTests: P,G

@testset "仅在已核无合法提问后回到新画面取样" begin
    commands=Set{G.Command}([(6,2,2)])
    pending=(;command=(6,2,3),before="origin")
    @test P.accept_offer(pending,(6,2,3),"origin",true,false,commands)
    @test !P.accept_offer(pending,(6,2,3),"different",true,false,commands)
    @test !P.accept_offer(pending,(6,1,1),"origin",true,false,commands)
    @test !P.accept_offer(nothing,(6,1,1),"origin",true,false,commands)
    @test !P.accept_offer(nothing,(6,1,1),"origin",false,true,commands)
    @test !P.accept_offer(nothing,(6,2,2),"origin",true,true,commands)
    @test P.accept_offer(nothing,(6,1,1),"origin",true,true,commands)
end
end

module PhaseFailureTests
using Test
using ..PhaseStreamTests: P,T,G,A,N

@testset "只有实际已付且被推翻的单一预测才能激活下一轮" begin
    prior=zeros(UInt8,4,4)
    edited=copy(prior)
    edited[1,3]=4
    frames=[prior,edited,prior]
    obs=T.PublicObservation("unknown","unknown",[prior],"NOT_FINISHED",0,2,Dict("id"=>0),[6],false)
    N.with_backend(N.contract()) do
        d=G.begin!(G.History(),"e0",prior)
        k=T.OnlineKnowledge()
        for (i,cmd) in enumerate([(6,0,0),(6,3,3),(6,1,1),(6,1,2)])
            before=d.before
            ref="e$i"
            N.begin_dispatch!()
            ticket=P.obligations(k,d,obs,cmd,i)
            binding=ticket["action"]
            after=T.PublicObservation("unknown","unknown",i==4 ? [edited] : frames,
                "NOT_FINISHED",0,2,binding,[6],false)
            event=Dict{String,Any}("event_id"=>ref,"sequence"=>i,"action"=>binding,"before_ref"=>before,
                "completion"=>"confirmed","response_blob"=>"public$i")
            result=P.payment!(k,d,obs,after,event,ticket)
            receipt=result.check["generated_reads"]
            cause=P.paid_loss(k,ticket,receipt,ref)
            if i<4
                @test isnothing(cause)
            else
                @test cause.event==ref && cause.before=="e3" && cause.command==cmd
                @test cause.id==receipt.region.id && cause.mismatch.site==3 && cause.mismatch.phase==1
                @test !k.dependencies.owners[cause.id].origin.qualified
                @test_throws ErrorException P.paid_loss(k,ticket,receipt,"e3")
                @test_throws ErrorException P.paid_loss(k,ticket,merge(receipt,(;source="wrong")),ref)
            end
        end
    end
end
end

module PhaseBalanceTests
using Test
using ..PhaseStreamTests: P,G,A
@testset "不同有序作用各自保留缺口，重复同轴不能替代独立的完整命令" begin
    before=zeros(UInt8,6,6)
    d=G.begin!(G.History(),"r0",before)
    paid=Set{G.Command}()
    seeds=Set{String}()
    for (i,(x,y,which)) in enumerate([(0,0,1),(4,4,2),(5,5,2),(0,0,1),(1,1,1),(4,5,2)])
        edit=copy(before)
        edit[1,which]=4
        cmd=(6,x,y)
        event="r$i"
        G.advance!(d,A.action_frame_diff(event,d.before,cmd,before,[edit,before];menu=[6]))
        push!(paid,cmd)
        push!(seeds,event)
        if i in (3,4)
            @test P.unpaired(d).event=="r1"
        elseif i>=5
            @test isnothing(P.unpaired(d))
        end
    end
    selected=P.discover(d,paid,seeds;balanced=true)
    @test selected.version==2 && selected.loss.event=="r1"
    @test selected.demand.classes==2 && selected.demand.addresses==2
    @test selected.command ∉ paid
end
end

module PhaseMenuTests
using Test
using ..PhaseStreamTests: P,G,A

@testset "仅凭公开菜单尝试较少实收的相邻命令组合" begin
    frame=zeros(UInt8,2,2)
    d=G.begin!(G.History(),"e0",frame)
    for (i,a) in enumerate((1,2,1,1,2,2))
        q=P.menu_request(d,[2,7,1,6])
        @test q.command==(a,-1,-1) && q.before==d.before && !q.control
        G.advance!(d,A.action_frame_diff("e$i",d.before,q.command,frame,[frame];menu=[1,2]))
    end
    @test isnothing(P.menu_request(d,[6,7]))
    @test P.menu_request(d,[1,5]).command==(5,-1,-1)
end
end
