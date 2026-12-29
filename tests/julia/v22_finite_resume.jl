module FiniteResumeTests
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const operations=[[1,2,2,1],[2,1,0,1,1,0],[3,1,1,1,0,0,0,1]]
const sig=T.finite_signature([2,16],[2,2,2],[1,1,1],operations;available=[0,0,1],phase=1)
const facts=[[0,0,0,0,0,0],[0,0,1,0,0,1],[0,1,0,1,0,0],[0,1,1,0,1,0],[0,1,2,0,0,1]]
const src=[(;at=1,before="prior",event="paid",rows=facts)]
step(k)=T.construct_finite!(k,sig,"scope",src;work=1)
restore(k)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
pages(w)=w.kernel.sequence
page(c=nothing)=T.finite_synthesis(sig,facts;work=1,cursor=c)
finish(c)=T.finite_synthesis(sig,facts;work=100,cursor=c)

@testset "同一已保存前缀可重开、分支并在每次新预算下前进" begin
    k=T.OnlineKnowledge()
    N.with_backend(N.contract()) do
        p=step(k)
        @test p.total==1 && p.visited==0
    end
    k=restore(k)
    N.with_backend(N.contract()) do
        second=step(k)
        @test second.total==2
        restored=restore(k)
        a=step(k)
        b=step(restored)
        @test a.total==b.total==3
        @test T.finite_counts(a)==T.finite_counts(b)
        @test a.token!=b.token
        @test finish(a)==finish(b)
        for i in 4:39
            p=step(k)
            @test p.status==:pending && p.total+p.visited==i
        end
        final=step(k)
        @test final.status==:complete
        single=T.construct_finite!(T.OnlineKnowledge(),sig,"scope",src;work=40)
        @test single.definition==final.definition
        @test T.live_finite(k,final.definition,"scope",2)==:live
    end
end

@testset "旧令牌、旁支、闭包中段与撤证不得串用原生状态" begin
    N.with_backend(N.contract()) do
        w=N.CHANNEL[]
        sealed=page()
        for edit in ((;token=sealed.token+1),(;total=2),(;covered=1),(;attempts=1),(;routes=5),
                (;session=sealed.session+1),(;stamp="other"),(;key="other"))
            @test_throws ErrorException page(merge(sealed,edit))
        end
        @test_throws ErrorException T.finite_synthesis(sig,facts[1:4];work=1,cursor=sealed)
        start=pages(w)
        next=page(sealed)
        @test pages(w)==start+1
        again=page(sealed)
        @test pages(w)==start+3
        @test T.finite_counts(again)==T.finite_counts(next)
        # At ten units the domain is complete and the closure has a
        # nontrivial frontier. Evict its native state and check exact replay.
        old=T.finite_synthesis(sig,facts;work=10)
        @test old.total==old.visited==5 && old.covered==5 && old.examined>5
        for _ in 1:T.FINITE_HOT_SLOTS
            page()
        end
        @test length(w.finite_leases)==T.FINITE_HOT_SLOTS
        start=pages(w)
        @test page(old).visited==6
        @test pages(w)==start+2
        @test finish(old)==finish(nothing)
        peers=[page() for _ in 1:T.FINITE_HOT_SLOTS]
        for invalid in ((;total=0,visited=0),(;visited=-1),(;examined=0))
            forged=merge(old,invalid)
            seq=pages(w)
            @test_throws ErrorException page(merge(forged,(stamp=T.finite_stamp(forged),)))
            @test pages(w)==seq
        end
        forged=merge(old,(attempts=old.attempts+1,))
        @test_throws ErrorException finish(merge(forged,(stamp=T.finite_stamp(forged),)))
        # The failed replay replaced the oldest peer in the native ring.
        @test page(first(peers)).total==2
        @test finish(old).status==:complete
        k=T.OnlineKnowledge()
        @test step(k).total==1
        denied=[(;at=2,before="second",event="refuted",rows=[[0,0,0,0,1,0]])]
        @test T.construct_finite!(k,sig,"scope",denied;work=1).total==1
        @test T.construct_finite!(k,sig,"scope",src;work=50).status==:conflict
    end
end
end
