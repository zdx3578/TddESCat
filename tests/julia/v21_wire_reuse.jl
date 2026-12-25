module CheckedContainers
using Test,TddESCat
const T=TddESCat
@testset "快照逐边验证及可变后代" begin
    fast=T.CognitiveEpoch()
    full=T.CognitiveEpoch()
    leaf=Dict{String,Any}("a"=>false,"b"=>"v","list"=>Any[1,2,nothing])
    nested=Dict{String,Any}("read"=>leaf,"ports"=>Any[leaf,"r",leaf])
    rows=NamedTuple[(;a=leaf,b="p",c=77,d=(leaf,1))]
    group=[nested,leaf,leaf]
    root=(;owner=nested,group,rows,other=(leaf,rows))
    function compare()
        a=T.pack_cognition(root;epoch=fast)
        b=T.pack_cognition(root;epoch=full,full_walk=true)
        @test a.root==b.root
        @test fast.types==full.types
        @test fast.edges==full.edges
        @test fast.nodes==full.nodes
        @test fast.dirty==full.dirty
        @test fast.live==full.live
        @test fast.free==full.free
        @test a.incremental.new_slots==b.incremental.new_slots
        @test a.incremental.changed_slots==b.incremental.changed_slots
        a
    end
    compare()
    @test compare().incremental.changed_slots==0
    leaf["list"][2]=7
    @test compare().incremental.changed_slots==1
    push!(leaf["list"],nothing)
    compare()
    delete!(leaf,"a")
    compare()
    leaf["c"]=true
    compare()
    nested["ports"][3]=deepcopy(leaf)
    @test compare().incremental.new_slots>=2
    nested["ports"][1]=nested["ports"][3]
    compare()
    reverse!(group)
    compare()
    deleteat!(group,2)
    compare()
    push!(rows,(;g=nested,z=nothing))
    compare()
    rows[1]=(;a=nested,b="p",c=77,d=(leaf,1))
    compare()
    empty!(nested["ports"])
    compare()
    leaf["c"]=4
    compare()
    pop!(rows)
    after=compare()
    wire=Dict("schema_version"=>1,"types"=>fast.types,"nodes"=>fast.nodes,"root"=>after.root)
    restarted=T.CognitiveEpoch()
    value=T.unpack_cognition(wire;epoch=restarted)
    @test value==root
    @test value.group[1]===value.rows[1].d[1]
    @test value.other[1]===value.owner["read"]
    T.pack_cognition(value;epoch=restarted)
    value.other[1]["list"][1]=24
    saved=T.pack_cognition(value;epoch=restarted)
    @test saved.incremental.changed_slots==1
    @test T.pack_cognition(value;epoch=restarted,full_walk=true).incremental.changed_slots==0
end
end
