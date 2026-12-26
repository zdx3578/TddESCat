module V22CheckpointEdges
using Test, TddESCat
const T=TddESCat

function compare!(epoch,owners)
    empty!(epoch.dirty)
    packed=T.pack_cognition(owners;epoch)
    state=deepcopy((epoch.nodes,epoch.edges,epoch.live,epoch.free,epoch.dirty))
    wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,packed.root)))
    restored=T.unpack_cognition(wire)
    @test isequal(restored,owners)
    reference=T.pack_cognition(owners;epoch,full_walk=true)
    @test reference.root==packed.root
    @test reference.reachable==packed.reachable==length(epoch.live)
    @test reference.incremental.changed_slots==reference.incremental.new_slots==0
    @test isequal((epoch.nodes,epoch.edges,epoch.live,epoch.free,epoch.dirty),state)
    return restored,packed
end

@testset "同一父节点的可变后代也须逐项复核" begin
    epoch=T.CognitiveEpoch()
    leaf=[1,2,3]
    labels=["north","east"]
    branch=Dict{String,Any}("leaf"=>leaf,"yes"=>true,"none"=>nothing)
    peer=deepcopy(branch)
    shared=Any[branch,labels,branch,peer]
    rows=Dict{String,Any}[Dict("nested"=>shared),branch]
    state=(;a=rows,b=leaf,c=NamedTuple[(;branch,shared)])
    owners=(;run=(;state,ticket=nothing))
    compare!(epoch,owners)
    restored,packed=compare!(epoch,owners)
    @test isempty(epoch.dirty)
    @test packed.unchanged_vectors==3
    @test packed.first_visits["b"].examined==0
    @test restored.run.state.a[1]["nested"][1]===restored.run.state.a[2]===restored.run.state.c[1].branch
    @test restored.run.state.a[2]["leaf"]===restored.run.state.b
    @test restored.run.state.a[2]!==restored.run.state.c[1].shared[4]
    # Neither equality by value nor a previous ancestor's seal can
    # suppress a later descendant edit or a change in sharing.
    push!(leaf,99)
    reverse!(labels)
    restored,packed=compare!(epoch,owners)
    @test packed.incremental.changed_slots==2
    @test restored.run.state.b[end]==99
    branch["yes"]=3
    branch["none"]="absent"
    _,packed=compare!(epoch,owners)
    @test packed.incremental.changed_slots==1
    branch["yes"]=true
    # Value-equal but distinct containers must not be conflated.
    shared[3]=deepcopy(branch)
    restored,packed=compare!(epoch,owners)
    @test packed.incremental.new_slots>0
    @test restored.run.state.c[1].shared[3]!==restored.run.state.a[2]
    shared[3]=branch
    pop!(shared)
    compare!(epoch,owners)
    push!(shared,Any[peer])
    push!(peer["leaf"],-4)
    compare!(epoch,owners)
    # Explicit stable branches and dispatch reservations are still read
    # with their existing special ownership rules.
    test=T.pack_cognition(owners;epoch,dispatch_forecasts=state.c)
    @test test.incremental.dispatch_forecasts==1
    @test test.reachable==length(epoch.live)
    stable=Base.IdSet();push!(stable,rows)
    test=T.pack_cognition(owners;epoch,stable_owners=stable)
    @test test.first_visits["a"].examined==0
    @test test.first_visits["b"].examined==1
    compare!(epoch,owners)
end

@testset "构造游标、目录、撤回集合及可变证据逐字段和全遍历对照" begin
    lang=T.output_construction_language(:count,nothing)
    f=T.typed_relation_catalog("x",lang.sig,lang.entries,T.output_atoms(:count),lang.output,NamedTuple[])
    tags=Dict("field"=>"version","fact"=>"source")
    payload=Any[true,"x"]
    push!(f.sources,(;event="one",payload,tags))
    owners=(front=f,again=f,readers=Any[f.tested,f.introduced,tags])
    epoch=T.CognitiveEpoch()
    T.pack_cognition(owners;epoch)
    function check!()
        empty!(epoch.dirty)
        x=T.pack_cognition(owners;epoch)
        saved=deepcopy((epoch.nodes,epoch.edges,epoch.live))
        y=T.pack_cognition(owners;epoch,full_walk=true)
        @test x.root==y.root && x.reachable==y.reachable
        @test y.incremental.changed_slots==y.incremental.new_slots==0
        @test saved==(epoch.nodes,epoch.edges,epoch.live)
        wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,x.root)))
        restored=T.unpack_cognition(wire)
        @test restored.front===restored.again
        @test restored.front.introduced===restored.readers[2]
        @test restored.front.tested===restored.readers[1]
        @test only(restored.front.sources).tags===restored.readers[3]
        @test only(restored.front.sources).payload==payload
        @test restored.front.arguments==f.arguments
        @test restored.front.size==f.size && restored.front.seed_next==f.seed_next
        @test restored.front.tested==f.tested && restored.front.introduced==f.introduced
        x
    end
    @test check!().incremental.changed_slots==0
    f.size+=1
    f.seed_next=!f.seed_next
    @test check!().incremental.changed_slots==1
    push!(f.introduced,"rule")
    push!(f.arguments,3)
    f.tested["candidate"]=(;status=:unknown,payload)
    tags["fact"]="update"
    check!()
    payload[1]=1
    empty!(f.introduced)
    delete!(tags,"field")
    check!()
    f.arguments=copy(f.arguments)
    @test check!().incremental.new_slots>0
end
end
