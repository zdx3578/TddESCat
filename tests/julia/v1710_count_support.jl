using Test, TddESCat

const T=TddESCat
const COUNT_SLOTS=["SceneBefore"]
const INPUT_COLUMNS=[("Role","before"),("Color","before"),("Integer","before"),("Integer","before")]
const DOMAIN_COLUMNS=INPUT_COLUMNS[[1,3,4]]
const GROUP_COLUMNS=[2,0]
const DISTINCT_COLUMNS=[1]
const COUNT_LAYOUT=Dict("groups"=>GROUP_COLUMNS,"distinct"=>DISTINCT_COLUMNS)

function count_query(signature,evaluation,name,rows,groups;closed=true,distinct=DISTINCT_COLUMNS,completion_support=())
    input=T.relation_atom!(signature,name,INPUT_COLUMNS)
    raw_domain=T.relation_atom!(signature,name*"-range",DOMAIN_COLUMNS)
    completion=closed ? T.relation_witness!(evaluation,"finite_domain",completion_support;
        detail=(name,sort!(collect(keys(rows)))),events=["inventory"]) : nothing
    table=T.RelationTable(INPUT_COLUMNS,evaluation.scope,rows,closed,closed,true,completion)
    T.install_relation_atom!(evaluation,name,table)
    T.observe_relation!(evaluation,name*"-range",DOMAIN_COLUMNS,
        [(g[2],g[1],i) for (i,g) in enumerate(groups)];event_reads=["inventory"],domain_complete=true)
    domain=T.relation_project!(signature,raw_domain,[1,0])
    counted=T.relation_count_distinct!(signature,input,domain;groups=GROUP_COLUMNS,distinct)
    return (;input,domain,counted,table,layout=Dict("groups"=>GROUP_COLUMNS,"distinct"=>distinct))
end

@testset "Ordinary guard and typed output keep only their own captured request" begin
    signature(name)=Dict{String,Any}("schema_version"=>3,"signature_id"=>name,
        "sorts"=>[Dict{String,Any}("id"=>sort) for sort in ("Integer","Color","Boolean")],
        "operators"=>Dict{String,Any}[])
    guard_sig=signature("bound-count-guard")
    condition=T.relation_condition!(guard_sig,4,2;neighbor_count=1)
    guard_program=T.render_term(condition.term)
    guarded=T.relation_definition(guard_program,guard_sig)
    guard_record=Dict{String,Any}("entry"=>guarded,"connectivity"=>4,"program"=>guard_program)
    certificate=Dict{String,Any}("candidates"=>[guard_record])
    guard=T.RelationPredicate([guarded["stable_id"]],[guard_program],guard_sig,certificate,
        T.semantic_hash(certificate),Dict{String,Any}[],String[])
    frame=UInt8[1 2; 0 0]
    source=T.GuardQueryFrame("frame",frame)
    fragment=(family=:selection,basis=T.ColorCell[(0,0,1)])

    sig=signature("bound-count-output")
    binding=T.relation_atom!(sig,"open-role-pair",T.output_input_columns(:translation))
    domain=T.relation_project!(sig,binding,[0])
    count=T.relation_count_distinct!(sig,binding,domain;groups=[0],distinct=[1,2,3,4])
    yes=T.wire_call(T.pure_scalar_operator!(sig,"true",String[]),[])
    output=T.expected_rows_operator!(sig,[count],T.output_columns(:translation),
        [T.wire_parameter(1),T.wire_parameter(0)],yes)
    program=T.render_term(output.term)
    definition=T.relation_definition(program,sig)
    image=(;program,signature=sig)
    structure=(;definition,row_program=program,signature=sig,library=Dict{String,Any}[])
    relation=(;image,structure,family=:translation)
    rows=[(7,4,8,4,2)]

    mktempdir() do directory
        store=T.RunStore(directory)
        capture=T.OperationReceipts((;store,before_ref="frame"),ReentrantLock(),Dict(),Set())
        capture.counts[("relations","CountDistinct")]=T.OPERATION_RECEIPT_SAMPLE_LIMIT
        branch, predicted=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            ordinary=only(T.effect_guard_predictions([guard],[fragment],frame,();source,default=1))
            image_read=T.evaluate_output_image(relation,rows,nothing,nothing,"frame")
            return ordinary,image_read
        end
        @test only(branch.relations).truth=="proven"
        @test predicted.value==(1,7)
        guard_link=only(only(branch.relations).count_reads)
        output_link=only(predicted.count_reads)
        @test guard_link!=output_link
        for (link,purpose,text) in ((guard_link,"observation",guard_program),(output_link,"prediction",program))
            path=joinpath(directory,"learning","operations",link.operation*".json")
            @test T.content_hash(read(path))==link.operation
            query=T.read_json(path)["body"]["count_query"]
            @test query["request"]["program"]==text && query["request"]["purpose"]==purpose
            @test query["ref"]==link.node
        end
        ordinary_sample=T.operation_sample_name("CountDistinct",:ordinary)
        @test get(capture.counts,("relations",ordinary_sample),0)==0
        capture.counts[("relations",ordinary_sample)]=T.OPERATION_RECEIPT_SAMPLE_LIMIT
        later=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            T.evaluate_output_image(relation,rows,nothing,nothing,"frame")
        end
        @test later.value==predicted.value && only(later.count_reads)==output_link
        @test capture.counts[("relations",ordinary_sample)]==T.OPERATION_RECEIPT_SAMPLE_LIMIT
    end
    @test !hasproperty(T.evaluate_output_image(relation,rows,nothing,nothing,"frame"),:count_reads)
end

function check_count(evaluation,signature,query;direct=false,purpose=:observation,count_reads=nothing)
    if direct
        return T.evaluate_relation(query.counted.term,evaluation,signature;slots=COUNT_SLOTS,purpose,count_reads)
    end
    execution=T.relation_execution(query.counted.term,evaluation,signature;slots=COUNT_SLOTS,purpose)
    step=T.advance_relation_execution!(execution,evaluation,10;count_reads)
    @test step.status==:completed
    return step.table
end

function recount(evaluation,signature,query,actual;purpose=:observation)
    input=T.evaluate_relation(query.input.term,evaluation,signature;slots=COUNT_SLOTS,purpose)
    domain=T.evaluate_relation(query.domain.term,evaluation,signature;slots=COUNT_SLOTS,purpose)
    expected=T.live_relation_table(evaluation,T.exact_count_distinct(evaluation,input,domain,query.layout))
    @test T.same_relation(actual,expected)
    @test all(T.relation_support(evaluation,ref)==T.relation_support(evaluation,expected.rows[row])
        for (row,ref) in actual.rows)
    if isnothing(input.completion_ref) || isnothing(domain.completion_ref)
        @test isempty(actual.rows) && !actual.domain_complete
    else
        # Independent definition: project the live row set under the ordered
        # columns, then count its distinct values for every live domain row.
        project(row,columns)=Tuple(row[i+1] for i in columns)
        from_scratch=Set((g...,length(Set(project(row,query.layout["distinct"]) for row in keys(input.rows)
            if project(row,query.layout["groups"])==g))) for g in keys(domain.rows))
        @test Set(keys(actual.rows))==from_scratch
    end
    return (;input,domain)
end

function capture_count_support(f;subdirectory=nothing)
    isempty(ARGS) && return mktempdir(f)
    directory=abspath(only(ARGS))
    isnothing(subdirectory) || (directory=joinpath(directory,subdirectory))
    isempty(readdir(mkpath(directory))) || error("Use a new count evidence directory")
    return f(directory)
end

@testset "One prepared guard query preserves each source proof and count request" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"prepared-count-query",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    function source(frame,rows)
        scope=T.RelationScope("episode",frame,"content","guard-layout","before")
        evaluation=T.RelationEvaluation(scope,Dict("inventory"=>1,frame=>2),3)
        witness=T.relation_witness!(evaluation,"atom",();events=[frame])
        inputs=Dict{Tuple,String}(row=>witness for row in rows)
        query=count_query(sig,evaluation,"source",inputs,[(20,"subject"),(30,"other")])
        return (;evaluation,query)
    end
    examples=[("frame-a",[("subject",2,20,1),("subject",2,20,2)]),
              ("frame-b",[("subject",2,20,1),("other",3,30,1)])]
    baseline=[source(frame,rows) for (frame,rows) in examples]
    prepared=[source(frame,rows) for (frame,rows) in examples]
    program=T.render_term(first(baseline).query.counted.term)
    compiled=T.prepare_relation_query(program,sig;slots=COUNT_SLOTS)
    @test T.relation_definition(compiled)==T.relation_definition(program,sig)
    function run(f,directory,frame)
        store=T.RunStore(directory)
        capture=T.OperationReceipts((;store,before_ref=frame),ReentrantLock(),Dict(),Set())
        return Base.ScopedValues.with(f,T.OPERATION_RECEIPTS=>capture)
    end
    material(evaluation)=Dict(k=>(T.scope_identity(r.scope),r.digest,r.completion_ref) for (k,r) in evaluation.reads)
    mktempdir() do directory
        for ((frame,_),old,current) in zip(examples,baseline,prepared)
            a,b=NamedTuple[],NamedTuple[]
            older=run(joinpath(directory,frame,"original"),frame) do
                T.evaluate_relation(program,old.evaluation,sig;slots=COUNT_SLOTS,count_reads=a)
            end
            newer=run(joinpath(directory,frame,"prepared"),frame) do
                T.evaluate_prepared_relation(compiled,current.evaluation,:observation;count_reads=b)
            end
            @test T.same_relation(older,newer)
            @test old.evaluation.witnesses==current.evaluation.witnesses
            @test material(old.evaluation)==material(current.evaluation)
            @test length(a)==length(b)==1 && a==b
        end
    end
end

@testset "Ordinary projected counts carry effective row support and current proofs" begin
    scope=T.RelationScope("episode","frame","content","query-scope","before")
    events=Dict("inventory"=>1,"a"=>2,"b"=>3,"rows"=>4)
    evaluation=T.RelationEvaluation(scope,events,5)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"dynamic-count-test-v1",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    source(event)=T.relation_witness!(evaluation,"atom",();detail=event,events=[event])
    a,b,s=source.(("a","b","rows"))
    alternate=T.relation_witness!(evaluation,"or",[a,b])
    r1=("first",4,30,1)
    r2=("first",4,30,2)
    r3=("first",4,30,3)
    r4=("first",4,30,4)
    g=(30,"first")
    h=(10,"second")
    p=(20,"third")
    stages=[([r1=>s,r2=>s,r3=>s],[g,h]),([r2=>s,r3=>s],[h,g]),([r3=>s],[g]),
        ([r4=>alternate],[p,g]),([r4=>alternate],[g,p]),(Pair{Tuple,String}[],[p,g])]
    queries=[count_query(signature,evaluation,"stage-"*string(i),Dict{Tuple,String}(rows),groups)
        for (i,(rows,groups)) in enumerate(stages)]
    counts_expected=[Set([(g...,1),(h...,0)]),Set([(g...,1),(h...,0)]),Set([(g...,1)]),
        Set([(p...,0),(g...,1)]),Set([(p...,0),(g...,1)]),Set([(p...,0),(g...,0)])]
    previous_state=nothing
    changes=NamedTuple[]
    compiled=nothing
    capture_count_support() do directory
        store=T.RunStore(directory)
        capture=T.OperationReceipts((;store,before_ref="frame"),ReentrantLock(),Dict(),Set())
        for (i,query) in enumerate(queries)
            count_reads=NamedTuple[]
            actual=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                check_count(evaluation,signature,query;direct=isodd(i),count_reads)
            end
            readback=only(count_reads)
            path=joinpath(directory,"learning","operations",readback.operation*".json")
            @test T.content_hash(read(path))==readback.operation
            operation=T.read_json(path)["body"]
            node=operation["count_query"]
            @test node["request"]["ref"]==readback.request && node["ref"]==readback.node
            @test node["request"]["purpose"]=="observation" && node["request"]["scope"][2]=="frame"
            @test node["request"]["cutoff"]==5
            again=NamedTuple[]
            cached=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                check_count(evaluation,signature,query;direct=isodd(i),count_reads=again)
            end
            @test T.same_relation(actual,cached) && only(again)==readback
            @test length(T.frozen_count_reads(count_reads,"frame",T.render_term(query.counted.term)))==1
            @test isempty(T.frozen_count_reads(count_reads,"foreign-frame",T.render_term(query.counted.term)))
            @test Set(keys(actual.rows))==counts_expected[i]
            inputs=recount(evaluation,signature,query,actual)
            current=evaluation.count_workspace[:count_distinct]
            @test current.rows==inputs.input.rows && current.rows !== inputs.input.rows
            @test current.completion.input==inputs.input.completion_ref
            @test current.completion.domain==inputs.domain.completion_ref
            @test current.contract.omitted==(3,)
            @test current.contract.method.state==:row_witnesses
            @test operation["count_update"]["count_dependency_version"]==2
            @test current.instance==node["ref"]==operation["count_update"]["instance"]
            isnothing(compiled) && (compiled=current.plan)
            @test current.plan===compiled
            @test operation["count_update"]["evidence_version"]==4
            @test isnothing(operation["count_update"]["output_transition"])
            @test operation["count_update"]["state_digest"]==T.count_support_digest(current)
            @test operation["count_method"]["program"]["ref"]==compiled.program.ref
            @test operation["count_method"]["executed"]=="initial"
            @test compiled.program.initial.body.operator=="retain_row_witnesses"
            if !isnothing(previous_state)
                @test current.grouped !== previous_state.grouped
                @test current.instance != previous_state.instance
                # Test the pure update body against a full rebuild without
                # granting a predecessor to a different logical request.
                scratch=(rows=copy(previous_state.rows),grouped=copy(previous_state.grouped))
                push!(changes,compiled.advance((scratch,inputs.input,inputs.domain)))
                @test T.count_support_digest(scratch)==T.count_support_digest(current)
            end
            previous_state=current
            grouped=current.grouped
            if i<6
                @test length(grouped[g][(4,)])==[3,2,1,1,1][i]
            else
                @test isempty(grouped)
            end
        end
        records=[T.read_json(path) for path in readdir(joinpath(directory,"learning","operations");join=true)]
        results=[r["body"] for r in records if r["operation"]=="CountDistinct"]
        @test length(results)==6
        @test all(r->r["backend"]=="finite",results)
        @test all(r["count_update"]["cutoff"]==5 && r["count_update"]["purpose"]=="observation" &&
            r["output"]["completion_valid"] for r in results)
        @test length(Set(r["count_update"]["instance"] for r in results))==6
        @test all(isnothing(r["count_update"]["change"]) && isnothing(r["count_update"]["before_snapshot"]) for r in results)
        @test any(changes) do edit
            edit.inserted==edit.removed==1 && edit.appeared==edit.disappeared==0
        end
        @test any(changes) do edit
            edit.removed==edit.disappeared==1 && edit.inserted==0
        end
        cert=first(results)["count_update"]["certificate"]
        @test cert["bound"]==3
        @test cert["selected"]=="row_witnesses"
        @test [r["status"] for r in cert["candidates"]]==["refuted","refuted","refuted","sufficient"]
        @test cert["distinction"]["formula"]["kind"]=="successor"
        @test cert["distinction"]["formula"]["continuation"]["kind"]=="output"
    end
    boolean_support=T.count_support_certificate(2)
    @test boolean_support.selected==:row_witnesses
    @test boolean_support.distinction.formula.kind==:output

    # The ordinary expression cache hands off to current witnesses after a
    # premise changes. The alternate proof keeps the same observed row alive.
    actual=check_count(evaluation,signature,queries[5];direct=true)
    T.withdraw_relation_premises!(evaluation,[a])
    survived=check_count(evaluation,signature,queries[5];direct=true)
    @test keys(actual.rows)==keys(survived.rows)
    @test actual.rows[(g...,1)]!=survived.rows[(g...,1)]
    @test T.relation_support(evaluation,survived.rows[(g...,1)]).events==Set(["b","inventory"])
    @test length(evaluation.count_workspace[:count_distinct].grouped[g][(4,)])==1
    recount(evaluation,signature,queries[5],survived)
    T.withdraw_relation_premises!(evaluation,[b])
    incomplete=check_count(evaluation,signature,queries[5];direct=true)
    @test T.relation_member(incomplete,(g...,0))==T.unknown_truth
    @test isempty(evaluation.count_workspace)
    recount(evaluation,signature,queries[5],incomplete)

    complete=count_query(signature,evaluation,"restored",Dict{Tuple,String}(r2=>s),[g])
    recovered=check_count(evaluation,signature,complete;direct=true)
    recount(evaluation,signature,complete,recovered)
    @test recovered.domain_complete && recovered.rows[(g...,1)] isa String
    T.withdraw_relation_premises!(evaluation,[complete.table.completion_ref])
    @test T.relation_member(check_count(evaluation,signature,complete;direct=true),(g...,1))==T.unknown_truth
    @test isempty(evaluation.count_workspace)

    # A different cutoff, purpose or recovered proof graph starts fresh.
    different_scope=T.RelationScope("episode","other-frame","content","query-scope","before")
    other=T.RelationEvaluation(different_scope,events,5)
    @test_throws ErrorException T.exact_count_distinct(other,queries[1].table,
        T.evaluate_relation(queries[1].domain.term,evaluation,signature;slots=COUNT_SLOTS),COUNT_LAYOUT;purpose=:observation)
    @test isempty(other.count_workspace)
    next_cutoff=T.RelationEvaluation(scope,events,6)
    @test isempty(next_cutoff.count_workspace)
    isolated=count_query(signature,evaluation,"isolated",Dict{Tuple,String}(r2=>s),[g])
    observation=check_count(evaluation,signature,isolated;direct=true)
    previous=evaluation.count_workspace[:count_distinct]
    prediction=check_count(evaluation,signature,isolated;purpose=:prediction)
    @test T.same_relation(observation,prediction)
    prediction_state=evaluation.count_workspace[:count_distinct]
    @test prediction_state.plan===previous.plan
    @test prediction_state.grouped !== previous.grouped
    wire=T.pack_cognition(evaluation)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(wire)))
    @test isempty(restored.count_workspace)
    @test T.same_relation(observation,check_count(restored,signature,isolated;direct=true))
    operands=recount(restored,signature,isolated,observation)
    reopened=T.exact_count_distinct(restored,operands.input,operands.domain,isolated.layout;purpose=:observation)
    @test T.same_relation(observation,reopened)
    @test restored.count_workspace[:count_distinct].plan===previous.plan
    @test restored.count_workspace[:count_distinct].grouped !== previous.grouped
    legacy=T.parse_json(T.JSON.json(wire))
    node=only(r for r in legacy["nodes"] if r[1]=="struct" && legacy["types"][r[2]]==["type","RelationEvaluation"])
    pop!(node[3])
    @test isempty(T.unpack_cognition(legacy).count_workspace)
end

@testset "Count output change keeps the exact preceding whole typed result" begin
    scope=T.RelationScope("episode","frame","content","same-count-node","before")
    events=Dict("inventory"=>1,"old-proof"=>2,"new-proof"=>3)
    evaluation=T.RelationEvaluation(scope,events,4)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"count-output-change-v1",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    older=T.relation_witness!(evaluation,"atom",();events=["old-proof"])
    newer=T.relation_witness!(evaluation,"atom",();events=["new-proof"])
    alternate=T.relation_witness!(evaluation,"or",[older,newer])
    first,second=("first",4,30,1),("first",4,30,2)
    g,h=(30,"first"),(20,"second")
    query=count_query(signature,evaluation,"same-count",Dict{Tuple,String}(first=>alternate,second=>alternate),[g,h];
        completion_support=[alternate])
    capture_count_support(;subdirectory="output-transition") do directory
        capture=T.OperationReceipts((;store=T.RunStore(directory),before_ref="frame"),ReentrantLock(),Dict(),Set())
        Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            count_reads=NamedTuple[]
            original=check_count(evaluation,signature,query;direct=true,count_reads)
            original_state=evaluation.count_workspace[:count_distinct]
            old_digest=T.count_support_digest(original_state)
            old_rows=copy(original.rows)
            old_link=only(count_reads)
            old_path=joinpath(directory,"learning","operations",old_link.operation*".json")
            old_update=T.read_json(old_path)["body"]["count_update"]
            @test isnothing(old_update["output_transition"])
            empty!(original.rows)

            empty!(count_reads)
            T.withdraw_relation_premises!(evaluation,[older])
            revised=check_count(evaluation,signature,query;direct=true,count_reads)
            new_link=only(count_reads)
            @test new_link.node==old_link.node && new_link.request==old_link.request
            new_path=joinpath(directory,"learning","operations",new_link.operation*".json")
            new_update=T.read_json(new_path)["body"]["count_update"]
            @test new_update["before_snapshot"]==old_update["snapshot"]
            @test new_update["instance"]==old_update["instance"]==new_link.node
            @test new_update["change"]["replacements"]==2
            @test T.count_support_digest(original_state)==old_digest
            transition=new_update["output_transition"]
            @test transition["operation"]==T.content_hash(read(old_path))
            @test transition["before"]==old_update["output_snapshot"]
            edits=transition["edits"]
            @test isempty(edits["inserted"]) && isempty(edits["removed"])
            @test Set((Tuple(row),before,after) for (row,before,after) in edits["replaced"])==
                Set((row,old_rows[row],ref) for (row,ref) in revised.rows)
            @test all(old_rows[row]!=ref for (row,ref) in revised.rows)
            @test original.completion_ref!=revised.completion_ref
            @test edits["completion"]==Dict("before"=>original.completion_ref,"after"=>revised.completion_ref)
            recount(evaluation,signature,query,revised)

            empty!(count_reads)
            ranged=T.relation_execution(query.counted.term,evaluation,signature;slots=COUNT_SLOTS,pattern=(nothing,nothing,1))
            result=T.advance_relation_execution!(ranged,evaluation,10;count_reads)
            @test Set(keys(result.table.rows))==Set([(g...,1)])
            ranged_link=only(count_reads)
            @test ranged_link.node!=new_link.node
            ranged_update=T.read_json(joinpath(directory,"learning","operations",ranged_link.operation*".json"))["body"]["count_update"]
            @test ranged_update["evidence_version"]==3 && !haskey(ranged_update,"output_transition")
            @test isnothing(ranged_update["before_snapshot"]) && isnothing(ranged_update["change"])
        end
    end
end

@testset "The ordinary prepared guard consumes the typed count update" begin
    scope=T.RelationScope("episode","frame","content","prepared-count-project","before")
    events=Dict("inventory"=>1,"a"=>2,"b"=>3,"c"=>4,"d"=>5)
    evaluation=T.RelationEvaluation(scope,events,6)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"prepared-count-project-test-v1",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    source(event)=T.relation_witness!(evaluation,"atom",();events=[event])
    a,b,c,d=source.(("a","b","c","d"))
    alternate=T.relation_witness!(evaluation,"or",[a,b,c,d])
    g,h=(30,"first"),(20,"second")
    query=count_query(signature,evaluation,"guard",Dict{Tuple,String}(("first",4,30,1)=>alternate),[g,h];
        completion_support=[alternate])
    select_layout=Dict("left"=>2,"value"=>1)
    select=T.relation_operator!(signature,"SelectEqual",[query.counted.sort],query.counted.sort;layout=select_layout)
    selected=(;term=T.Call(select,query.counted.term),sort=query.counted.sort)
    projected=T.relation_project!(signature,selected,[0,1])
    prepared=T.prepare_relation_query(projected.term,signature;slots=COUNT_SLOTS)
    result(read_set)=T.evaluate_prepared_relation(prepared,evaluation,:observation;read_set)
    reads()=Dict{Tuple{String,Tuple},T.RelationRead}()
    read_evidence(rows)=Dict(key=>(r.name,T.scope_identity(r.scope),r.pattern,r.digest,r.completion_ref) for (key,r) in rows)
    function from_scratch(read_set)
        input=T.evaluate_relation(query.input.term,evaluation,signature;slots=COUNT_SLOTS,read_set)
        domain=T.evaluate_relation(query.domain.term,evaluation,signature;slots=COUNT_SLOTS,read_set)
        count=T.exact_count_distinct(evaluation,input,domain,query.layout)
        filtered=T.apply_relation_operator(evaluation,"SelectEqual",[count],select_layout)
        return T.apply_relation_operator(evaluation,"Project",[filtered],Dict("columns"=>[0,1]))
    end

    capture_count_support(;subdirectory="prepared-count-projection") do directory
        capture=T.OperationReceipts((;store=T.RunStore(directory),before_ref="frame"),ReentrantLock(),Dict(),Set())
        Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            initial=result(reads())
            original=evaluation.count_workspace[:count_projection]
            @test !original.applied && T.relation_member(initial,g)==T.proven
            @test T.same_relation(initial,result(reads()))
            @test evaluation.count_workspace[:count_projection].token === original.token
            T.withdraw_relation_premises!(evaluation,[a])
            updated_reads,expected_reads=reads(),reads()
            updated=result(updated_reads)
            current=evaluation.count_workspace[:count_projection]
            @test current.applied && current.plan.ref isa String
            @test current.parent_method==evaluation.count_workspace[:count_distinct].plan.program.ref
            @test current.token !== original.token
            @test T.same_relation(updated,from_scratch(expected_reads))
            @test read_evidence(updated_reads)==read_evidence(expected_reads)
            @test updated.rows[g]!=initial.rows[g] && updated.completion_ref!=initial.completion_ref
            @test T.relation_member(updated,h)==T.disproven
        end
        operations=[T.read_json(path) for path in readdir(joinpath(directory,"learning","operations");join=true)]
        for name in ("SelectEqual","Project")
            @test count(row->row["operation"]==name && get(get(row,"body",Dict()),"backend",nothing)=="count_projection_delta",operations)==1
        end
    end

    T.withdraw_relation_premises!(evaluation,[b])
    updated=result(reads())
    @test evaluation.count_workspace[:count_projection].applied
    @test T.same_relation(updated,from_scratch(reads()))

    other=count_query(signature,evaluation,"unrelated",Dict{Tuple,String}(("first",4,30,1)=>alternate),[g,h])
    T.evaluate_relation(other.counted.term,evaluation,signature;slots=COUNT_SLOTS)
    T.withdraw_relation_premises!(evaluation,[c])
    fallback=result(reads())
    @test !evaluation.count_workspace[:count_projection].applied
    @test T.same_relation(fallback,from_scratch(reads()))
    T.withdraw_relation_premises!(evaluation,[d])
    @test T.relation_member(result(reads()),g)==T.unknown_truth
    @test !haskey(evaluation.count_workspace,:count_projection)
end

@testset "The ordered injective layout selects and executes projected witnesses" begin
    scope=T.RelationScope("episode","frame","content","reordered-proof-layout","before")
    evaluation=T.RelationEvaluation(scope,Dict("inventory"=>1,"older"=>2,"newer"=>3),4)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"projected-count-test-v1",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    older=T.relation_witness!(evaluation,"atom",();events=["older"])
    newer=T.relation_witness!(evaluation,"atom",();events=["newer"])
    first=("first",4,30,1)
    second=("first",4,30,2)
    third=("second",2,20,5)
    g,h=(30,"first"),(20,"second")
    before=count_query(signature,evaluation,"first",Dict{Tuple,String}(first=>older,second=>older),[g,h];distinct=[3,1])
    after=count_query(signature,evaluation,"second",Dict{Tuple,String}(first=>newer,third=>newer),[h,g];distinct=[3,1])
    capture_count_support(;subdirectory="injective") do directory
        store=T.RunStore(directory)
        capture=T.OperationReceipts((;store,before_ref="frame"),ReentrantLock(),Dict(),Set())
        previous=nothing
        for (query,expected) in ((before,Set([(g...,2),(h...,0)])),(after,Set([(g...,1),(h...,1)])))
            result=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                check_count(evaluation,signature,query;direct=query===before)
            end
            @test Set(keys(result.rows))==expected
            inputs=recount(evaluation,signature,query,result)
            state=evaluation.count_workspace[:count_distinct]
            @test state.rows===nothing && state.contract.method.state==:projected_witnesses
            @test state.contract.method.inverse==(2,4,1,3)
            @test Dict(T.count_source_rows(state))==inputs.input.rows
            if !isnothing(previous)
                scratch=(;rows=nothing,grouped=copy(previous.grouped))
                @test previous.plan.advance((scratch,inputs.input,inputs.domain))==
                    (;inserted=1,removed=1,replacements=1,appeared=1,disappeared=1,inspected=4)
                @test T.count_support_digest(scratch)==T.count_support_digest(state)
                @test state.instance!=previous.instance
            end
            previous=state
            method=state.plan.program
            @test method.initial.body.operator=="keep_projected_witnesses"
            @test method.step.body.args[2].args[1].operator=="read_projected_witnesses"
            wire=T.parse_json(T.canonical_bytes(method))
            step=wire["step"]
            @test T.wire_sort(step["body"],wire["ports"];params=step["parameters"])==step["result"]
            @test_throws ErrorException T.wire_sort(step["body"],wire["ports"];params=reverse(step["parameters"]))
        end
        open=count_query(signature,evaluation,"open",Dict{Tuple,String}(first=>newer),[g];distinct=[3,1],closed=false)
        unresolved=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            check_count(evaluation,signature,open;direct=true)
        end
        @test T.relation_member(unresolved,(g...,1))==T.unknown_truth
        # The open input belongs to a third logical query. Neither of the
        # two independently complete queries can supply its missing evidence.
        retained=evaluation.count_workspace[:count_distinct]
        @test retained.instance==previous.instance
        @test retained.operation==previous.operation
        @test length(retained.history)==1
        @test only(retained.history).instance!=retained.instance
        artifacts=[T.read_json(path) for path in readdir(joinpath(directory,"learning","operations");join=true)]
        counts=[r["body"] for r in artifacts if r["operation"]=="CountDistinct"]
        @test length(counts)==2
        @test all(r["count_method"]["state"]=="projected_witnesses" for r in counts)
        @test all(isnothing(r["count_update"]["change"]) && r["backend"]=="finite" for r in counts)
        missing=only(r["body"] for r in artifacts if r["operation"]=="CountDistinctUnresolved")
        @test missing["count_method"]["missing"]==["input"]
        @test missing["output"]["completion_ref"]===nothing
        @test isnothing(T.count_predecessor(retained,missing["count_query"]["ref"]))
        @test Set(r["count_update"]["instance"] for r in counts)==
            Set([retained.instance,only(retained.history).instance])
        Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            older_id=only(retained.history).instance
            copyspace=copy(evaluation.count_workspace)
            T.discard_count_instance!(copyspace,retained.instance)
            @test copyspace[:count_distinct].instance==older_id
            @test isnothing(T.count_predecessor(copyspace[:count_distinct],retained.instance))
            T.discard_count_instance!(evaluation.count_workspace,older_id)
            @test isempty(evaluation.count_workspace[:count_distinct].history)
            @test evaluation.count_workspace[:count_distinct].operation==retained.operation
            T.discard_count_instance!(evaluation.count_workspace,retained.instance)
            @test isempty(evaluation.count_workspace)
        end
    end
end
