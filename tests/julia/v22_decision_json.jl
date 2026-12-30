using Test, TddESCat
const T=TddESCat

@testset "Heterogeneous public decisions share field traversal" begin
    @test isdefined(T,:DecisionJSON)
    W=T.DecisionJSON
    U=T.JSON.StructUtils
    a=(;id="one",result=(;events=String[],answer=nothing))
    b=(;id="two",result=(;events=["e"],answer=(;label=:yes,version=2)),extra=true)
    record=Dict{String,Any}("command_id"=>"c000000003","first"=>a,"second"=>b)
    @test W.writer(record)===W.write
    @test typeof(U.lower(W.Style(),a))===typeof(U.lower(W.Style(),b))===W.Fields
    for row in ((;x=1,y=2),(;fine=true,scale=2.0),(),(2,3),[1,2],[0.5,1.0],(;))
        @test U.lower(W.Style(),row)===row
        @test W.writer(Dict{String,Any}("payload"=>row))===T.JSON.json
    end
    @test W.writer(Dict("data"=>[a,b]))===T.JSON.json
end

# Observe the actual writer reached by the public entry, independently of
# byte identity. A fallback to the old path would also produce equal bytes.
struct WriteProbe
    seen::Vector{Symbol}
end
function T.JSON.StructUtils.lower(style::T.JSON.JSONStyle,probe::WriteProbe)
    push!(probe.seen,style isa T.DecisionJSON.Style ? :shared : :default)
    "observed"
end

@testset "The public entry selects only the intended writer" begin
    mktempdir() do dir
        store=T.RunStore(dir)
        name="c000000003.json"
        seen=Symbol[]
        row=Dict{String,Any}("command_id"=>"c000000003","numeric"=>(;x=1,y=2),"probe"=>WriteProbe(seen))
        T.write_public_decision(store,name,row)
        @test seen==[:default]
        row["probe"]=(;nested=WriteProbe(seen),evidence=nothing)
        expected=T.atomic_json(joinpath(dir,"reference"),row;digest=true)
        @test seen==[:default,:default]
        @test T.write_public_decision(store,name,row)==expected
        @test seen==[:default,:default,:shared]
    end
end

@testset "Public byte order, shared values, atomicity and hash" begin
    mktempdir() do dir
        store=T.RunStore(dir)
        name="c000000007.json"
        file=T.store_path(store,"decisions",name)
        baseline=joinpath(dir,"direct.json")
        escaped="值\t\\\n\"ℵ\0"
        key=Symbol("标点\"\n")
        shared=Any[(;a=:choice,b=(1,2)),(;empty=nothing,flag=true,late=missing)]
        cycle=Any[]
        push!(cycle,(;parent=cycle))
        rows=Any[
            (;wide=1.0e25,zero=-0.0,colour=UInt8(9),literal=escaped,opaque=:port,
              decision=NamedTuple{(key,)}((escaped,)),empty=(;),shared,again=shared),
            (;items=Any[],object=Dict("b"=>2,"a"=>1),tensor=reshape(1:4,2,2),list=(1,"x",:key)),
            (;typed=[(;name=string(i),value=(i,i+1)) for i in 1:256],cycle),
            (;proof=(;answer=(;id=1,owner="a"),terms=(Int[],Dict(:z=>:x))),open=nothing),
        ]
        for entry in rows
            record=Dict{String,Any}("command_id"=>"c000000007","z"=>entry,"a"=>rows)
            @test T.DecisionJSON.writer(record)===T.DecisionJSON.write
            old=T.atomic_json(baseline,record;digest=true)
            now=T.write_public_decision(store,name,record)
            @test old==now==T.content_hash_file(file)
            @test read(file)==read(baseline)
            @test last(read(file))==0x0a
            @test isequal(T.read_public_decision(store,name),T.read_json(baseline))
            @test record["z"]===entry && record["a"]===rows
        end
        prior=read(file)
        @test_throws ArgumentError T.write_public_decision(store,name,
            Dict{String,Any}("new"=>(;label="bad",result=(;failed=Inf))))
        @test read(file)==prior
        @test readdir(dirname(file))==[name]
        @test shared===first(rows).again
    end
end

@testset "Storage prefix and physical field order survive the write" begin
    mktempdir() do dir
        store=T.RunStore(dir)
        name="c000000008.json"
        path=T.store_path(store,"decisions",name)
        ids=[T.content_hash(string(i)) for i in 1:(T.EFFECT_DECLARATIONS_CHUNK_ROWS+1)]
        use=(;reason="distinguish_effect_definitions",subject=ids,
             comparison_domain=(;unit="excluded_models",target=ids))
        seen=Symbol[]
        item=(;choice=use,candidates=[use],probe=WriteProbe(seen))
        record=Dict{String,Any}("command_id"=>"c000000008","task_arbitration"=>item,
                                "numbers"=>(;x=3,y=4),"values"=>[1.5,2.0],"empty"=>nothing)
        saved,storage=T.pack_effect_question_lists(store,record)
        @test !isnothing(storage)
        expected=IOBuffer()
        write(expected,T.EFFECT_QUESTION_LIST_PREFIX)
        T.JSON.json(expected,storage)
        for (key,value) in saved
            write(expected,',')
            T.JSON.json(expected,key)
            write(expected,':')
            T.JSON.json(expected,value)
        end
        write(expected,"}\n")
        bytes=take!(expected)
        @test seen==[:default]
        @test T.write_public_decision(store,name,record)==T.content_hash(bytes)
        @test seen==[:default,:shared]
        @test read(path)==bytes && T.has_effect_question_storage(path)
        @test T.read_public_decision(store,name)==T.parse_json(T.JSON.json(record))
    end
end
