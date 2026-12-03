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
        resolved,_=T.registry_from(sig,lib)
        origins=Dict{String,Any}[]
        T.walk_wire(T.decode_program(text,resolved)) do _,path
            push!(origins,Dict("program_index"=>0,"expression_path"=>path,"occurrence_id"=>"occ-"*join([0;path],"."),
                "event_ref"=>"source","interpretation_ref"=>"measured","slot_bindings_ref"=>"before1","support_ref"=>"before1"))
        end
        library=T.LibrarySnapshot(T.library_version(lib),lib)
        identity=T.parse_json(read(`$worker --identity`,String))
        input=joinpath(run,"input")
        output=mkdir(joinpath(run,"output"))
        T.freeze_stitch_job(input,"row-image","seen-rows",library,sig,[text],origins,slots;repo_root=root,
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
