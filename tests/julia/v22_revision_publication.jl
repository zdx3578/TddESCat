# Included from v22_generated_methods.jl so the archive and native tests use
# the same cases with different evidence and purpose identities.
function publication(recover)
    k=recover ? T.OnlineKnowledge() :
        (;dependencies=T.DependencyIndex(),constructions=(;method_tasks=Dict{String,NamedTuple}(),))
    a,b=episode("a",1),episode("b",10;op=1)
    c,d=episode("c",20),episode("d",30;op=1)
    no=T.publish_revision!(k,a,merge(b,(;dependencies=[a.test])))
    @test no.status==:overlap
    @test isempty(k.constructions.method_tasks)
    first=T.publish_revision!(k,a,b)
    @test first.status==:published
    id=first.id
    @test T.publish_revision!(k,b,a).status==:duplicate
    @test T.publish_revision!(k,c,d).status==:reproved
    @test length(k.dependencies.owners[id].origin.proof_paths)==2
    function emit(kn,i=50;reads=["call-"*string(i)])
        T.use_revision!(kn,id,key(0),[3],4,"judge",i,reads)
    end
    @test emit(k,2).status==:chronology
    @test emit(k;reads=[a.test,d.test]).status==:overlap
    @test emit(k;reads=String[]).status==:missing_source
    @test T.use_revision!(k,id,key(0),[2],4,"judge",51,["q"];effect=:dispatch).status==:unsafe
    call=emit(k)
    @test call.status==:generated && call.receipt.source==id
    @test call.receipt.purpose==:computation && call.receipt.reader=="judge"
    @test emit(k).receipt==call.receipt
    @test T.verify_revision_tasks(k)
    if recover
        k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        @test T.verify_revision_tasks(k)
        @test emit(k).receipt==call.receipt
        changed=deepcopy(k)
        push!(changed.constructions.method_tasks[id].proofs[1].a.rows[1],7)
        @test_throws ErrorException T.verify_revision_tasks(changed)
    end
    T.invalidate_dependents!(k.dependencies,[a.test])
    @test id ∉ k.dependencies.invalid && call.receipt.id ∉ k.dependencies.invalid
    @test emit(k,54).status==:generated
    T.invalidate_dependents!(k.dependencies,[c.test])
    @test id in k.dependencies.invalid && call.receipt.id in k.dependencies.invalid
    @test emit(k,55).status==:withdrawn
    @test T.publish_revision!(k,c,d).status==:withdrawn
    reborn=T.publish_revision!(k,episode("e",60),episode("f",70;op=1))
    @test reborn.status==:published && reborn.id!=id && reborn.definition==first.definition
    @test emit(k,100).status==:withdrawn
    @test T.use_revision!(k,reborn.id,key(0),[3],4,"judge",100,["later"]).status==:generated
    @test T.verify_revision_tasks(k)
end

@testset "多证明、撤回、重新构造和只读授权" begin
    publication(true)
    N.with_backend(N.contract()) do
        publication(false)
    end
end
