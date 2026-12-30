module OrderedWorkEdges
using Test,TddESCat
const T=TddESCat

function check!(epoch,x)
    empty!(epoch.dirty)
    result=T.pack_cognition(x;epoch)
    data=T.JSON.json((;schema_version=1,epoch.nodes,epoch.types,result.root))
    restored=T.unpack_cognition(T.parse_json(data))
    @test restored==x
    old=deepcopy((epoch.edges,epoch.live,epoch.free,epoch.dirty))
    other=T.pack_cognition(x;epoch,full_walk=true)
    @test other.incremental.changed_slots==other.incremental.new_slots==0
    @test old==(epoch.edges,epoch.live,epoch.free,epoch.dirty)
    @test data==T.JSON.json((;schema_version=1,epoch.nodes,epoch.types,other.root))
    result
end

@testset "数值工作队列按原槽位和行序校验，保留重边及更换过的程序" begin
    a=T.ScalarProgram(big(2)^72+1,("x",))
    b=T.ScalarProgram(2)
    atoms=[(),(("x",1),),(("x",3),("y",4))]
    work=Tuple[(iseven(i) ? a : b,atoms[mod1(i,3)]) for i in 1:72]
    epoch=T.CognitiveEpoch()
    raw=(;work,other=Any[work])
    check!(epoch,raw)
    slot=epoch.objects[work]
    node=epoch.nodes[slot]
    edges=epoch.edges[slot]
    same(x=work,prior=node,links=edges)=T.same_wire_container(x,prior,links,epoch.by_slot)
    @test node[1]=="scalar_work" && length(edges)==2length(work)
    @test same()
    @test same(copy(work))
    @test !same(reverse(work))
    @test !same(work[1:end-1])
    @test !same(work,node,edges[1:end-1])
    changed=copy(edges)
    changed[end]=changed[1]
    @test !same(work,node,changed)
    wrong=deepcopy(node)
    wrong[2][end]=reverse(wrong[2][end])
    @test !same(work,wrong)
    bogus=deepcopy(node)
    bogus[2][1]=(T.ScalarWireRef(0),bogus[2][1][2])
    @test !same(work,bogus)
    vacant=copy(epoch.by_slot)
    vacant[edges[1]]=nothing
    missing=copy(work)
    for i in eachindex(missing)
        edges[2i-1]==edges[1] && (missing[i]=(nothing,missing[i][2]))
    end
    @test !T.same_wire_container(missing,node,edges,vacant)
    # Equal program values may refer to distinct big integer owners.
    last_pair=last(work)
    work[end]=(deepcopy(a),last_pair[2])
    @test work[end]==last_pair && work[end]!==last_pair
    @test !same()
    @test check!(epoch,raw).incremental.changed_slots>0
    work[2],work[3]=work[3],work[2]
    @test check!(epoch,raw).incremental.changed_slots>0
    push!(work,first(work))
    check!(epoch,raw)
    @test check!(epoch,raw).incremental.changed_slots==0
    # The program can remain identical while the referenced code changes.
    Base.GMP.MPZ.set!(a.code,big(2)^74+3)
    @test same(work,epoch.nodes[slot],epoch.edges[slot])
    @test check!(epoch,raw).incremental.changed_slots>0
    first_wire=T.pack_cognition(raw;epoch)
    opened=T.CognitiveEpoch()
    replay=T.unpack_cognition(T.parse_json(T.JSON.json((;schema_version=1,epoch.nodes,epoch.types,
        first_wire.root)));epoch=opened)
    @test replay.work===only(replay.other)
    check!(opened,replay)
    resize!(work,31)
    check!(epoch,raw)
    @test epoch.nodes[slot][1]=="array"
    push!(work,("foreign",))
    check!(epoch,raw)
    @test epoch.nodes[slot][1]=="array"
end
end
