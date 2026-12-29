module DomainReadsTests
using Test, TddESCat
const T=TddESCat
const G=T.GeneratedReads
const A=T.AdjacentEffects
const N=T.NativeActionCategory

obs(f,c)=T.PublicObservation("anon","ep",[f],"NOT_FINISHED",0,1,Dict("id"=>c),[1,2,3,4,5],false)
start()=G.begin!(G.History(),"a0",UInt8[9 9 0])
function add!(d,c,v)
    event="a"*string(length(d.samples)+1)
    G.advance!(d,A.action_frame_diff(event,d.before,(c,-1,-1),d.frame,[UInt8[v v 0]]))
end
function ask(d,c=2;invalid=())
    plan=G.freeze(d,T.DependencyIndex(),obs(d.frame,1),d.before,Dict("id"=>c))
    claim=G.domain_reads(d,plan,invalid)
    (;plan,claim)
end
function reseal(p,fields)
    body=merge(Base.structdiff(p,(;seal=nothing)),fields)
    (;body...,seal=T.semantic_hash(body))
end
function history()
    d=start()
    for (c,v) in ((1,9),(1,1),(2,4),(3,1),(2,4),(3,1),(1,1),(3,9),(2,1))
        add!(d,c,v)
    end
    d
end

@testset "原调用者缺答才提出新问题，原冲突继续否决同域" begin
    d=start()
    @test isnothing(ask(d).claim)
    add!(d,1,9)
    add!(d,1,1)
    @test only(ask(d).claim.rows).status=="no_support"
    add!(d,2,1)
    @test only(ask(d).claim.rows).status=="singleton"
    add!(d,2,1)
    (;plan,claim)=ask(d)
    @test only(plan.rows).status=="inseparable"
    @test only(claim.rows).status=="known" && !claim.control
    @test only(claim.rows).proof.keys==[[1],[2]]
    @test only(claim.rows).proof.rebound==[[2],[1]]
    @test only(claim.rows).support==[3,4]
    @test only(claim.rows).veto==[1,2]
    @test only(claim.rows).value==1
    add!(d,1,9)
    @test only(ask(d,1).claim.rows).status=="veto"
    @test isnothing(only(ask(d,1).claim.rows).value)
    @test_throws ErrorException G.domain_reads(d,plan,())
end

function exercise()
    d=history()
    (;plan,claim)=ask(d)
    r=only(claim.rows)
    @test r.sites==[1,2] && r.status=="known" && r.value==4 && r.support==[3,5]
    @test r.proof.keys==[[1,2]] && r.proof.witnesses==[[(1,7),(2,9)]]
    @test r.proof.rebound==[nothing,nothing]
    @test only(ask(d;invalid=(r.caller,)).claim.rows).status=="withdrawn"
    @test only(ask(d;invalid=(r.program,)).claim.rows).status=="retired"
    @test_throws ErrorException ask(d;invalid=("a3",))
    @test_throws ErrorException G.domain_reads(d,reseal(plan,(;rows=[merge(only(plan.rows),(;sites=[1]))])),())
    @test_throws ErrorException G.domain_reads(d,reseal(plan,(;rows=[merge(only(plan.rows),(;conflict=(3,4)))])),())
    @test_throws ErrorException G.domain_reads(d,reseal(plan,(;reads=plan.reads[2:end])),())
    @test G.domain_permissions(plan,claim,())
    @test !G.domain_permissions(plan,claim,("a5",))
    @test !G.domain_permissions(plan,claim,(r.program,))
    @test !G.domain_permissions(plan,merge(claim,(;rows=[merge(r,(;value=1))])),())
    @test !G.domain_permissions(plan,nothing,())
    index=T.DependencyIndex()
    @test only(G.settle_domain!(index,plan,claim,nothing,"a10").uses).status=="unknown"
    @test !haskey(index.owners,claim.id)
    good=G.settle_domain!(index,plan,claim,UInt8[4 4 0],"a10")
    @test only(good.uses).status=="supported"
    @test index.owners[claim.id].origin.control===false
    @test_throws ErrorException G.settle_domain!(index,plan,claim,UInt8[4 1 0],"a10")
    @test only(G.settle_domain!(T.DependencyIndex(),plan,claim,UInt8[4 1 0],"a10").uses).status=="refuted"
    for ref in ("a1","a3","a5","a10",r.caller,r.program)
        copy=deepcopy(index)
        T.invalidate_dependents!(copy,[ref])
        @test claim.id in copy.invalid && claim.id ∉ index.invalid
    end
    add!(d,2,1)
    worse=only(ask(d).claim.rows)
    @test worse.status=="conflict" && isnothing(worse.value) && worse.split==[3,10]
    claim
end
@testset "逐位置实收，整组失效，锁定 CAP 与原生读数等价" begin
    local pure=exercise()
    N.with_backend(N.contract()) do
        count=N.CHANNEL[].kernel.sequence
        @test exercise()==pure
        @test N.CHANNEL[].kernel.sequence>count
    end
end
end
