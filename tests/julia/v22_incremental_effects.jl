module IncrementalEffects
using Test, TddESCat
const T = TddESCat

restore(value) = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(value))))

function exercise(directory)
    scope = T.RelationScope("incremental", "frame", "relation", "ledger", "before")
    env = T.RelationEvaluation(scope, Dict("inventory"=>1, "old"=>2, "new"=>3, "frame"=>4), 5)
    signature = Dict{String,Any}("schema_version"=>3, "signature_id"=>"v22_incremental",
        "sorts"=>Dict{String,Any}[], "operators"=>Dict{String,Any}[])
    columns = fill(("Integer","before"), 3)
    input = T.relation_atom!(signature, "operand", columns)
    domain = T.relation_atom!(signature, "domain", columns[1:1])
    layout = Dict("groups"=>[0], "distinct"=>[1])
    count = T.relation_count_distinct!(signature, input, domain; groups=[0], distinct=[1])
    compiled = T.prepare_relation_query(count.term, signature; slots=["SceneBefore"])
    wire = compiled.wire
    request = T.relation_request(env, compiled.slots, :observation, T.wire_text(wire), (nothing,nothing))
    query = T.relation_count_node(request, wire, request.range, compiled.registry[wire["operator"]])
    source(event) = T.relation_witness!(env, "atom", (); detail=event, events=[event])
    a, b, inventory = source.(("old", "new", "inventory"))
    groups = T.RelationTable(columns[1:1], scope, Dict((1,)=>inventory,(2,)=>inventory), true,true,true,inventory)
    names = ["initial","replace","delete_first","restart","insert","unchanged"]
    stages = [[1=>a,2=>a,3=>a], [1=>b,2=>a,3=>a], [2=>a,3=>a], [2=>a,3=>a],
        [1=>b,2=>a,3=>a], [1=>b,2=>a,3=>a]]
    calls = NamedTuple[]
    previous = nothing
    store = T.RunStore(directory)
    capture = T.OperationReceipts((;store,before_ref="frame"), ReentrantLock(), Dict(), Set())
    T.with_compression_run(store) do _
        for (i, pairs) in enumerate(stages)
            if i == 4
                env = restore(env)
                @test isempty(env.count_workspace)
            end
            rows = Dict{Tuple,String}((1,7,k)=>proof for (k,proof) in pairs)
            completion = T.relation_witness!(env,"finite_domain",();
                detail=sort!(collect(keys(rows))),events=["inventory"])
            table = T.RelationTable(columns,scope,rows,true,true,true,completion)
            readers = NamedTuple[]
            actual = Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                T.exact_count_distinct(env,table,groups,layout;
                    purpose=:observation,count_query=query,count_reads=readers)
            end
            full = T.exact_count_distinct(env,table,groups,layout)
            @test T.same_relation(actual,full)
            @test Set(keys(actual.rows)) == Set([(1,1),(2,0)])
            delivered = T.relation_support(env,actual.rows[(1,1)])
            @test delivered.valid && delivered.events == Set(["inventory";unique(last(p)==a ? "old" : "new" for p in pairs)])
            link = only(readers)
            rec = T.read_json(joinpath(directory,"learning","operations",link.operation*".json"))["body"]
            update = rec["count_update"]
            @test update["instance"] == link.node == query.ref
            @test update["before_operation"] == (i in (1,4) ? nothing : previous)
            @test length(env.count_workspace[:count_distinct].grouped[(1,)][(7,)]) == length(pairs)
            if i == 2
                @test update["change"]["replacements"] == 1 && update["delivery"]["carried"] == 1
            elseif i == 3
                @test update["change"]["removed"] == 1 && update["change"]["disappeared"] == 0
            elseif i == 5
                @test update["change"]["inserted"] == 1 && update["change"]["appeared"] == 0
            elseif i == 6
                @test update["delivery"]["carried"] == 2 && update["change"]["inspected"] == 6
            end
            push!(calls,(;stage=names[i],link.operation, output=update["output_snapshot"],
                sources=sort!(collect(delivered.events)), supports=length(pairs)))
            previous = link.operation
        end
    end
    calls
end

function cycle()
    graph = T.DependencyIndex()
    register(id,paths) = T.register_consumer!(graph,id,(;kind=:verification,proof_paths=paths))
    register("left",[["anchor"]])
    register("right",[["left"]])
    register("left",[["anchor"],["right"]])
    register("other",[["right"],["external"]])
    T.track_reads!(graph,"reader",["left"])
    roots = ["anchor","external"]
    @test isempty(graph.invalid)
    T.invalidate_dependents!(graph,["anchor"])
    invalid = sort!(collect(graph.invalid))
    @test invalid == ["anchor","left","reader","right"]
    restored = restore(graph)
    @test restored.invalid == graph.invalid
    return (;roots,withdrawn=["anchor"],invalid,recovered=sort!(collect(restored.invalid)))
end

@testset "第 58 项同值异源、删首行、重启、再插入、重复读与无根环" begin
    mktempdir() do directory
        calls = exercise(directory)
        proof = cycle()
        if !isempty(ARGS)
            # Keep the original bytes. The independent verifier checks each address
            # and the complete physical generation without executing Julia objects.
            records = Dict{String,String}()
            for folder in ("operations","compression","compression-publication")
                for name in readdir(joinpath(directory,"learning",folder))
                    records[folder*"/"*name] = read(joinpath(directory,"learning",folder,name),String)
                end
            end
            T.atomic_json(only(ARGS),(;version=1,calls,proof,records))
        end
    end
end
end
