using Test
using TddESCat

@testset "联合根在不同角色上复用同一去重计数定义" begin
    T=TddESCat
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"joint-count",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Color","Boolean")],
        "operators"=>Dict{String,Any}[])
    input=T.relation_atom!(signature,"open-role-pair",T.output_input_columns(:translation))
    domain=T.relation_project!(signature,input,[0])
    count=T.relation_count_distinct!(signature,input,domain;groups=[0],distinct=[1,2,3,4])
    yes=T.wire_call(T.pure_scalar_operator!(signature,"true",String[]),[])
    output=T.expected_rows_operator!(signature,[count],T.output_columns(:translation),
        [T.wire_parameter(1),T.wire_parameter(0)],yes)
    text=T.render_term(output.term)
    definition=T.relation_definition(text,signature)
    expression=(;signature,definition,library=Dict{String,Any}[],input_atoms=["open-role-pair"])
    effect=(;output_relation=(;structure=expression))
    image=T.compile_joint_output([effect,effect])
    @test image.role_slots==2
    published=merge(expression,(joint_output=(;definition=image.definition["stable_id"]),))
    rule=(effects=fill((output_relation=(structure=published,),),2),)
    input_rows=[[(7,4,8,4,2),(7,4,8,5,2)],[(3,4,8,4,2)]]
    fragments()=NamedTuple[(;family=:translation,basis=[(i,0,2)],expected=nothing,
        output_inputs=(;name="open-role-pair",bindings,counts=Tuple[],previous_action=nothing))
        for (i,bindings) in pairs(input_rows)]
    mktempdir() do directory
        store=T.RunStore(directory)
        capture=T.OperationReceipts((;store,before_ref="frame"),ReentrantLock(),Dict(),Set())
        capture.counts[("relations",T.operation_sample_name("CountDistinct",:ordinary))]=T.OPERATION_RECEIPT_SAMPLE_LIMIT
        function solve(version,frame)
            parts=fragments()
            Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture,T.JOINT_COUNT_READS_VERSION=>version) do
                @test T.resolve_joint_outputs!(parts,rule,image,Dict("id"=>1),frame)
            end
            @test getproperty.(parts,:expected)==[(2,7),(1,3)]
            @test first(parts).joint_prediction==last(parts).joint_prediction
            return first(parts).joint_prediction
        end
        old=solve(0,"frame")
        @test !hasproperty(old,:count_reads)
        @test !hasproperty(solve(1,"other"),:count_reads)
        bound=solve(1,"frame")
        @test bound.row==old.row && bound.binding==old.binding
        @test length(bound.count_reads)==2
        @test length(unique(row.request for row in bound.count_reads))==1
        @test allunique(row.node for row in bound.count_reads)
        slots=Set{String}()
        for row in bound.count_reads
            path=joinpath(directory,"learning","operations",row.operation*".json")
            @test T.content_hash(read(path))==row.operation
            body=T.read_json(path)["body"]
            node=body["count_query"]
            request=node["request"]
            @test request["ref"]==row.request && node["ref"]==row.node
            @test request["scope"]==["visible-frame","frame","components-exact","joint-output","before"]
            @test request["program"]==image.program && request["binding"]==Any["before-roles",2]
            @test request["slots"]==fill("SceneBefore",2)
            @test body["count_update"]["delivery"]["available"]
            slot=occursin("\$0",node["term"]) ? 0 : 1
            @test occursin("\$"*string(slot),node["term"])
            @test Set(Tuple(r["values"]) for r in body["inputs"][1]["rows"])==Set(input_rows[slot+1])
            push!(slots,node["term"])
        end
        @test length(slots)==2
    end
end
