using Test
using TddESCat
include(joinpath(@__DIR__,"../../julia/TddESCat/src/FibreInvention.jl"))
include(joinpath(@__DIR__,"../../julia/TddESCat/src/FibreAuthority.jl"))
const T=TddESCat
const N=T.NativeActionCategory
const F=FibreInvention
const A=FibreAuthority
function example(v,a,b)
    frames=ntuple(i->UInt8[parse(UInt8,string(word[i])) for word in v],4)
    F.target([[8,4],[8,2],[8,4]],[a,b,b],[1],["before-1","before-2","before-3"],frames[1:3],frames[4])
end

N.with_backend(N.contract()) do
    @testset "generated typed reader, structural correction and propagation" begin
        N.begin_dispatch!()
        teacher=example(("0110","1001"),8,2)
        cold=example(("0110","2332"),80,60)
        teachers=[(;role="first",roots=["a","b"],probe=teacher,actual=8),
                  (;role="other",roots=["c","d"],probe=teacher,actual=8)]
        book=A.Bank(teachers,11)
        events=["before-1","before-2","before-3"]
        history=map(t->F.scope(t[1]),cold)
        trial=A.compile!(book,history,events,"use",12)
        @test trial.status===:read
        @test A.authorized(book,trial)
        invoked=A.read!(book,trial,cold,"first",12,"e")
        @test invoked.answer==80
        @test_throws ArgumentError A.read!(book,trial,cold,"first",12,"e")
        other=example(("0011","0121"),8,9)
        alt_history=map(t->F.scope(t[1]),other)
        alternate=A.compile!(book,alt_history,events,"aside",12)
        @test alternate.scope!=trial.scope
        @test_throws ArgumentError A.read!(book,alternate,cold,"first",12,"different")
        @test A.compile!(book,history,events,"late",10).status!==:read
        @test A.compile!(book,history,["a","x","y"],"overlap",12).status!==:read
        @test_throws ArgumentError A.revise!(book,history,[(;expect=80,actual=60,event="bad",
            call=invoked.call,problem=cold,group="other")],13)
        issued=(;expect=80,actual=60,event="paid",group="paid",call=invoked.call,problem=cold)
        @test_throws ArgumentError A.revise!(book,history,[issued],12)
        @test_throws ArgumentError A.revise!(book,history,[issued,issued],13)
        for bad in ((;expect=60),(;actual=9),(;event="a",group="a"),(;problem=teacher))
            @test_throws ArgumentError A.revise!(book,history,[merge(issued,bad)],13)
        end
        @test A.authorized(book,trial)
        child=A.revise!(book,history,[issued],13)
        @test !A.authorized(book,trial)
        @test A.authorized(book,alternate)
        @test_throws ArgumentError A.revise!(book,history,[issued],13)
        @test trial.receipt.id in book.book.index.invalid
        @test invoked.call in book.book.index.invalid
        @test_throws ArgumentError A.read!(book,trial,cold,"first",14,"e")
        @test child.body.generation==2
        @test any(a->a.arity==2,child.body.changes.added)
        # A preview must carry the genuine source edges but may not publish
        # a grant into the issuing index before a command is paid.
        issued=book.book.index
        preview=T.DependencyIndex()
        union!(preview.invalid,issued.invalid)
        empty_bank=A.Bank(T.KnowledgeAdmissions(preview),book.base,book.current)
        @test A.compile!(empty_bank,history,events,"new",14).status===:withdrawn
        n=length(issued.owners)
        T.copy_fibre_proof!(preview,issued,child.article.id,14)
        @test Set(keys(preview.owners))==Set([child.article.id,book.base.article.id])
        signed=A.compile!(empty_bank,history,events,"new",14)
        @test signed.status===:read && !haskey(issued.owners,signed.receipt.id) && length(issued.owners)==n
        @test_throws ErrorException T.copy_fibre_proof!(T.DependencyIndex(),issued,child.article.id,12)
        @test_throws ArgumentError T.copy_fibre_proof!(issued,issued,child.article.id,14)
        stale=deepcopy(issued)
        delete!(stale.readers["a"],book.base.article.id)
        @test_throws ErrorException T.copy_fibre_proof!(T.DependencyIndex(),stale,child.article.id,14)
        stale=deepcopy(issued)
        T.invalidate_dependents!(stale,["paid"])
        @test_throws ErrorException T.copy_fibre_proof!(T.DependencyIndex(),stale,child.article.id,14)
        next=A.compile!(book,history,events,"new",14)
        @test next.receipt==signed.receipt && next.value==signed.value
        @test next.status===:read
        result=A.read!(book,next,cold,"later",14,"other_event")
        @test result.answer==60
        @test A.confirmed(book,child)
        alt=deepcopy(book)
        inherited=alt.grants[next.receipt.id]
        @test A.authorized(alt,inherited)
        T.invalidate_dependents!(alt.book.index,["paid"])
        @test !A.authorized(alt,inherited)
        @test A.authorized(alt,alt.grants[alternate.receipt.id])
        @test A.confirmed(alt,alt.base)
        @test result.call in alt.book.index.invalid
        T.invalidate_dependents!(book.book.index,["a"])
        @test !A.authorized(book,next)
        @test !A.authorized(book,alternate)
        @test result.call in book.book.index.invalid
        @test !A.confirmed(book,book.base)
        @test A.compile!(book,history,events,"after",16).status===:withdrawn
        @test_throws ArgumentError A.Bank([teachers[1],teachers[1]],11)
    end
end

@testset "验证完整的来源并集和每一条反向登记" begin
    # Include overlapping supports, repeated and reordered postings,
    # missing parents and alternative proofs.
    lists=[String[],["a"],["b"],["c"],["b","a"],["b","c"],["a","a"],["a","b","c"]]
    for posted in lists, p in lists, paths in ([p],[p,["a"]]), reads in lists
        expected=issetequal(union(posted,Iterators.flatten(paths)),reads)
        @test T.proof_postings_match(posted,paths,reads)==expected
    end
    path=["e"*lpad(i,5,'0') for i in 1:4096]
    source="knowledge-source/issuer"
    idx=T.DependencyIndex()
    T.post_reads!(idx,source,path)
    @test T.knowledge_postings(idx,source,path)
    for j in (1,2048,4096)
        ref=path[j]
        copyreads=copy(path)
        insert!(copyreads,j,"parent")
        @test T.proof_postings_match(["parent"],[path],copyreads)
        copyreads[j+1]="wrong"
        @test !T.proof_postings_match(["parent"],[path],copyreads)
        delete!(idx.readers[ref],source)
        @test !T.knowledge_postings(idx,source,path)
        delete!(idx.readers,ref)
        @test !T.knowledge_postings(idx,source,path)
        T.post_reads!(idx,source,[ref])
        @test T.knowledge_postings(idx,source,path)
    end
end
