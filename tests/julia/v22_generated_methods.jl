module GeneratedMethodTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
key(i)=T.Slot(i)
readport(i)=T.Call("read",key(i))
pair(a,b)=T.Call("join",a,b)

function episode(tag,i;op=2,review=1,extra=0)
    old=key(0)
    new=pair(old,readport(op))
    rows=Vector{Int}[[0,3,5],[0,3,7]]
    if op==1
        rows=reverse.(rows)
        rows=[Int[0,r[1],r[2]] for r in rows]
    end
    query=copy(rows[review])
    target=Int[1,2]
    if extra!=0
        new=pair(new,readport(extra))
        x=copy(first(rows))
        x[1+extra]+=6
        push!(rows,x)
        push!(target,2)
    end
    (;at=i,scope=tag,events=[tag*"-"*string(n) for n in eachindex(rows)],test=tag*"-test",
        issued=i+length(rows),settled=i+length(rows)+1,old,new,rows,target,query,actual=target[review],
        ports=Int[op;(extra==0 ? Int[] : [extra])],phase=:before,effect=:pure)
end

function exercise()
    a,b=episode("a",1),episode("b",10;op=1)
    @test T.discover_revision_method(a,b;visible=0).status==:unbound
    r=T.discover_revision_method(a,b)
    @test r.status==:generated
    @test r.body.sorts==["Key","Visible"]
    @test T.discover_revision_method(b,a).definition==r.definition
    @test T.discover_revision_method(a,merge(b,(;test=a.test))).status==:overlap
    @test T.discover_revision_method(a,merge(b,(;issued=b.at))).status==:chronology
    @test T.discover_revision_method(a,merge(b,(;actual=0))).status==:refuted
    @test T.discover_revision_method(a,merge(b,(;phase=:after))).status==:unsafe
    @test T.discover_revision_method(a,merge(b,(;effect=:dispatch))).status==:unsafe
    @test T.discover_revision_method(a,merge(b,(;new=b.old))).status==:unchanged
    @test T.discover_revision_method(a,merge(b,(;ports=[2]))).status==:unbound
    foreign=episode("c",20)
    c=T.materialize_revision(r,foreign.old,[3],4)
    @test c.status==:generated
    @test T.term_shape(c.term)==T.term_shape(pair(foreign.old,readport(3)))
    @test T.materialize_revision(r,foreign.old,Int[],4).status==:missing_port
    @test T.materialize_revision(r,foreign.old,[4],4).status==:missing_port
    @test T.materialize_revision(r,foreign.old,[3],4;effect=:dispatch).status==:unsafe
    @test T.materialize_revision(r,foreign.old,[3],4;withdrawn=[b.test]).status==:withdrawn
    @test T.materialize_revision(r,foreign.old,[3],4;at=b.settled).status==:chronology
    @test T.materialize_revision(r,foreign.old,[3],4;events=[a.test]).status==:overlap
    @test T.revision_prediction(c.term,[[0,2,3,5],[0,2,3,7]],[1,2],[0,3,4,7])==2
    @test isnothing(T.revision_prediction(c.term,[[0,2,3,5],[0,2,3,7]],[1,2],[0,3,4,8]))
    @test isnothing(T.revision_prediction(c.term,[[0,2,3,7],[0,2,3,7]],[1,2],[0,3,4,7]))
    @test T.verify_method_functor(c.functor)
    m=deepcopy(c.functor)
    pop!(m.units)
    @test !T.verify_method_functor(m)
    m=deepcopy(c.functor)
    m.arrows[end]=reverse(m.arrows[end])
    @test !T.verify_method_functor(m)
    @test_throws ArgumentError T.method_functor(T.Call("issue",key(0)),1)
    @test_throws ArgumentError T.method_functor(T.Call("join",key(0),key(1)),2)
    d=T.revision_pushouts(pair(key(0),readport(1)),readport(1),2)
    @test d.status==:rewritten && !isempty(d.deleted) && !isempty(d.kept)
    @test T.revision_pushouts(pair(key(0),readport(1)),readport(1),2;external=[first(d.deleted)]).status==:dangling
    @test T.revision_pushouts(pair(key(0),readport(1)),readport(1),2;identify=[1=>2]).status==:identification
    @test T.revision_pushouts(pair(key(0),readport(1)),readport(1),2;external=[first(d.kept)]).status==:rewritten
    @test length(T.REVISION_SCHEMES)==9
    joint=pair(pair(key(0),readport(1)),readport(1))
    cache=Dict{Any,Any}()
    for scheme in T.REVISION_SCHEMES
        v=T.revision_value(joint,[2,4],scheme;sources=["old","fresh"],generation=1,cache)
        @test v.value==((2,4),4)
        @test v.sources==["old","fresh"]
        @test v.effects==0
        @test T.revision_value(joint,[2,nothing],scheme;cache).status===:unknown
        @test T.revision_value(joint,[2,-1],scheme;cache).status===:unknown
        @test T.revision_value(joint,[2,4],scheme;sources=["old","fresh"],withdrawn=["old"],generation=1,cache).status==:withdrawn
        @test T.revision_value(joint,[2,5],scheme;sources=["old","fresh"],generation=2,cache).value==((2,5),5)
    end
    @test T.revision_value(joint,[2,4],:apo;sources=["old","fresh"],generation=1,cache).reused>0
    hostile=T.Call("join",key(0),readport(1))
    push!(hostile.children,hostile)
    @test_throws ArgumentError T.method_functor(hostile,2)
    changed=merge(r,(;roots=String[]))
    @test T.materialize_revision(changed,foreign.old,[3],4).status==:changed_lineage
    function correction(name,at,n,m)
        src=episode(name,at;op=n,extra=m)
        f=(;parent=r.definition,issued=at-1,settled=at,row=3,event=src.events[3],expected=src.target[1],
           ports=[n],program=T.term_shape(pair(key(0),readport(n))))
        merge(src,(;failure=f))
    end
    ca,cb=correction("f",30,2,1),correction("g",40,1,2)
    learned=T.discover_revision_method(ca,cb;parent=r)
    @test learned.status===:generated
    @test learned.parent==r.definition && learned.generation==r.generation+1
    @test T.discover_revision_method(ca,merge(cb,(;failure=nothing));parent=r).status==:not_a_correction
    @test T.discover_revision_method(ca,merge(cb,(;failure=merge(cb.failure,(;expected=2))));parent=r).status==:not_a_correction
    @test T.discover_revision_method(ca,merge(cb,(;events=[cb.events[1],a.test,cb.events[3]]));parent=r).status==:dependent_revision
    @test T.materialize_revision(learned,key(0),[2,3],4;withdrawn=[a.test]).status==:withdrawn
    @test T.materialize_revision(learned,key(0),[2,2],4).status==:missing_port
    child=T.materialize_revision(learned,key(0),[2,3],4;at=50)
    @test T.term_shape(child.term)==T.term_shape(pair(pair(key(0),readport(2)),readport(3)))
    # Binding both later constraints is essential. The previously frozen
    # program has a collision, confirmed by a raw independently checked row.
    rows=[[0,8,4,1],[0,8,5,1],[0,8,4,2]]
    target=[4,5,6]
    @test T.revision_prediction(child.term,rows,target,[0,0,4,2])==6
    @test all(i->isnothing(T.revision_prediction(pair(key(0),readport(i)),rows,target,first(rows))),2:3)
    r
end

@testset "去名修订、真实来源分离、双推出、内部函子、九种纯递归执行" begin
    offline=exercise()
    N.with_backend(N.contract()) do
        native=exercise()
        @test native.definition==offline.definition
        @test !isempty(N.CHANNEL[].generalizations)
        @test N.CHANNEL[].counts[7]>0
    end
end
include("v22_repair_checks.jl")
include("v22_revision_publication.jl")
include("v22_revision_runtime.jl")
include("v22_revision_clients.jl")
include("v22_revision_counts.jl")
include("v22_revision_ancestry.jl")
include("v22_revision_gaps.jl")
include("v22_revision_screening.jl")
include("v22_revision_binding.jl")
include("v22_revision_constraints.jl")
include("v22_visible_maps.jl")
include("v22_ordered_revisions.jl")
end
