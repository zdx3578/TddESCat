using Test
using TddESCat
const T=TddESCat

function seal(q)
    core=Base.structdiff(q,(;q.seal))
    (;core...,seal=T.response_digest(core))
end

@testset "方法计划内部逐项闭合，拒绝整体删掉有效调用后重新封存" begin
    k=T.OnlineKnowledge()
    p=zeros(UInt8,2,4)
    function tick(i,action,x)
        frame=copy(p)
        plan=T.freeze_generated_methods(k,frame,"r$(i-1)",(action,-1,-1),i;version=8)
        p[1,1]=x
        T.settle_generated_methods!(k,plan,frame,p,"r$i","r$i")
    end
    tick(1,1,0)
    tick(2,2,1)
    tick(3,1,0)
    q=T.freeze_generated_methods(k,p,"r3",(1,-1,-1),4;version=8)
    @test !isempty(q.calls)
    c=first(q.calls)
    mutations=[
        (;calls=NamedTuple[],unknown=q.unknown+sum(length(a.members) for a in q.calls)),
        (;calls=[q.calls;c]),
        (;calls=[merge(c,(;expected=c.expected+1));q.calls[2:end]]),
        (;calls=[merge(c,(;members=[c.members;c.members]));q.calls[2:end]]),
        (;calls=[merge(c,(;inputs=c.inputs .+ 1));q.calls[2:end]]),
        (;unknown=q.unknown+1),
        (;skipped=q.skipped+1),
        (;fibre=merge(q.fibre,(;eligible=q.fibre.eligible+1,unserved=q.fibre.unserved+1))),
    ]
    for change in mutations
        fake=seal(merge(q,change))
        @test_throws ErrorException T.settle_generated_methods!(deepcopy(k),fake,p,p,"r4","r4")
    end
    active=copy(T.revision_history(k).active)
    paid=T.settle_generated_methods!(k,q,p,p,"r4","r4")
    @test !isempty(paid.uses)
    @test T.check_method_returns(active,q,paid,p,true,Dict())
    for loss in (NamedTuple[],[paid.uses;first(paid.uses)],
            [merge(first(paid.uses),(;status=:refuted));paid.uses[2:end]])
        @test_throws ErrorException T.check_method_returns(active,q,merge(paid,(;uses=loss)),p,true,Dict())
    end
end


@testset "方法读数、空答、同组与生成器改动逐项核对" begin
    scope=("001","010")
    previous="base"
    c=(;id="i",purpose=:reuse,member=1,head=0,call="c",answer=1,scope,source=previous,generation=1)
    p=(;fibre=(;calls=[c],source=previous,probes=[]),before="b",sequence=10)
    b=(;before="b",at=21,event="e",child=nothing,paid=[(;call="c")])
    ledger=(;batches=Dict((previous,scope)=>[b]))
    h=(;active=Dict("i"=>(;events=["a"],groups=["a"])),fibre=ledger)
    actual=Dict((:reuse,0,1)=>1)
    x=(;c.call,c.source,c.member,c.generation,c.answer,status=:supported,actual=1)
    receipt=(;uses=[x],revisions=NamedTuple[],publication=nothing)
    check(r;group="e",available=true)=T.check_fibre_returns(nothing,h,p,r,"e",group,actual,available,Dict())
    @test check(receipt)
    @test_throws ErrorException check(receipt;group="b")
    @test_throws ErrorException check(receipt;available=false)
    @test_throws ErrorException check(merge(receipt,(;uses=NamedTuple[])))
    @test_throws ErrorException check(merge(receipt,(;revisions=[(;scope,id="unissued")])))
    for key in ((;actual=0),(;answer=0),(;call="other"),(;status=:unknown),(;generation=2))
        @test_throws ErrorException check(merge(receipt,(;uses=[merge(x,key)])))
    end
    b.paid[1]=(;call="stolen")
    @test_throws ErrorException check(receipt)
end
