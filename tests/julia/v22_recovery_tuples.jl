module RecoveryTuples
using Test, TddESCat
const T=TddESCat

function restored(record;reuse=false)
    epoch=reuse ? T.CognitiveEpoch() : nothing
    packed=T.pack_cognition(record;epoch)
    wire=isnothing(epoch) ? packed : (;schema_version=1,epoch.types,epoch.nodes,packed.root)
    reader=T.CognitiveEpoch()
    data=T.parse_json(T.JSON.json(wire))
    decoded=T.unpack_cognition(data;epoch=reader)
    decoded,reader,epoch
end

@testset "异构记录逐字段解码，保留标签、次序、重复引用和独立可变值" begin
    left=Int32[2,4]
    right=copy(left)
    mixed=(;nothing,port=:c,level=UInt8(9),key="x",infimum=-0.0,first=left,
             nested=(true,"x",left,(:after,right)),last=right)
    values=Any[(),NamedTuple(),(left,),(;ref=left,second=right),mixed,
        (mixed,ntuple(i->i%3==0 ? left : i%3==1 ? string(i) : i,96),right,mixed)]
    for reuse in (false,true),item in values
        clone,reader,writer=restored(item;reuse)
        @test isequal(item,clone)
        @test typeof(item)===typeof(clone)
        if reuse
            @test reader.live==writer.live
            @test reader.edges==writer.edges
            @test reader.types==T.parse_json(T.JSON.json(writer.types))
        end
    end
    decoded,reader,writer=restored(last(values);reuse=true)
    @test decoded[1].first===decoded[1].nested[3]===decoded[2][3]===decoded[2][96]===decoded[4].first
    @test decoded[1].last===decoded[1].nested[4][2]===decoded[3]
    @test decoded[1].first!==decoded[1].last
    @test count(==(reader.objects[decoded[1].first]),reader.edges[reader.objects[decoded[2]]])==32
    decoded[1].first[2]=7
    @test decoded[4].first==[2,7] && decoded[1].last==[2,4] && left==right==[2,4]
    @test T.JSON.json(reader.nodes)==T.JSON.json(writer.nodes)
end

function read_rows(rows;ref=Any["ref",1])
    T.unpack_cognition(Dict("schema_version"=>1,"types"=>Any[],"nodes"=>rows,"root"=>ref))
end

@testset "拒绝畸形元组列、伪造引用与重复字段" begin
    valid=Any["tuple",Any["x"]]
    @test read_rows([valid])==("x",)
    @test read_rows([Any["named",["ref","id"],Any[1,2]]])==(;ref=1,id=2)
    for bad in (Any["ref",true],Any["ref",1.0],Any["ref",1,"extra"])
        @test_throws ErrorException read_rows([valid];ref=bad)
    end
    for row in (Any["tuple",Any[1],"extra"],Any["tuple","xy"],
                Any["named",["a"],Any["x"],"extra"],Any["named",["a","b"],Any["x"]],
                Any["named",Any[123],Any[2]],Any["named",["a","a"],Any[1,2]],
                Any["tuple",Any[Any["ref",1]]])
        @test_throws ErrorException read_rows([row])
    end
end

@testset "槽位空洞、非根环与值合并时的重新编码" begin
    ref(i)=Any["ref",i]
    as_tuple(entries...)=Any["tuple",Any[entries...]]
    wire(rows)=Dict("schema_version"=>1,"types"=>Any[],"nodes"=>rows,"root"=>ref(2))
    rows=Any[as_tuple(ref(1)),as_tuple(ref(4),ref(4)),nothing,as_tuple(2)]
    epoch=T.CognitiveEpoch()
    decoded=T.unpack_cognition(wire(rows);epoch)
    @test decoded==((2,),(2,))
    @test epoch.live==BitSet((2,4))
    @test epoch.edges[2]==[4,4]
    @test epoch.free==[1,3]
    @test epoch.nodes==Any[nothing,as_tuple(ref(4),ref(4)),nothing,as_tuple(2)]
    @test epoch.by_slot==Any[nothing,decoded,nothing,(2,)]
    @test epoch.objects[decoded]==2
    @test epoch.objects[(2,)]==4
    @test_throws ErrorException T.unpack_cognition(wire(Any[as_tuple(ref(3)),as_tuple(ref(1)),as_tuple(ref(1))]))
    fresh=T.CognitiveEpoch()
    old=Any[as_tuple(2),as_tuple(ref(1),ref(3)),as_tuple(2)]
    @test T.unpack_cognition(wire(old);epoch=fresh)==decoded
    @test isempty(fresh.objects) && isempty(fresh.live)
    packed=T.pack_cognition(decoded;epoch=fresh)
    @test length(fresh.live)==2
    recovered=(;schema_version=1,fresh.types,fresh.nodes,packed.root)
    @test T.unpack_cognition(T.parse_json(T.JSON.json(recovered)))==decoded
end
end
