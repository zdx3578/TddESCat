module KnowledgeImpactTests
using TddESCat, Test
const T=TddESCat
function question(book,source;reader="asked",at=4,refs=String[],on_verify=identity,on_apply=identity)
    T.read_knowledge!(book,source,(:copy,),[17];purpose=:computation,reader,at,
        inputs=(:cells,),output=:answer,reads=refs,
        verify=q->(on_verify(q);(;checked=true))) do q
        on_apply(q)
        first(q)
    end
end
function program(book,name="source";parents=(),at=2)
    a=T.knowledge_source(:program,name,1,at,(:copy,);premises=(:checked,),
        inputs=(:cells,),output=:answer,parents)
    T.install_knowledge!(book,a)
    a
end

@testset "声明完整也必须能回到有效原件与每条反向登记" begin
    book=T.KnowledgeAdmissions()
    a=program(book)
    index=book.index
    @test question(book,a).status==:read
    owner=pop!(index.owners,a.id)
    @test question(book,a).status==:withdrawn
    index.owners[a.id]=owner
    use=question(book,a;refs=["row"]).receipt
    delete!(index.readers["row"],use.id)
    @test question(book,a;refs=["row"]).status==:withdrawn
    push!(index.readers["row"],use.id)
    b=program(book,"consumer";parents=[use.id],at=5)
    @test question(book,b;at=6).status==:read
    delete!(index.readers["row"],use.id)
    @test question(book,b;at=6).status==:withdrawn
    push!(index.readers["row"],use.id)
    delete!(index.readers[use.id],b.id)
    @test question(book,b;at=6).status==:withdrawn
    push!(index.readers[use.id],b.id)
    @test question(book,b;at=6,on_verify=_->pop!(index.owners,b.id)).status==:withdrawn
end

@testset "仅被读取、局部替代与真实必要有不同的删除见证" begin
    idx=T.DependencyIndex()
    T.register_consumer!(idx,"source",(;kind=:derivation,proof_paths=[["a","b"],["a","c"],["outside"]]);
                         reads=["contract"])
    T.register_consumer!(idx,"use",(;kind=:caller);reads=["source"])
    T.register_consumer!(idx,"other",(;kind=:caller);reads=["other-root"])
    before=deepcopy(idx)
    receipt(cut)=T.dependency_impact(idx,["source","use","other","use","absent"],cut)
    a=receipt(["a","a"])
    @test a.cut==a.live==["a"] && length(a.receipts)==4
    @test [r.status for r in a.receipts]==[:unavailable,:unchanged,:preserved,:unchanged]
    @test a.receipts[3].survives==[3]
    @test a.receipts[3].reads==["a"]
    @test receipt(["outside"]).receipts[3].survives==[1,2]
    @test receipt(["a","outside"]).receipts[4].status==:withdrawn
    @test receipt(["contract"]).receipts[4].status==:withdrawn
    @test all(name->getproperty(idx,name)==getproperty(before,name),fieldnames(T.DependencyIndex))
    for cut in (["use"],String[],[""])
        @test_throws ArgumentError receipt(cut)
    end
    @test T.invalidate_dependents!(idx,["outside"])==["outside"]
    @test isempty(receipt(["outside"]).live)
    @test receipt(["a"]).receipts[4].status==:withdrawn
    @test T.invalidate_dependents!(idx,["a"])==["a","source","use"]
    @test receipt(["a"]).receipts[4].status==:unavailable
end

@testset "合法替代可继续，唯一完整路径丢失后隔离" begin
    b=T.KnowledgeAdmissions()
    a=program(b)
    index=b.index
    T.register_consumer!(index,a.id,(;kind=:knowledge_source,article=a,
        proof_paths=[["raw1","raw2"],["raw3"]]))
    @test question(b,a).status==:read
    @test T.invalidate_dependents!(index,["raw2"])==["raw2"]
    @test question(b,a).status==:read
    f=question(b,a;reader="new")
    @test f.status==:read
    @test only(T.dependency_impact(index,[f.receipt.id],["raw3"]).receipts).status==:withdrawn
    # Simulate a damaged checkpoint that removed the last live root
    # without invalidating its owner.
    push!(index.invalid,"raw3")
    @test question(b,a;reader="future").status==:withdrawn
end

@testset "签发者读取图独立于调用者的凭据副本" begin
    book=T.KnowledgeAdmissions()
    a=program(book)
    input=question(book,a;refs=["first"])
    empty!(input.receipt.reads)
    again=question(book,a;refs=["first"])
    @test again.status==:read
    @test "first" in again.receipt.reads
    @test again.receipt.id==input.receipt.id
    @test again.receipt.reads!==book.index.owners[input.receipt.id].origin.body.reads
    # Both prior reads and source versions have an independent time bound.
    future=question(book,a;at=9)
    @test question(book,a;refs=[future.receipt.id]).status==:withdrawn
    @test question(book,a;refs=[future.receipt.id],at=10).status==:read
    @test question(book,a;refs=["knowledge-use/unknown"]).status==:withdrawn
    @test question(book,a;on_apply=_->pop!(book.index.owners,a.id)).status==:withdrawn
end

function interventions()
    graph=T.DependencyIndex()
    T.register_consumer!(graph,"left",(;kind=:rule,proof_paths=[["removed"],["right"]]))
    T.register_consumer!(graph,"right",(;kind=:rule,proof_paths=[["left"],["alternative"]]))
    T.track_reads!(graph,"anonymous",["left"])
    T.register_consumer!(graph,"client",(;kind=:use);reads=["anonymous"])
    T.register_consumer!(graph,"late",(;kind=:rule,proof_paths=[["old","other"],["new"]]))
    T.invalidate_dependents!(graph,["old"])
    # The disallowed path contributed no proof to the current result.
    @test only(T.dependency_impact(graph,["late"],["other"]).receipts).status==:unchanged
    for cut in (["removed"],["alternative"],["removed","alternative"],["anonymous"],["left"])
        preview=only(T.dependency_impact(graph,["client"],cut).receipts)
        experiment=deepcopy(graph)
        T.revalidate_consumers!(experiment;withdrawn=cut)
        @test (preview.status==:withdrawn)==("client" in experiment.invalid)
        @test (preview.status==:withdrawn)==(length(cut)>1 || first(cut) in ("left","anonymous"))
        @test "client" ∉ graph.invalid
    end
end

@testset "有根替代、匿名计划和无根环的只读删除对照" begin
    interventions()
    native=T.NativeActionCategory
    native.with_backend(native.contract()) do
        interventions()
    end
end
end
