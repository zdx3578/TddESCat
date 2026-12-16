using Test
using TddESCat
const TC = TddESCat

@testset "Cognitive checkpoint restores derived dependency watches" begin
    index = TC.DependencyIndex()
    space = ("relation","original-input")
    watch(pattern;kind=:range) = (;kind,space,pattern)
    bound = watch(("point",7))
    register!(id,watches;reads=(),proofs=()) =
        TC.register_consumer!(index,id,(;kind=:fixture);reads,watches,proofs)
    register!("bound",(bound,);reads=("receipt",),proofs=("live-proof",))
    register!("shared",(bound,);proofs=("refuted-proof",))
    register!("later-column",(watch((nothing,8)),))
    register!("wildcard",(watch((nothing,nothing)),))
    register!("empty",(watch(()),))
    register!("interest",(watch(("point",7);kind=:interest),))
    feedback_watch = TC.effect_dependency_watch("rule","qualified")
    register!("effect",(feedback_watch,))
    TC.track_reads!(index,"plan-reader",["bound"])
    TC.track_reads!(index,"pending-action",["plan-reader"])
    TC.invalidate_dependents!(index,["external-withdrawal"])

    as_wire(value) = TC.parse_json(TC.JSON.json(value))
    node(wire,ref) = wire["nodes"][ref[2]]
    packed_epoch(epoch,packed) = as_wire((;schema_version=1,epoch.types,epoch.nodes,packed.root))
    hits(idx,values;kind=:range) = TC.affected_by(idx;updates=((;kind,space,values),),
        proof_live=ref->ref=="live-proof")
    ids(results) = getproperty.(results,:id)
    root = (;index,shared_index=index,readers=index.readers,invalid=index.invalid,owners=index.owners)
    epoch = TC.CognitiveEpoch()
    wire = packed_epoch(epoch,TC.pack_cognition(root;epoch))
    dependency = node(wire,first(node(wire,wire["root"])[3]))
    @test dependency[1]=="dependency_index" && length(dependency)==5
    @test !haskey(epoch.objects,index.watches)
    @test all(!haskey(epoch.objects,posting) for posting in values(index.watches))

    resumed = TC.CognitiveEpoch()
    restored = TC.unpack_cognition(wire;epoch=resumed)
    rebuilt = restored.index
    @test rebuilt === restored.shared_index
    @test rebuilt.readers === restored.readers
    @test rebuilt.invalid === restored.invalid
    @test rebuilt.owners === restored.owners
    @test rebuilt.generation == index.generation
    @test rebuilt.invalid == Set(["external-withdrawal"])
    @test rebuilt.watches == index.watches
    @test rebuilt.readers == index.readers
    @test hits(rebuilt,("point",7)) == hits(index,("point",7))
    @test ids(hits(rebuilt,("point",8))) == ["later-column","wildcard"]
    @test ids(hits(rebuilt,())) == ["empty"]
    @test ids(hits(rebuilt,nothing)) == ["bound","empty","later-column","shared","wildcard"]
    @test ids(hits(rebuilt,("point",7);kind=:interest)) == ["interest"]
    @test getproperty.(hits(rebuilt,("point",7)),:status) == [:preserved,:withdrawn,:recheck]

    updates = Set{Pair{Tuple{String,String},Tuple{String}}}()
    TC.effect_feedback_changed!(updates,rebuilt,("rule","qualified"),
        (status=:supported,event="old"),(status=:refuted,event="new"))
    @test updates == Set([feedback_watch.space=>("qualified",)])
    @test TC.invalidate_dependents!(rebuilt,["receipt"]) == ["bound","pending-action","plan-reader","receipt"]

    TC.forget_consumer!(rebuilt,"bound")
    @test rebuilt.readers["bound"] == Set(["plan-reader"])
    @test rebuilt.generation == index.generation+1
    @test ids(hits(rebuilt,("point",7))) == ["shared","wildcard"]
    after = TC.unpack_cognition(packed_epoch(resumed,TC.pack_cognition(restored;epoch=resumed))).index
    @test after.readers == rebuilt.readers && after.invalid == rebuilt.invalid
    @test after.watches == rebuilt.watches && after.generation == rebuilt.generation

    # Recreate the former generic struct nodes with the original field order.
    legacy = as_wire(TC.pack_cognition((;index,postings=index.watches)))
    index_ref,postings_ref = node(legacy,legacy["root"])[3]
    _,readers_ref,invalid_ref,owners_ref,generation = node(legacy,index_ref)
    push!(legacy["types"],TC.state_type(TC.DependencyIndex))
    type_id = length(legacy["types"])
    legacy["nodes"][index_ref[2]] = ["struct",type_id,[readers_ref,invalid_ref,owners_ref,postings_ref,generation]]
    old = TC.unpack_cognition(legacy)
    @test old.index.watches === old.postings
    @test old.index.watches == index.watches && old.index.generation == index.generation
    @test hits(old.index,("point",7)) == hits(index,("point",7))

    legacy["nodes"][index_ref[2]] = ["struct",type_id,[readers_ref,invalid_ref]]
    earlier = TC.unpack_cognition(legacy).index
    @test isempty(earlier.owners) && isempty(earlier.watches) && earlier.generation == 0
    @test earlier.readers == index.readers && earlier.invalid == index.invalid
end

@testset "不同完整证明可替代，缺证与共同依赖撤销分别处理" begin
    index=TC.DependencyIndex()
    paths=[["left","shared"],["right","shared"]]
    TC.register_consumer!(index,"reader",(;kind=:test,proof_paths=paths);reads=["direct"])
    TC.track_reads!(index,"downstream",["reader"])
    @test_throws ArgumentError TC.register_consumer!(index,"empty",(;kind=:test,proof_paths=[String[]]))
    state(idx,live)=only(TC.affected_by(idx;changed=["left"],proof_live=live)).status
    @test state(index,r->r!="left")==:preserved
    @test state(index,r->r=="right" ? nothing : r!="left")==:recheck
    @test state(index,r->r!="direct")==:withdrawn
    @test state(index,r->r!="shared")==:withdrawn
    @test TC.invalidate_dependents!(index,["left"])==["left"]
    restored=TC.unpack_cognition(TC.parse_json(TC.JSON.json(TC.pack_cognition(index))))
    @test state(restored,r->true)==:preserved
    @test state(restored,r->r!="right")==:withdrawn
    @test TC.invalidate_dependents!(restored,["right"])==["downstream","reader","right"]
    @test TC.invalidate_dependents!(index,["direct"])==["direct","downstream","reader"]
end
