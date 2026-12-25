module ReadExpressionTest
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const P=A.ReadPort
const datum=A.ReadDatum
const compose=A.compose_read!
const read=A.evaluate_read

function instances()
    frame=UInt8[0 7 0;6 2 5]
    Dict(:truth=>true,:number=>2,:count=>2,:phase=>1,:duration=>2,:age=>2,:site=>(1,0),
         :offset=>(1,0),:colour=>7,:image=>frame,:sites=>Set([(0,0)]),
         :links=>Set([((0,0),(1,0)),((1,0),(2,0))]),:command=>(6,1,0),:action=>6,
         :numbers=>[1,3,7],:labels=>[6,7,6,7])
end

@testset "目录中每个操作都能构造、取值并验型" begin
    data=instances()
    @test Set(keys(data))==Set(keys(A.ReadTypes))
    for (name,t) in A.ReadCatalog
        ports=[P(Symbol(:arg,k),sort) for (k,sort) in pairs(t.inputs)]
        g=A.ReadGraph(ports...)
        id=compose(g,name,eachindex(ports)...)
        bindings=Dict(p.name=>datum(data[p.kind],:before,"fixture") for p in ports)
        z=read(g,id,bindings)
        @test z.known && A.read_value_ok(t.result,z.value)
        @test z.kind==t.result && z.reads==["fixture"]
    end
end

@testset "拒绝无单位的替换、未来和失效来源" begin
    g=A.ReadGraph(P(:pixel,:colour),P(:from,:site),P(:to,:site),P(:input,:image),
                  P(:outcome,:colour,:after),P(:take,:truth),P(:zero,:number))
    @test_throws ArgumentError compose(g,:plus,1,1)
    @test_throws ArgumentError compose(g,:translate,2,3)
    @test_throws ArgumentError compose(g,:offset,2,8)
    delta=compose(g,:offset,3,2)
    target=compose(g,:translate,2,delta)
    where=compose(g,:at,4,target)
    first=compose(g,:select_colour,6,where,5)
    values=Dict(:input=>datum(instances()[:image],:before,"screen"),
                :from=>datum((0,0),:before,"source"),:to=>datum((1,0),:before,"click"),
                :outcome=>datum(2,:after,"receipt"),:take=>datum(true,:before,"condition"))
    @test read(g,first,values).value==7
    @test "receipt" ∉ read(g,first,values).reads
    @test read(g,first,values).steps==8
    @test_throws ArgumentError read(g,5,values)
    @test read(g,5,values;purpose=:verify).value==2
    @test !read(g,1,values).known
    values[:to]=datum((3,0),:before,"click")
    @test !read(g,where,values).known
    values[:to]=datum((0,0),:after,"future")
    @test_throws ArgumentError read(g,where,values)
    values[:zero]=datum(0,:before,"operand")
    @test !read(g,compose(g,:modulo,7,7),values).known
    values[:zero]=datum(typemin(Int),:before,"operand")
    @test !read(g,compose(g,:absolute,7),values).known
    @test !read(g,compose(g,:plus,7,7),values).known
    values[:zero]=datum(2,:before,"")
    @test_throws ArgumentError read(g,7,values)
    @test_throws ArgumentError A.ReadGraph(P(:a,:colour),P(:a,:site))
    @test_throws ArgumentError P(:k,:sort)
end

@testset "命令、位置、共享参数、关系和分歧恢复" begin
    g=A.ReadGraph(P(:source,:site),P(:where,:sites))
    copy=compose(g,:replicate,1,2)
    merge=compose(g,:reverse,copy)
    both=compose(g,:join,merge,copy)
    examples=Dict(:source=>datum((0,0),:before,"read"),:where=>datum(Set([(1,1),(2,2)]),:before,"members"))
    @test read(g,copy,examples).value==Set([((0,0),(1,1)),((0,0),(2,2))])
    @test length(read(g,both,examples).value)==4
    @test !read(g,both,examples;limit=2).known
    @test A.observed_period([1,2,1,2,1])==2
    @test isnothing(A.observed_period([1,2,1]))
    @test compose(g,:equal_links,copy,merge)==compose(g,:equal_links,merge,copy)
    @test :arrows ∉ A.available_reads(g,:links)
    @test last(read(g,both,examples;limit=2).failures)==(both=>:work_limit)
    @test !A.derive_reads!(g,:sites;operators=[:sources,:targets],limit=1).complete

    function values(i)
        Dict(:left=>datum(i,:before,"left"),:right=>datum(2i,:before,"right"))
    end
    instances=[A.ReadExample("ev$i",values(i),3i) for i in 1:4]
    ports=[P(:left,:number),P(:right,:number)]
    fit=A.synthesize_read(ports,:number,instances;allowed=[:plus,:minus])
    @test fit.status==:matched && !isempty(fit.first_conflict)
    @test A.predict_read(fit,values(5)).value==15
    @test A.synthesize_read(ports,:number,instances;allowed=[:plus,:minus],budget=1).status==:incomplete
    @test A.synthesize_read(ports,:number,instances;allowed=[:minus],depth=1).status==:no_match
    # The nested difference right - (left - right) fits this observed family.
    nested=A.synthesize_read(ports,:number,instances;allowed=[:minus],depth=2)
    @test A.predict_read(nested,values(6)).value==18
    @test_throws ArgumentError A.synthesize_read(ports,:number,[instances;instances])
    @test_throws ArgumentError A.synthesize_read([P(:truth,:number,:after)],:number,instances)
    sample=[A.ReadExample("a",values(0),0)]
    tie=A.synthesize_read(ports,:number,sample)
    @test A.predict_read(tie,values(0)).known
    @test A.predict_read(tie,values(2)).reason==:split
    revised=A.synthesize_read(ports,:number,[sample;A.ReadExample("b",values(1),2)])
    @test A.predict_read(revised,values(2)).value==4

    slots=P[P(:input,:image),P(:action,:command)]
    function click(i,j,colour)
        board=zeros(UInt8,3,4)
        board[j+1,i+1]=colour
        d=Dict(:input=>datum(board,:before,"initial"),:action=>datum((6,i,j),:before,"menu"))
        A.ReadExample("at$i/$j",d,colour)
    end
    q=A.synthesize_read(slots,:colour,[click(0,2,1),click(1,0,5)];allowed=[:click,:at])
    @test A.predict_read(q,click(2,1,9).values).value==9
    @test q.operations==2

    # An earlier compression of the two input positions must not silently
    # choose one when the image first distinguishes them.
    ports=[P(:frame,:image),P(:first,:site),P(:second,:site)]
    readings(a,b,c)=Dict(:frame=>datum(a,:before,"board"),:first=>datum(b,:before,"left"),
        :second=>datum(c,:before,"right"))
    initial=readings(UInt8[1 3],(0,0),(0,0))
    only_one=A.synthesize_read(ports,:colour,[A.ReadExample("initial",initial,1)];allowed=[:at])
    @test only_one.operations==1
    ambiguous=readings(UInt8[2 3],(0,0),(1,0))
    @test A.predict_read(only_one,ambiguous).reason==:split
    @test A.predict_read(only_one,ambiguous;budget=1).reason==:incomplete
    @test A.predict_read(only_one,readings(UInt8[2 2],(0,0),(1,0))).value==2
    improved=A.synthesize_read(ports,:colour,[A.ReadExample("initial",initial,1),
        A.ReadExample("new",ambiguous,3)];allowed=[:at])
    @test A.predict_read(improved,readings(UInt8[5 4],(1,0),(0,0))).value==5
end
end
