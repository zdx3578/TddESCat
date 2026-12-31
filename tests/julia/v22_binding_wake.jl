module BindingWake
using Test,TddESCat
const T=TddESCat
const F=T.FactorUses
const N=T.NativeActionCategory
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

function teacher(name,stamp,role,visible)
    raw=[[1,1],[2,2],[1,3],[3,1],[7,7],visible ? (role==2 ? [7,8] : [8,7]) : [8,8]]
    view=F.mask_view((;images=raw),2)
    old=F.initial_mask(view)
    replacement=NamedTuple[merge(only(old),(;port=role))]
    sample=T.relation_example(view,1,view.inputs[role])
    row(t)=(;at=t,roots=["e$((t+1)÷2)","g$((t+1)÷2)"],sample,raw)
    (;parent=name,sites=[1,2],old,replacement,training=[row(stamp)],issued=stamp+1,
        settled=stamp+2,holdout=row(stamp+2),predecessor=old)
end

function before(n)
    (;phase=:before,menu=(),build="test",catalog="v",anchor="e1",protection=(),
      generation=1,prefix="e$n",permissions=["e$i" for i in 1:n])
end
after(n)=merge(before(n),(;phase=:after,at=2n-1,
    permissions=[["e$i" for i in 1:n];["g$i" for i in 2:n]]))

function run(visible)
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    witnesses=[teacher("a",5,2,visible),teacher("b",9,4,visible)]
    teach(w)=F.evolve!(k,book,w,(;id=w.parent,schema="S",extension=nothing,index=2),nothing,String[])
    @test teach(first(witnesses)).reason=="source"
    @test teach(last(witnesses)).state=="binding"
    paid=F.binding_step!(k,book,after(6))
    @test paid.state=="reading" && isnothing(paid.proof.role)
    @test length(F.waiting_reads(book))==1 && isempty(F.binding_jobs(book))
    book=restore(book)
    work=T.joint_workspace(k)
    samples=[(;event="e$i",frame=i<4 ? UInt8[1 9] : UInt8[9 1]) for i in 2:7]
    d=(;samples,before="e7",anchor="e1")
    old=F.open_read(work,book,before(6),nothing)
    @test old==F.open_read(work,restore(book),before(6),nothing)
    if visible
        n=6
        issue=old
        @test issue.port==(5,6) && isempty(issue.sources)
    else
        n=7
        @test old.state=="unresolved"
        @test F.settle_read!(k,book,after(7),old).state=="unresolved"
        @test isnothing(F.open_read(work,book,before(n),nothing))
        @test !isnothing(F.open_read(work,book,merge(before(n),(;build="other")),nothing))
        @test_throws ErrorException F.open_read(work,book,before(n),merge(d,(;anchor="other")))
        issue=F.open_read(work,book,before(n),d)
        @test issue.port==(1,-1) && issetequal(issue.sources,["e$i" for i in 1:5])
    end
    @test issue.state=="expanded" && isempty(issue.after.conflicts) && issue.before.checked==2
    @test all(x->x==[true,false] || x==[false,true],issue.columns)
    changed=deepcopy(issue)
    changed.columns[1][1] ⊻= true
    @test_throws ErrorException F.settle_read!(k,restore(book),after(n+1),changed)
    @test_throws ErrorException F.settle_read!(k,restore(book),after(n+2),issue)
    revoked=deepcopy(k)
    push!(revoked.dependencies.invalid,"g3")
    @test F.settle_read!(revoked,restore(book),after(n+1),issue).state=="withdrawn"
    settled=F.settle_read!(k,book,after(n+1),issue)
    @test settled.state=="expanded" && settled.schema!="S"
    @test isempty(F.waiting_reads(book)) && only(F.binding_jobs(book)).ports==[10]
    @test_throws ErrorException F.settle_read!(k,book,after(n+1),issue)
    emitted=F.binding_step!(k,book,after(n+1))
    @test emitted.state=="generated" && emitted.link.proof.portable.ports==[issue.port]
    @test isnothing(emitted.proof.certificate.language)
    @test emitted.link.through==2n+1 && !haskey(book.stats,F.EDITS*"S")
    active=F.cleared(restore(book),F.EDITS*settled.schema,k.dependencies.invalid)
    @test last(active.chain).id==emitted.link.id
    T.invalidate_dependents!(k.dependencies,[issue.binding])
    @test isnothing(F.cleared(book,F.EDITS*settled.schema,k.dependencies.invalid))
    (;visible,paid,old,issue,settled,emitted)
end

# A difference on an otherwise non-conflicting member can split the
# entire support. A newly published projection, independent of both
# teachers, is then sufficient even when neither local conflict split.
function new_port()
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    function revised(name,stamp,role)
        w=teacher(name,stamp,role,false)
        raw=[[1,1,1],[2,2,2],[1,3,3],[3,1,3],[7,7,7],[8,8,role==2 ? 7 : 8]]
        v=F.mask_view((;images=raw),2)
        sample=T.relation_example(v,1,v.inputs[role])
        row(t)=merge(t,(;sample,raw,sites=[1,2,3]))
        merge(w,(;sites=[1,2,3],training=[row(only(w.training))],holdout=row(w.holdout)))
    end
    teach(w)=F.evolve!(k,book,w,(;id=w.parent,schema="S",extension=nothing,index=2),nothing,String[])
    teach(revised("a",5,2))
    teach(revised("b",9,4))
    @test F.binding_step!(k,book,after(6)).state=="reading"
    work=T.joint_workspace(k)
    old=F.open_read(work,book,before(6),nothing)
    @test old.state=="unresolved"
    F.settle_read!(k,book,after(7),old)
    @test isnothing(F.open_read(work,book,before(12),nothing))
    function another(name,stamp)
        w=teacher(name,stamp,2,true)
        function with_column(t)
            v=F.refine_view(t.sample.view,[t.sample.truth])
            merge(t,(;sample=T.relation_example(v,1,t.sample.truth)))
        end
        replacement=NamedTuple[merge(only(w.old),(;port=10))]
        updated=merge(w,(;training=[with_column(only(w.training))],
            holdout=with_column(w.holdout),replacement))
        step=(;id=name,schema="fresh",index=2,extension=(;ports=[(5,6)]))
        F.evolve!(k,book,updated,step,nothing,String[])
    end
    another("r",15)
    source=another("s",19)
    @test source.state=="generated" && source.through<24
    new=F.open_read(work,restore(book),before(12),nothing)
    @test new.state=="expanded" && new.port==(5,6) && new.origin==source.id
    @test new.scanned==1 && isempty(new.after.conflicts) && new.after.checked==6
    @test F.settle_read!(k,book,after(13),new).state=="expanded"
    @test source.id in only(F.binding_jobs(book)).support
    T.invalidate_dependents!(k.dependencies,["g8"])
    @test F.binding_step!(k,book,after(14)).state=="withdrawn"
end

@testset "缺读数后用事前历史或新比较唤醒原双父，保留所有保留行与撤证" begin
    N.with_backend(N.contract()) do
        new_port()
        rows=run.((true,false))
        if !isempty(ARGS)
            open(only(ARGS),"w") do stream
                for r in rows
                    println(stream,T.JSON.json(r))
                end
            end
        end
    end
end
end
