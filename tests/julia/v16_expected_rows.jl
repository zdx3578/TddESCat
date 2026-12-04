using Test, TddESCat
const T = TddESCat
@testset "ExpectedRows preserves output tuples and their before-scene sources" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"relation-image",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Color","Boolean")],
        "operators"=>Dict{String,Any}[])
    pair=[("Integer","before"),("Color","before")]
    domain=[("Integer","before")]
    header=[("Integer","after"),("Color","after")]
    binding=T.relation_atom!(sig,"binding",pair)
    offsets=T.relation_atom!(sig,"offset",domain)
    add=T.pure_scalar_operator!(sig,"add",["Integer","Integer"])
    less=T.pure_scalar_operator!(sig,"less",["Integer","Integer"])
    yes=T.pure_scalar_operator!(sig,"true",String[])
    call=T.wire_call
    param=T.wire_parameter
    registry,_=T.registry_from(sig,[])
    doubled=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    twice=doubled["stable_id"]
    query=T.expected_rows_operator!(sig,[binding,offsets],header,
        [call(add,[call(twice,[param(0)]),param(2)]),param(1)],call(less,[param(0),param(2)]);library=[doubled])
    text=T.render_term(query.term)
    definition=T.relation_definition(text,sig,[doubled])
    lib=[definition,doubled]
    @test definition["definition"]["dependencies"]==[twice]
    @test length(T.registry_from(sig,lib)[2])==2
    @test T.definition_depths(lib)[definition["stable_id"]]==2
    snapshot=T.LibrarySnapshot(T.library_version(lib),lib)
    slots=[Dict("sort"=>"SceneBefore")]
    required=T.scoped_search_library(snapshot,sig,[text],slots)
    @test twice in [e["stable_id"] for e in required.entries]
    unused=T.scoped_search_library(snapshot,sig,[T.render_term(offsets.term)],slots)
    scoped=T.scoped_prediction_signature(sig,unused.entries,[T.render_term(offsets.term)])
    @test isempty(unused.entries) && isempty(T.registry_from(scoped,unused.entries)[2])
    function scene(;complete=true,offset_rows=[(3,),(5,)])
        evaluation=T.RelationEvaluation(T.RelationScope("episode","before1","public","bound","before"),
            Dict("before1"=>1,"offset1"=>2),3)
        T.observe_relation!(evaluation,"binding",pair,[(1,4),(4,7)];event_reads=["before1"],domain_complete=true)
        T.observe_relation!(evaluation,"offset",domain,offset_rows;event_reads=["offset1"],domain_complete=complete)
        return evaluation
    end
    predict(term,ctx)=T.evaluate_relation(term,ctx,sig;slots=["SceneBefore"],library=lib,purpose=:prediction)
    ctx=scene()
    rows=predict(T.Call(definition["stable_id"],T.Slot(0)),ctx)
    @test Set(keys(rows.rows))==Set([(5,4),(7,4),(13,7)])
    @test rows.role==:prediction && rows.domain_complete
    @test T.relation_support(ctx,rows.rows[(7,4)]).events==Set(["before1","offset1"])
    @test T.relation_member(rows,(13,4))==T.disproven
    @test_throws ErrorException T.evaluate_relation(text,ctx,sig;slots=["SceneBefore"],library=lib)
    projection=T.relation_project!(sig,query,[1])
    @test predict(projection.term,ctx).role==:prediction
    empty=predict(text,scene(offset_rows=Tuple[]))
    @test isempty(empty.rows) && !isnothing(empty.completion_ref)
    incomplete=predict(text,scene(complete=false,offset_rows=Tuple[]))
    @test isempty(incomplete.rows) && T.relation_member(incomplete,(5,4))==T.unknown_truth
    @test predict(text,scene(complete=false)).role==:prediction
    T.withdraw_relation_premises!(ctx,["offset1"])
    @test isempty(predict(text,ctx).rows) && isnothing(predict(text,ctx).completion_ref)
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(rows)))).role==:prediction
    @test_throws ErrorException T.expected_rows_operator!(sig,[binding],header,[T.wire_slot(0),param(1)],call(yes,[]);library=lib)
    @test_throws ErrorException T.expected_rows_operator!(sig,[binding],header,[param(1),param(0)],call(yes,[]);library=lib)
    # Replacing a signature and recomputing the operator ID must still fail
    # if its declared prerequisites differ from the logical scalar calls.
    altered=deepcopy(sig)
    image=only(op for op in altered["operators"] if op["descriptor"]["kind"]=="ExpectedRows")
    empty!(image["descriptor"]["layout"]["scalar_dependencies"])
    image["symbol"]="op_"*T.operator_digest(image)
    @test_throws ErrorException T.registry_from(altered,[doubled])
    after=T.relation_atom!(sig,"after",header;phase="after")
    post=T.RelationEvaluation(T.RelationScope("episode","next","world","visible","after"),Dict("next"=>1),2)
    @test_throws ErrorException predict(after.term,post)
    old=T.parse_json(T.JSON.json(T.pack_cognition(rows)))
    entry=only(n for n in old["nodes"] if first(n)=="struct" && length(n[3])==8)
    pop!(entry[3])
    @test T.unpack_cognition(old).role==:observation

    root=normpath(joinpath(@__DIR__,"..",".."))
    worker=isempty(ARGS) ? joinpath(root,"target","release","tddesc-stitch") : abspath(first(ARGS))
    mktempdir() do run
        slots=[Dict("index"=>0,"sort"=>"SceneBefore","time_role"=>"before","role_constraints"=>[])]
        together=T.expected_rows_operator!(sig,[query,offsets],header,[param(0),param(1)],call(yes,[]);
            library=lib,joint=true)
        programs=[text,T.render_term(together.term)]
        resolved,_=T.registry_from(sig,lib)
        origins=Dict{String,Any}[]
        for (i,program) in enumerate(programs)
            T.walk_wire(T.decode_program(program,resolved)) do _,path
                push!(origins,Dict("program_index"=>i-1,"expression_path"=>path,"occurrence_id"=>"occ-"*join([i-1;path],"."),
                    "event_ref"=>"source","interpretation_ref"=>"measured","slot_bindings_ref"=>"before1","support_ref"=>"before1"))
            end
        end
        library=T.LibrarySnapshot(T.library_version(lib),lib)
        identity=T.parse_json(read(`$worker --identity`,String))
        input=joinpath(run,"input")
        output=mkdir(joinpath(run,"output"))
        T.freeze_stitch_job(input,"row-image","seen-rows",library,sig,programs,origins,slots;repo_root=root,
            config_path=joinpath(root,"config","stitch.toml"),engine_identity=identity,intent="relation")
        @test success(`$worker --manifest $(joinpath(input,"manifest.json")) --output $output`)
        packet=Dict("signature"=>sig,"definition_library"=>[doubled])
        evidence=joinpath(run,"relation.json")
        operations=[("copy",4,0),("lookup",4,0,(2,4),(3,5)),
            ("joint_lookup",4,0,(0,1),(2,0,4),(2,8,6),(3,0,5))]
        support_images=[(;operation,image=T.compile_support_image(operation)) for operation in operations]
        T.atomic_json(evidence,Dict("support_images"=>support_images,"packet"=>packet,"entry"=>definition,"open_programs"=>Dict(
            "unique_before_role_color"=>T.compile_relation_effect(:pigment).program,
            "unique_before_role_displacement"=>T.compile_relation_effect(:translation).program)))
        script="""
import json,sys
from tests.bench.v16_relation_evidence import guard_registry
from scripts.v14_public_validation import open_role_row_program, support_row_image
with open(sys.argv[1]) as f: data=json.load(f)
_,defs=guard_registry(data['packet'],data['entry'])
assert data['entry']['stable_id'] in defs
assert all(open_role_row_program(k)==v for k,v in data['open_programs'].items())
assert all(support_row_image(r['operation'])==r['image'] for r in data['support_images'])
"""
        python=get(ENV,"PYTHON","python3")
        @test success(pipeline(addenv(`$python -c $script $evidence`,"PYTHONPATH"=>join([root,joinpath(root,"python","src")],":"));stderr=stderr))
    end
    @test_throws OverflowError T.evaluate_pure_scalar_wire(call(add,[param(0),param(0)]),(typemax(Int),),registry,Dict())
end

@testset "Joint prediction tests the full shared binding before restricting any output column" begin
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"joint-row-image",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Boolean")],"operators"=>Dict{String,Any}[])
    before=[("Integer","before")]
    after=[("Integer","after")]
    left=T.relation_atom!(signature,"left-source",before)
    right=T.relation_atom!(signature,"right-source",before)
    yes=T.wire_call(T.pure_scalar_operator!(signature,"true",String[]),[])
    port=T.wire_parameter
    parents=[T.expected_rows_operator!(signature,[binding],after,[port(0)],yes) for binding in (left,right)]
    query=T.expected_rows_operator!(signature,parents,[after;after],[port(0),port(1)],yes;joint=true)
    @test_throws ErrorException T.expected_rows_operator!(signature,[first(parents)],after,[port(0)],yes;joint=true)
    function scene(left_rows;complete=true)
        context=T.RelationEvaluation(T.RelationScope("joint","frame","public","bound","before"),
            Dict("left-read"=>1,"right-read"=>2),3)
        T.observe_relation!(context,"left-source",before,left_rows;event_reads=["left-read"],domain_complete=complete)
        T.observe_relation!(context,"right-source",before,[(4,)];event_reads=["right-read"],domain_complete=true)
        return context
    end
    function streamed(ctx)
        cursor=T.relation_execution(query.term,ctx,signature;slots=["SceneBefore"],purpose=:prediction,pattern=(2,nothing))
        @test T.advance_relation_execution!(cursor,ctx,1).status==:incomplete
        cursor=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(cursor))))
        result=T.advance_relation_execution!(cursor,ctx,64)
        @test result.status==:completed
        return result.table
    end
    for (rows,complete,truth) in (([(2,)],true,T.proven), ([(2,),(3,)],true,T.unknown_truth),
            ([(2,)],false,T.unknown_truth), (Tuple[],true,T.disproven))
        ctx=scene(rows;complete)
        expected=T.evaluate_relation(query.term,ctx,signature;slots=["SceneBefore"],purpose=:prediction)
        result=streamed(ctx)
        @test T.same_relation(expected,result) && T.relation_member(result,(2,4))==truth
        @test result.role==:prediction
        if truth==T.proven
            @test T.relation_support(ctx,result.rows[(2,4)]).events==Set(["left-read","right-read"])
        end
    end

    parents=[T.relation_definition(T.render_term(p.term),signature,[]) for p in parents]
    add=T.pure_scalar_operator!(signature,"add",["Integer","Integer"])
    catalog=T.typed_relation_catalog("joint-derivation",signature,parents,[],after,NamedTuple[])
    found=nothing
    for _ in 1:12000
        candidate=T.next_construction_image!(catalog)
        isnothing(candidate) && continue
        registry,defs=T.registry_from(candidate.signature,candidate.library)
        body=T.decode_program(candidate.program,registry)
        layout=registry[body["operator"]]["descriptor"]["layout"]
        layout["version"]==2 || continue
        head=only(layout["head"])
        head==T.wire_call(add,[port(0),port(1)]) || continue
        compiled=T.relation_definition(candidate.program,candidate.signature,candidate.library)
        @test Set(T.output_prediction_parents(compiled["definition"]["body"],registry,defs))==
            Set(entry["stable_id"] for entry in parents)
        found=candidate
        break
    end
    @test !isnothing(found)
    result=T.evaluate_relation(found.program,scene([(2,)]),found.signature;
        slots=["SceneBefore"],library=found.library,purpose=:prediction)
    @test Set(keys(result.rows))==Set([(6,)])
end

@testset "A joint derivation binds parents with different typed headers" begin
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"mixed-predicted-rows",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Color","Boolean")],"operators"=>Dict{String,Any}[])
    bindings=[(name="distance",before=[("Integer","before")],after=[("Integer","after")],value=7),
              (name="shade",before=[("Color","before")],after=[("Color","after")],value=9)]
    yes=T.wire_call(T.pure_scalar_operator!(signature,"true",String[]),[])
    parents=map(bindings) do binding
        atom=T.relation_atom!(signature,binding.name,binding.before)
        query=T.expected_rows_operator!(signature,[atom],binding.after,[T.wire_parameter(0)],yes)
        T.relation_definition(T.render_term(query.term),signature)
    end
    output=vcat(getproperty.(bindings,:after)...)
    catalog=T.typed_relation_catalog("different-headers",signature,parents,[],output,NamedTuple[])
    for _ in 1:20
        T.next_construction_image!(catalog)
    end
    catalog=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(catalog))))
    ctx=T.RelationEvaluation(T.RelationScope("mixed","frame","public","bound","before"),
        Dict("distance"=>1,"shade"=>2),3)
    for binding in bindings
        T.observe_relation!(ctx,binding.name,binding.before,[(binding.value,)];event_reads=[binding.name],domain_complete=true)
    end
    image=nothing
    for _ in 1:1500
        image=T.next_construction_image!(catalog)
        isnothing(image) || break
    end
    @test !isnothing(image)
    registry,definitions=T.registry_from(image.signature,image.library)
    definition=T.relation_definition(image.program,image.signature,image.library)
    called=T.output_prediction_parents(definition["definition"]["body"],registry,definitions)
    @test Set(called)==Set(e["stable_id"] for e in parents)
    table=T.evaluate_relation(image.program,ctx,image.signature;slots=["SceneBefore"],library=image.library,purpose=:prediction)
    @test table.domain_complete && Set(keys(table.rows))==Set([(7,9)])
    @test T.relation_support(ctx,table.rows[(7,9)]).events==Set(["distance","shade"])
end

@testset "One output definition can read several distinct before roles" begin
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"repeated-prediction",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Boolean")],"operators"=>Dict{String,Any}[])
    atom=T.relation_atom!(signature,"role-reading",[("Integer","before")])
    condition=T.wire_call(T.pure_scalar_operator!(signature,"true",String[]),[])
    query=T.expected_rows_operator!(signature,[atom],[("Integer","after")],[T.wire_parameter(0)],condition)
    parent=T.relation_definition(T.render_term(query.term),signature)
    expression=(;signature,definition=parent,library=[],input_atoms=["role-reading"])
    effect=(;output_relation=(;structure=expression))
    image=T.compile_joint_output([effect,effect,effect])
    @test image.role_slots==3 && image.widths==[1,1,1]
    registry,definitions=T.registry_from(image.signature,image.library)
    body=image.definition["definition"]["body"]
    @test T.output_prediction_parents(body,registry,definitions;role_bound=true)==fill(parent["stable_id"],3)
    @test image.definition["definition"]["dependencies"]==[parent["stable_id"]]
    @test_throws ErrorException T.output_prediction_parents(body,registry,definitions)
    inputs=[(;slot=i-1,name="role-reading",rows=[(value,)],complete=true) for (i,value) in enumerate((3,9,4))]
    @test T.singleton_output_row(T.execute_joint_output(image,inputs,"before"))==(3,9,4)
    @test isnothing(T.singleton_output_row(T.execute_joint_output(image,inputs[[1,3]],"before")))
end
