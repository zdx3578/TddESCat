module FactorImplementationTests
using Test, TddESCat
const T=TddESCat
const F=T.FactorUses
const N=T.NativeActionCategory
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
const COMMAND=(6,2,0)

function teach!(k,book,tag,at,port)
    # Select slot three on the teachers. The same abstract edit must
    # rebind to slot two on a recipient of a different size.
    raw=[[1,1],[3,4],[2,2],[9,9],[3,5]]
    index=3
    truth=BitVector([true,false])
    base=F.mask_view((;images=raw),index)
    view=F.refine_view(base,[truth])
    old=F.initial_mask(view)
    replacement=NamedTuple[merge(only(old),(;port=8))]
    sample=T.relation_example(view,1,truth)
    lesson(t)=(;at=t,roots=["e$((t+1)÷2)","g$((t+1)÷2)"],sample,raw)
    before=lesson(at)
    later=lesson(at+2)
    witness=(;parent=tag,old,replacement,training=[before],issued=at+1,settled=at+2,
        holdout=later,predecessor=old)
    step=(;index,schema="X",id=tag,extension=(;ports=[port],columns=[truth],proof=nothing))
    F.evolve!(k,book,witness,step,nothing,["evidence/"*tag])
end

function publish(k,book,port;offset=0)
    first=teach!(k,book,"a$offset",offset+5,port)
    second=teach!(k,book,"b$offset",offset+9,port)
    @test first.reason=="source" && second.state=="generated"
    @test second.proof.portable==(;version=1,phase="before",width=5,ports=[(3,last(port))])
    second
end

function bidder(book)
    c=COMMAND
    samples=NamedTuple[]
    for i in 2:12
        frame=i==12 ? UInt8[1 8 8] : i==10 ? UInt8[1 9 9] : UInt8[9 9 9]
        writes=i==12 ? Dict(1=>264) : Dict{Int,Int}()
        push!(samples,(;event="e$i",before="e$(i-1)",command=c,frame,writes))
    end
    d=(;anchor="e1",before="e12",frame=ones(UInt8,1,3),samples)
    forecasts=[(;command=c,effects=[(;phase=0,members=[(1,0),(2,0)],value=6)])]
    snap=(;anchor=d.anchor,prefix=d.before,permissions=(;mode="full"),protection=(;remaining=2))
    groups=Dict("e$i"=>"g$i" for i in 1:20)
    proposal(;store=book,cmd=c,input=d,roots=groups,invalid=Set{String}())=
        F.proposal(store,input,[cmd],forecasts,(;offer=nothing),roots,snap,invalid)
    (;d,groups,proposal)
end

function rebound(port)
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    learned=publish(k,book,port)
    (;d,groups,proposal)=bidder(restore(book))
    trial=proposal()
    @test !isnothing(trial)
    isnothing(trial) && return
    @test trial.extension.program==learned.proof.portable
    @test trial.extension.events==(last(port)<0 ? ["e11","e12"] : String[])
    @test trial.extension.columns==T.semantic_hash([[true,false,false]])
    @test trial.events==["e12","e11","e10"] && trial.command==COMMAND
    @test trial.predicted==[6,6] && trial.removed==[8,8] && trial.sites==[2,3]
    @test trial.result==T.semantic_hash([8,6,6]) && trial.guaranteed==5 && trial.work==6
    @test trial==proposal(store=restore(book))
    @test isnothing(proposal(cmd=(6,1,0))) && isnothing(proposal(cmd=(7,-1,-1)))
    @test isnothing(proposal(invalid=Set([T.semantic_hash(trial.extension.program)])))
    @test isnothing(proposal(invalid=Set([learned.proof.usage])))
    broken=restore(book)
    broken.stats[F.EDITS*"X"].portable.ports[1]=(1,3)
    @test_throws ErrorException proposal(store=broken)
    if last(port)<0
        disconnected=deepcopy(d)
        disconnected.samples[end]=merge(last(disconnected.samples),(;before="wrong"))
        @test isnothing(proposal(input=disconnected))
        @test isnothing(proposal(roots=merge(groups,Dict("e11"=>"g3"))))
    end
    if !isempty(ARGS) && endswith(ARGS[1],".jsonl")
        open(ARGS[1],"a") do stream
            println(stream,T.JSON.json((;port,learned,trial)))
        end
    end
end

function alternate()
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    a=publish(k,book,(2,5))
    b=publish(k,book,(2,5);offset=8)
    usage=b.proof.usage
    @test a.id!=b.id && a.definition==b.definition && usage==a.proof.usage
    @test b.proof.path_ids==[a.id,b.id] && isdisjoint(a.roots,b.roots)
    source=k.dependencies.owners[usage].origin
    @test length(source.proof_paths)==2 && issetequal(source.required_reads,["X",a.definition])
    for (path,record) in zip(source.proof_paths,(a,b))
        @test record.id in path && issubset(record.roots,path) && issubset(record.parents,path)
    end
    book=restore(book)
    pick()=F.cleared(book,F.EDITS*"X",k.dependencies.invalid)
    @test only(pick().chain).id==b.id
    changed=T.withdrawal_projection(k.dependencies;withdrawn=[a.definition])
    @test issubset([usage,a.id,b.id],changed.isolated)
    @test usage in T.withdrawal_projection(k.dependencies;withdrawn=["g3","g10"]).isolated
    first=T.revalidate_consumers!(k.dependencies;withdrawn=["g9"])
    @test usage in first.preserved && b.id in first.isolated && a.id ∉ first.isolated
    @test only(pick().chain).id==a.id && pick().roots==a.roots
    @test bidder(book).proposal(invalid=k.dependencies.invalid).id==a.id
    # Group ten is also a donor for this new caller. Revoking a donor
    # prevents the trial even when another proof of the editor survives.
    @test isnothing(bidder(book).proposal(invalid=union(k.dependencies.invalid,["g10"])))
    T.invalidate_dependents!(k.dependencies,["g3"])
    @test usage in k.dependencies.invalid && isnothing(pick())
end

@testset "独立完整证明路径、扩展端口重绑和祖先撤回" begin
    N.with_backend(N.contract()) do
        alternate()
        rebound((2,5))
        rebound((2,-1))
    end
end
end
