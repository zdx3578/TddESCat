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

function search_client(mode;repeat=false,missing=false,withdraw=false,refute=false)
    d=history()
    plan=ask(d).plan
    k=T.OnlineKnowledge()
    prior=obs(d.frame,1)
    Base.ScopedValues.with(T.SEARCH_HISTORY=>d,T.SEARCH_MODE=>mode) do
        issue=T.freeze_search(k,prior,plan,10)
        sealed=Dict{String,Any}("generated_reads"=>plan,T.SEARCH_TICKET=>issue)
        @test T.verify_search(k,prior,sealed,10)
        if mode in (:no_discovery,:no_failure)
            @test !hasproperty(issue,:terminal) && isempty(issue.requests)
            return
        end
        found=issue.terminal
        @test found.steps==[("domain_reads",1)] && !found.claim.control
        item=only(found.claim.rows)
        @test item.value==4 && only(found.latest)==1
        @test only(issue.requests).conflict==["a1","a2"] && only(plan.rows).value===nothing
        altered=reseal(issue,(;terminal=merge(found,(;latest=[4]))))
        @test_throws ErrorException T.verify_search(k,prior,merge(sealed,Dict(T.SEARCH_TICKET=>altered)),10)
        groups=Dict("a$i"=>"o$i" for i in 1:10)
        repeat && (groups["a10"]="o2")
        missing && delete!(groups,"a5")
        withdraw && push!(k.dependencies.invalid,item.program)
        frame=refute ? UInt8[4 1 0] : UInt8[4 4 0]
        record=Ref{Any}(nothing)
        after=obs(frame,2)
        function observe(h,delta,shared,streams,actual)
            s=(;prefix="a10",h.anchor,phase=:after,reader=plan,after,groups,menu=[1,2,3,4,5],
                generation=k.dependencies.generation,protection=issue.protection,permissions=issue.reads,
                issue.build,issue.catalog)
            event=T.ObservedRefinement(:receipt,s.prefix,issue,h.paths,shared,streams,actual)
            result=T.advance_search!(k,s,event)
            record[]=result.record
            @test T.advance_search!(k,s,event).record==result.record
            result.groups
        end
        G.advance!(d,A.action_frame_diff("a10",d.before,plan.command,d.frame,[frame]);observe)
        payment=record[].terminal
        @test !payment.control && !record[].applied
        if withdraw
            @test payment.status=="withdrawn" && !haskey(k.dependencies.owners,found.claim.id)
            return
        end
        @test only(payment.result.uses).status==(refute ? "refuted" : "supported")
        @test payment.separation==(repeat ? "overlap" : missing ? "unknown" : "separate")
        allowed=!(repeat || missing || mode==:shadow)
        @test payment.eligible==allowed
        @test payment.provenance!=T.terminal_basis(merge(groups,Dict("a3"=>"other")),issue,"a10").provenance
        @test haskey(k.dependencies.owners,found.claim.id)==(allowed && mode!=:no_retention)
        v=only(payment.comparison)
        @test v.errors==Int(refute) && v.baseline==v.latest==(refute ? 1 : 2)
        @test v.net==(allowed ? (refute ? 0 : 2) : nothing)
        @test v.increment==v.net
        refute && @test all(x->x.status!="known",ask(d).claim.rows)
    end
end

@testset "未满足的原读数合约调用软件，分开结算观测、独立性和强对照" begin
    for mode in T.SEARCH_MODES
        search_client(mode)
    end
    for kw in ((;repeat=true),(;missing=true),(;refute=true),(;withdraw=true))
        search_client(:full;kw...)
    end
    N.with_backend(N.contract()) do
        search_client(:full)
    end
end
end
