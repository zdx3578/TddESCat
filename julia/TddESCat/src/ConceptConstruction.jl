quantity_output_atom(family) = family==:count ? "before-count-value" : "before-meter-value"
quantity_output(family) = family in (:count,:measurement)
const BEFORE_ROLE_ORDER = "before-role-order"
const ROLE_ORDER_COLUMNS = [("Integer","before"),("Integer","before")]
const OUTPUT_ATOMS=("open-role-pair","before-public-action","interface-component-count",BEFORE_ROLE_ORDER)

output_atoms(family) = quantity_output(family) ? (quantity_output_atom(family),"before-public-action") : OUTPUT_ATOMS
primary_output_atom(family) = first(output_atoms(family))
output_input_columns(family) = quantity_output(family) ? [("Integer","before")] :
    [fill(("Integer","before"),4);[("Color","before")]]
output_columns(family) = family==:pigment ? [("Color","after")] : fill(("Integer","after"),family==:translation ? 2 : 1)

# The after receipt stays outside the signature and supplies the independent read.
function compile_relation_effect(family)
    sig = Dict{String,Any}("schema_version"=>3,"signature_id"=>"bound-role-image-v1",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Color","Boolean")],
        "operators"=>Dict{String,Any}[])
    binding = relation_atom!(sig,primary_output_atom(family),output_input_columns(family))
    yes = pure_scalar_operator!(sig,"true",String[])
    if family == :translation
        subtract = pure_scalar_operator!(sig,"subtract",["Integer","Integer"])
        head = [wire_call(subtract,[wire_parameter(i+2),wire_parameter(i)]) for i in 0:1]
    elseif family == :pigment
        head = [wire_parameter(4)]
    elseif quantity_output(family)
        head = [wire_parameter(0)]
    else
        error("No public verification query for this relation output")
    end
    query = expected_rows_operator!(sig,[binding],output_columns(family),head,wire_call(yes,[]))
    return (;signature=sig,program=render_term(query.term))
end

function bind_prediction_input!(evaluation,image,name,bindings;public_ref=nothing,complete=true,slot=nothing)
    atom=only(op for op in image.signature["operators"] if get(get(op,"descriptor",Dict()),"kind",nothing)=="Atom" &&
        op["descriptor"]["layout"]["name"]==name)
    header=query_columns(image.signature,atom["output"])
    key=isnothing(slot) ? name : role_atom_name(slot,name)
    if !isnothing(public_ref)
        return observe_relation!(evaluation,key,header,bindings;event_reads=[public_ref],domain_complete=complete)
    end
    # A supplied model parameter or hypothetical scene has no observation credit.
    rows=Dict{Tuple,String}()
    for row in bindings
        length(row)==length(header) && all(relation_value(c[1],v) for (c,v) in zip(header,row)) ||
            error("A supplied binding violates the compiled input header")
        rows[row]=relation_witness!(evaluation,"supplied_input",();detail=[key,row])
    end
    proof=complete ? relation_witness!(evaluation,"supplied_domain",values(rows);detail=[key,sort!(collect(keys(rows)))]) : nothing
    return install_relation_atom!(evaluation,key,RelationTable(header,evaluation.scope,rows,true,complete,true,proof,:input))
end

"""Resolve the before inputs actually read by each callable prediction in the frozen body."""
function typed_output_read_plan(structure)
    root=structure.definition
    library=[structure.library;[root]]
    registry=Dict(op["symbol"]=>op for op in structure.signature["operators"])
    used=construction_vocabulary(structure.signature,library,[root["definition"]["body"]]).library
    before=get(structure,:before_relations,())
    parents=sort!(filter(e->e["stable_id"] in before || scene_prediction_definition(e["definition"],registry),used);
        by=e->e["stable_id"])
    return map([root;parents]) do e
        vocabulary=construction_vocabulary(structure.signature,library,[e["definition"]["body"]])
        atoms=sort!([op["descriptor"]["layout"]["name"] for op in vocabulary.signature["operators"]
            if get(get(op,"descriptor",Dict()),"kind",nothing)=="Atom"])
        (;definition=e["stable_id"],atoms)
    end
end

role_pair_order(row) = (cmp(row[3],row[1]),cmp(row[4],row[2]))

function output_before_tables(name,bindings,counts,previous_action;complete=true,
                              counts_complete=!isnothing(counts),role_order=false)
    rows=sort!(unique(bindings))
    counts=isnothing(counts) ? Tuple[] : sort!(unique(counts))
    history=isnothing(previous_action) ? Tuple[] : [(previous_action,)]
    tables=Dict{String,NamedTuple}(name=>(;rows,complete),
        "interface-component-count"=>(;rows=counts,complete=counts_complete),
        "before-public-action"=>(;rows=history,complete=!isempty(history)))
    if role_order && name=="open-role-pair"
        # An independent order table must identify the same unique pair as the absolute binding.
        order=length(rows)==1 ? [role_pair_order(only(rows))] : Tuple[]
        tables[BEFORE_ROLE_ORDER]=(rows=order,complete=complete && length(rows)<=1)
    end
    return tables
end

function bound_output_reads(plan,rows,domain,action,operand)
    tables=output_before_tables(get(rows,:name,"open-role-pair"),rows.bindings,rows.counts,rows.previous_action;
        role_order=any(p->BEFORE_ROLE_ORDER in p.atoms,plan))
    binding=operand isa NamedTuple ? operand : sort(operand)
    return [(;definition=p.definition,scope=semantic_hash([domain,action,binding,
        [(atom,tables[atom].rows) for atom in p.atoms]])) for p in plan]
end

output_provider_names(image) = Set(op["descriptor"]["layout"]["name"] for op in image.signature["operators"]
    if get(get(op,"descriptor",Dict()),"kind",nothing)=="Atom")

function relation_effect_inputs(image,bindings,before_ref;name=nothing,cases=nothing,complete=true,
        previous_action=nothing,interface_rows=nothing,providers=output_provider_names(image))
    if isnothing(name)
        primary=intersect(providers,("open-role-pair","before-count-value","before-meter-value"))
        name=isempty(primary) ? "open-role-pair" : only(primary)
    end
    hypothetical=isnothing(before_ref)
    scene=hypothetical ? semantic_hash(bindings) : before_ref
    scope=RelationScope(hypothetical ? "hypothetical-frame" : "visible-frame",scene,
        "components-exact",name,"before")
    evaluation=RelationEvaluation(scope,hypothetical ? Dict{String,Int}() : Dict(scene=>0),1)
    tables=output_before_tables(name,bindings,interface_rows,previous_action;complete,
        role_order=BEFORE_ROLE_ORDER in providers)
    for atom in intersect(providers,keys(tables))
        input=tables[atom]
        bind_prediction_input!(evaluation,image,atom,input.rows;public_ref=before_ref,complete=input.complete)
    end
    isnothing(cases) || bind_prediction_input!(evaluation,image,"color-cases",cases)
    return evaluation
end

function evaluate_relation_effect(image,bindings,before_ref;count_reads=nothing,kwargs...)
    evaluation=relation_effect_inputs(image,bindings,before_ref;kwargs...)
    return execute_output_relation(image,evaluation;count_reads)
end

function count_read_buffer(signature,before;guard=false)
    capture=OPERATION_RECEIPTS[]
    (isnothing(capture) || before!=capture.recorder.before_ref) && return nothing
    # Dependencies of a live consumer are not optional diagnostic samples.
    tracked=any(signature["operators"]) do op
        descriptor=get(op,"descriptor",nothing)
        !isnothing(descriptor) && (descriptor["kind"]=="CountDistinct" || guard && descriptor["kind"]=="Join")
    end
    return tracked ? NamedTuple[] : nothing
end

function frozen_count_reads(reads,before,program)
    (isnothing(reads) || isempty(reads)) && return ()
    root=content_hash(program)
    return Tuple(unique([(;row.operation,row.request,row.node) for row in reads
        if !hasproperty(row,:join) && row.before==before && row.program==root]))
end

function frozen_join_reads(reads,before,program)
    (isnothing(reads) || isempty(reads)) && return ()
    root=content_hash(program)
    return Tuple(unique([(;kind=row.join,row.operation,row.request,row.term) for row in reads
        if hasproperty(row,:join) && row.before==before && row.program==root]))
end

# One unpublished candidate owns this compiler for its training and assessment.
# It has no event, answer, count receipt, table, or revocation state.
mutable struct JointCompiler
    candidate::Union{Nothing,NamedTuple}
    preparations::Int
    reuses::Int
end
JointCompiler()=JointCompiler(nothing,0,0)

function same_joint_definition(a,b)
    typeof(a)===typeof(b) || return false
    if a isa AbstractDict
        length(a)==length(b) || return false
        return all(k->haskey(b,k) && same_joint_definition(a[k],b[k]),keys(a))
    elseif a isa AbstractArray
        return axes(a)==axes(b) && all(same_joint_definition(x,y) for (x,y) in zip(a,b))
    elseif a isa Tuple || a isa NamedTuple
        return length(a)==length(b) && all(same_joint_definition(x,y) for (x,y) in zip(a,b))
    end
    return isequal(a,b)
end

function joint_compilation!(state,program,signature,library,slots)
    if isnothing(state.candidate)
        frozen=deepcopy((;program,signature,library,slots))
        prepared=prepare_relation_query(frozen.program,frozen.signature;slots=frozen.slots,library=frozen.library)
        state.candidate=(;frozen,prepared)
        state.preparations+=1
        count_work!("joint_program_preparations")
    else
        same_joint_definition(state.candidate.frozen,(;program,signature,library,slots)) ||
            error("Joint composition changed during training")
        state.reuses+=1
        count_work!("joint_program_reuses")
    end
    return state.candidate.prepared
end

function execute_output_relation(image,evaluation;count_reads=nothing,compiler=nothing)
    start=time_ns()
    library=get(image,:library,[])
    slots=fill("SceneBefore",max(1,evaluation.role_slots))
    prepared=isnothing(compiler) ? prepare_relation_query(image.program,image.signature;slots,library) :
        joint_compilation!(compiler,image.program,image.signature,library,slots)
    return prepared_output_request(image,prepared,evaluation,start,count_reads)
end

function prepared_output_request(image,prepared,evaluation,start,count_reads)
    request=checked_relation_request(prepared,evaluation,:predict)
    authorized=time_ns()
    return with_relation_range_cost() do
        requested_output_relation(image,prepared,evaluation,request,start,authorized,count_reads)
    end
end

function requested_output_relation(image,prepared,evaluation,request,start,authorized,count_reads)
    evaluate(reads)=evaluate_prepared_relation(prepared,evaluation,:prediction;count_reads=reads)
    if isnothing(COMPRESSION_RUN[])
        return record_relation_request!(request,:direct,evaluate(count_reads),start,authorized)
    end
    direct_reads=isnothing(count_reads) ? nothing : empty(count_reads)
    streamed_reads=isnothing(count_reads) ? nothing : empty(count_reads)
    direct()=evaluate(direct_reads)
    function streamed()
        cursor=prepared_relation_execution(prepared,evaluation;purpose=:prediction)
        while true
            r=advance_relation_execution!(cursor,evaluation,256;count_reads=streamed_reads)
            r.status==:completed && return r.table
            r.status==:incomplete || error("A synchronous public input changed")
        end
    end
    atoms=map(request.context.rights) do k
        t=get(evaluation.atoms,k,nothing)
        isnothing(t) && return (k,nothing,nothing)
        live=live_relation_table(evaluation,t)
        (k,indexed_relation_range(evaluation,live,ntuple(_->nothing,length(live.columns));source=k,role=:route).digest,live.completion_ref)
    end
    reads=[semantic_hash(scope_identity(evaluation.scope)),semantic_hash(atoms),semantic_hash(image.program)]
    chosen=compression_choice(:relation,"effect-image/"*content_hash(image.program),reads,direct,streamed,same_relation;
        consumer="typed-public-output")
    isnothing(count_reads) || append!(count_reads,chosen.alternate ? streamed_reads : direct_reads)
    return record_relation_request!(request,chosen.alternate ? :streamed : :direct,chosen.value,start,authorized)
end

function joint_role_slots(expressions)
    local_atoms=[n for e in expressions for n in e.input_atoms if n!="before-public-action"]
    definitions=[e.definition["stable_id"] for e in expressions]
    return allunique(local_atoms) && allunique(definitions) ? 0 : length(expressions)
end

function compile_joint_output(effects;role_slots=joint_role_slots([m.output_relation.structure for m in effects]))
    expressions=[m.output_relation.structure for m in effects]
    definitions=[e.definition["stable_id"] for e in expressions]
    role_slots>0 || allunique(definitions) || return nothing
    slots=fill("SceneBefore",max(1,role_slots))
    signature=deepcopy(first(expressions).signature)
    for e in Iterators.drop(expressions,1)
        merge_semantic_signature!(signature,e.signature)
    end
    library=unique(e->e["stable_id"],reduce(vcat,([e.library;[e.definition]] for e in expressions)))
    registry,_=registry_from(signature,library)
    operands=[(term=Call(id,Slot(role_slots==0 ? 0 : i-1)),sort=registry[id]["output"]) for (i,id) in enumerate(definitions)]
    ports=[query_columns(signature,operand.sort) for operand in operands]
    columns=reduce(vcat,ports)
    head=[wire_parameter(i-1) for i in eachindex(columns)]
    yes=pure_scalar_operator!(signature,"true",String[])
    output=expected_rows_operator!(signature,operands,columns,head,wire_call(yes,[]);library,joint=true)
    definition=relation_definition(render_term(output.term),signature,library;slots)
    program=wire_text(wire_call(definition["stable_id"],wire_slot.(0:length(slots)-1)))
    return (;signature,library=[library;[definition]],program,definition,widths=length.(ports),role_slots)
end

function joint_input_tables(models,fragments,image)
    per_role=get(image,:role_slots,0)>0
    tables=Dict{Tuple{Int,String},NamedTuple}()
    shared_history=nothing
    for (i,(model,part)) in enumerate(zip(models,fragments))
        isnothing(part) && return nothing
        inputs=part.output_inputs
        atoms=model.output_relation.structure.input_atoms
        available=output_before_tables(inputs.name,inputs.bindings,inputs.counts,inputs.previous_action;
            counts_complete=!isempty(inputs.counts),role_order=BEFORE_ROLE_ORDER in atoms)
        for atom in atoms
            input=available[atom]
            if atom=="before-public-action"
                isnothing(shared_history) || shared_history==input || return nothing
                shared_history=input
            end
            key=(per_role ? i-1 : -1,atom)
            get!(tables,key,input)==input || return nothing
        end
    end
    return map(sort!(collect(keys(tables)))) do key
        slot,name=key
        input=(;name,tables[key].rows,tables[key].complete)
        per_role ? merge((;slot),input) : input
    end
end

const JOINT_COUNT_READS_VERSION=Base.ScopedValues.ScopedValue{Int}(0)

function execute_joint_output(image,inputs,before_ref;count_reads=nothing,compiler=nothing)
    scene=isnothing(before_ref) ? semantic_hash(inputs) : before_ref
    scope=RelationScope(isnothing(before_ref) ? "hypothetical-frame" : "visible-frame",scene,
        "components-exact","joint-output","before")
    role_slots=get(image,:role_slots,0)
    evaluation=RelationEvaluation(scope,isnothing(before_ref) ? Dict{String,Int}() : Dict(scene=>0),1;role_slots)
    history=nothing
    for input in inputs
        slot=get(input,:slot,nothing)
        (role_slots==0 ? isnothing(slot) : slot isa Int && 0<=slot<role_slots) ||
            error("Joint input belongs to a different before role")
        if input.name=="before-public-action"
            value=(input.rows,input.complete)
            isnothing(history) || history==value || error("Joint roles changed the shared public action history")
            history=value
        end
        bind_prediction_input!(evaluation,image,input.name,input.rows;public_ref=before_ref,complete=input.complete,slot)
    end
    return execute_output_relation(image,evaluation;count_reads,compiler)
end

function singleton_output_row(table)
    table.enumerated && table.domain_complete && table.witnesses_complete &&
        !isnothing(table.completion_ref) && length(table.rows)==1 || return nothing
    return only(keys(table.rows))
end

function bound_parent_predictions(relation,inputs,reads,before,families)
    image=relation.image
    registry,definitions=registry_from(image.signature,image.library)
    root=relation.structure.definition["definition"]
    parents=output_prediction_parents(root["body"],registry,definitions)
    isempty(parents) && return NamedTuple[]
    evaluation=relation_effect_inputs(image,inputs.bindings,before;inputs.name,
        interface_rows=inputs.counts,inputs.previous_action)
    return map(parents) do definition
        scope=only(r.scope for r in reads if r.definition==definition)
        comparable=families[definition]==string(relation.family) &&
            definitions[definition]["result_sort"]==root["result_sort"]
        comparable || return (;definition,scope,status=:incomparable,value=nothing)
        program=wire_text(wire_call(definition,[wire_slot(0)]))
        table=execute_output_relation(merge(image,(;program)),evaluation)
        complete=table.enumerated && table.domain_complete && table.witnesses_complete &&
            !isnothing(table.completion_ref)
        value=singleton_output_row(table)
        status=!complete ? :unread : isempty(table.rows) ? :outside_domain :
            isnothing(value) ? :ambiguous : :predicted
        return (;definition,scope,status,value)
    end
end

"""Locate a closed, empty output on a complete and uniquely grounded input."""
function unobserved_output_cell(relation,inputs,before)
    image=relation.image
    registry,_=registry_from(image.signature,image.library)
    body=decode_program(image.program,registry)
    body["kind"]=="Call" || return nothing
    descriptor=registry[body["operator"]]["descriptor"]
    descriptor["kind"]=="ExpectedRows" || return nothing
    columns=Int[]
    walk_wire(descriptor["layout"]["constraint"]) do node,_
        node["kind"]=="Param" && push!(columns,node["index"])
    end
    isempty(columns) && return nothing
    sort!(unique!(columns))
    evaluation=relation_effect_inputs(image,inputs.bindings,before;inputs.name,
        interface_rows=inputs.counts,inputs.previous_action)
    rows=Tuple[]
    try
        table=execute_output_relation(image,evaluation)
        table.enumerated && table.domain_complete && table.witnesses_complete &&
            !isnothing(table.completion_ref) && isempty(table.rows) || return nothing
        for operand in body["args"]
            program=wire_text(operand)
            row=singleton_output_row(execute_output_relation(merge(image,(;program)),evaluation))
            isnothing(row) && return nothing
            push!(rows,row)
        end
    catch ex
        ex isa OverflowError || rethrow()
        return nothing
    end
    values=collect(Iterators.flatten(rows))
    return (;columns,values=[values[i+1] for i in columns])
end

function bound_residual_omissions(relation,inputs,value,witnesses,before;capacity=nothing)
    partition=relation.residual_partition
    image=relation.image
    registry,definitions=registry_from(image.signature,image.library)
    body=decode_program(image.program,registry)
    evaluation=relation_effect_inputs(image,inputs.bindings,before;inputs.name,
        interface_rows=inputs.counts,inputs.previous_action)
    rows=Dict{String,Tuple}()
    for operand in body["args"]
        operator=operand["operator"]
        name=haskey(definitions,operator) ? operator : registry[operator]["descriptor"]["layout"]["name"]
        row=singleton_output_row(execute_output_relation(merge(image,(program=wire_text(operand),)),evaluation))
        isnothing(row) && return nothing
        rows[name]=row
    end
    attributes=partition.version==1 ? [partition.attribute] : partition.attributes
    values=Tuple(rows[residual_attribute_source(a)][a.column+1] for a in attributes)
    cells=partition.cases
    case_values(c)=partition.version==1 ? (c.value,) : c.values
    current=findfirst(c->case_values(c)==values,cells)
    isnothing(current) && return nothing
    candidates=filter(w->current-1 in w.cases,witnesses)
    isempty(candidates) && return nothing
    parents=output_prediction_parents(body,registry,definitions)
    baseline=if isempty(parents)
        base=compile_relation_effect(relation.family)
        singleton_output_row(evaluate_relation_effect(base,inputs.bindings,before;inputs.name))
    else
        rows[get(partition,:baseline,first(parents))]
    end
    isnothing(baseline) && return nothing
    columns=output_columns(relation.family)
    function corrected(residual)
        row=Tuple(map(columns,collect(baseline),collect(residual)) do (sort,_),prediction,correction
            sort=="Integer" ? Base.Checked.checked_add(prediction,correction) : something(correction,prediction)
        end)
        return relation.family==:translation ? row : only(row)
    end
    corrected(cells[current].residual)==value || return nothing
    rivals=NamedTuple[]
    for w in candidates
        other=only(k for k in w.cases if k!=current-1)+1
        alternate=corrected(cells[other].residual)
        invalid=quantity_output(relation.family) && (alternate<0 || !isnothing(capacity) && alternate>capacity)
        (alternate==value || invalid) && continue
        push!(rivals,(;w.column,w.events,expected=alternate))
    end
    return isempty(rivals) ? nothing : (;values,baseline,rivals)
end

function resolve_joint_outputs!(fragments,rule,image,action,before_ref;compiler=nothing)
    inputs=joint_input_tables(rule.effects,fragments,image)
    # A joint invocation owns one root and one set of role slots. Its
    # internal count operations cannot be attributed to a standalone call.
    capture=if JOINT_COUNT_READS_VERSION[]==1 && !isnothing(before_ref) &&
            !isnothing(inputs) && !isnothing(typed_joint_proof(first(rule.effects)))
        count_read_buffer(image.signature,before_ref)
    end
    row=if !isnothing(inputs)
        try
            singleton_output_row(execute_joint_output(image,inputs,before_ref;count_reads=capture,compiler))
        catch ex
            ex isa OverflowError || rethrow()
            nothing
        end
    end
    if isnothing(row)
        for (i,part) in pairs(fragments)
            (isnothing(part) || !isnothing(part.expected)) && continue
            input=part.output_inputs
            standalone=evaluate_output_image(rule.effects[i].output_relation,input.bindings,input.counts,input.previous_action,before_ref)
            if isnothing(standalone)
                fragments[i]=nothing
                continue
            end
            result=merge(part,(;expected=standalone.value,standalone.expected_rows,standalone.output_complete))
            fragments[i]=hasproperty(standalone,:count_reads) ? merge(result,(;standalone.count_reads)) : result
        end
        return false
    end
    definition=image.definition["stable_id"]
    binding=semantic_hash([before_ref,action,program_input.(fragments)])
    prediction=(;definition,binding,row)
    count_reads=frozen_count_reads(capture,before_ref,image.program)
    isempty(count_reads) || (prediction=merge(prediction,(;count_reads)))
    start=1
    for (i,(part,width)) in enumerate(zip(fragments,image.widths))
        projected=row[start:start+width-1]
        expected=part.family==:translation ? projected : only(projected)
        fragments[i]=merge(part,(;expected,expected_rows=[projected],output_complete=true,joint_prediction=prediction))
        start+=width
    end
    return true
end

function measure_relation_effect(part,value)
    isnothing(value) && return "unknown"
    if hasproperty(part,:expected_rows)
        part.output_complete || return "unknown"
        row=value isa Tuple ? value : (value,)
        return row in part.expected_rows ? "supported" : "refuted"
    end
    return isnothing(part.expected) ? "unknown" : value==part.expected ? "supported" : "refuted"
end

function compile_open_effect_relation(examples)
    length(examples)>=2 || return nothing
    family=first(examples).effect.family
    family in (:pigment,:translation) && all(x->x.effect.family==family,examples) || return nothing
    actual=[family==:pigment ? last(x.effect.values) : Tuple(x.effect.values) for x in examples]
    length(unique(actual))>=2 || return nothing
    observations=[open_effect_rows(family,x.effect.before,public_components(x.before)) for x in examples]
    sources=String[x.event for x in examples]
    allunique(sources) || error("One intervention cannot instantiate several construction sources")
    vocabulary=sort!(collect(union((keys(r) for r in observations)...)))
    incidence=Dict((event,attribute)=>(value==answer ? proven : disproven)
        for (event,row,answer) in zip(sources,observations,actual) for (attribute,value) in row)
    seeds=[sources]
    view=relational_factors(sources,vocabulary,incidence,seeds)
    isempty(view.concepts) && return nothing
    selectors=only(view.concepts).intent
    # A partial cell stays unknown in the Boolean carrier. Only the declared
    # fully read rectangular cut admits a linear factorization.
    readable=[v for v in vocabulary if all(haskey(r,v) for r in observations)]
    exact=rational_cut([Int(incidence[(event,v)]==proven) for event in sources,v in readable])
    certificate=(;relation=factor_certificate(view,incidence,seeds),readable,rank=exact.factor.rank,
        row_pivots=exact.factor.rows,column_pivots=exact.factor.columns,
        left=[string.(exact.factor.left[i,:]) for i in axes(exact.factor.left,1)],
        right=[string.(exact.factor.right[i,:]) for i in axes(exact.factor.right,1)])
    reads=sort!(unique!([sources;String[x.before_ref for x in examples]]))
    structure=(;kind=family==:pigment ? "unique_before_role_color" : "unique_before_role_displacement",selectors)
    image=compile_relation_effect(family)
    structure=merge(structure,(;row_program=image.program))
    relation=(;family,structure,sources,reads,certificate,image)
    # Reconstruct each measured source with just its before roles and the
    # compiled expression before making this model available for prediction.
    for (example,answer) in zip(examples,actual)
        result=open_effect_value(relation,example.effect.before,public_components(example.before);before_ref=example.before_ref)
        (isnothing(result) || result.value!=answer) && return nothing
    end
    return relation
end

function bind_open_output(m,output)
    return EffectModel(m.family,m.template,m.position,m.values,m.visibility,
        m.enclosed,m.measurement,m.count_domain,m.readings,quantity_output(m.family) ? nothing : m.numeric,output)
end

function replace_open_outputs(model,effects)
    return JointMechanism(model.id,model.action_id,effects,model.references,model.training_event,model.anchors,
        model.spacing,model.entry_colors,model.parent,model.patch,model.click)
end

function bind_open_effect_models(model,relation)
    isnothing(relation) && return (model,)
    return map(relation.structure.selectors) do selector
        structure=merge(relation.structure,(;selectors=[selector]))
        output=merge(relation,(;structure))
        replace_open_outputs(model,[bind_open_output(only(model.effects),output)])
    end
end

function compile_open_joint(schema,compiled,events)
    rows=[compiled[event] for event in schema.sources]
    all(r->length(r.output.effects)==length(first(rows).output.effects),rows) || return nothing
    parts=first(rows).output.effects
    relations=Union{Nothing,NamedTuple}[]
    for (port,part) in enumerate(parts)
        effects=[r.output.effects[port] for r in rows]
        all(e->e.family==part.family,effects) || return nothing
        if part.family in (:count,:measurement,:selection)
            push!(relations,nothing)
            continue
        end
        outcomes=part.family==:pigment ? [last(e.values) for e in effects] : [Tuple(e.values) for e in effects]
        if all(==(first(outcomes)),outcomes)
            push!(relations,nothing)
            continue
        end
        examples=map(zip(schema.sources,effects)) do (event,effect)
            pre,_=events[event]
            (;event,before_ref=pre.event["event_id"],before=last(pre.observation.frames),effect)
        end
        solved=compile_open_effect_relation(examples)
        isnothing(solved) && return nothing
        push!(relations,solved)
    end
    all(isnothing,relations) && return nothing
    links=NamedTuple[]
    for i in eachindex(parts), j in i+1:length(parts), (phase,slot) in (("before",1),("after",2))
        all(r->r.roles[i][slot]==r.roles[j][slot],rows) || continue
        all(k->parts[k].family in (:translation,:pigment,:selection),(i,j)) || return nothing
        push!(links,(;phase,left=i,right=j))
    end
    return (;relations,links)
end

function bind_open_joint(model,plan)
    effects=map(model.effects,plan.relations) do m,r
        isnothing(r) && return m
        bind_open_output(m,merge(r,(;structure=merge(r.structure,(;joint_links=plan.links)))))
    end
    return (replace_open_outputs(model,effects),)
end

function typed_joint_port_key(effect)
    family=effect.family
    role=if family==:count
        count_domain_ref(effect.count_domain,effect.template)
    elseif family==:measurement
        meter_identity(effect.measurement)
    else
        (effect.template,effect.position,effect.enclosed)
    end
    return (string(family),role)
end

const TYPED_JOINT_IMAGE_VERSION=3

include("TypedJointSources.jl")

"""Remember all ports of one jointly observed action until their typed predictors are available."""
function register_typed_joint_sources!(bank,compiled,events)
    for row in compiled
        output=row.output
        length(output.effects)>=2 && output.complete && isempty(output.residual) || continue
        all(e->quantity_output(e.family) || e.family in (:translation,:pigment),output.effects) || continue
        pattern=output.pattern
        !isnothing(pattern) && pattern.boundary==:continuous &&
            all(w->w.alignment==:aligned,pattern.windows) || continue
        # The compiled ports already carry the original same-event role join.
        before,after=events[output.event_id]
        model=observed_joint_model(output,last(before.observation.frames),last(after.observation.frames))
        ports=Tuple(typed_joint_port_key(e) for e in model.effects)
        source_ports=Tuple(local_effect_key.(output.effects))
        allunique(ports) && allunique(source_ports) || continue
        domain=trial_domain(before.observation)
        key=semantic_hash([domain,output.action,ports])
        owner=get!(bank.joint_problems,key) do
            (;model,domain,action=output.action,ports,sources=Dict{String,Tuple}(),
                order=String[],roles=Dict{String,Tuple}(),tried=Set{Tuple}(),dirty=false,image_version=TYPED_JOINT_IMAGE_VERSION)
        end
        haskey(owner.sources,output.event_id) && continue
        hasproperty(owner,:roles) || (owner=merge(owner,(roles=Dict{String,Tuple}(),)))
        owner.roles[output.event_id]=Tuple(row.roles)
        owner.sources[output.event_id]=source_ports
        push!(owner.order,output.event_id)
        empty!(owner.tried)
        bank.joint_problems[key]=merge(owner,(;dirty=true))
    end
end

function typed_joint_source(rule,trial,ports,action;observation=nothing,joint_compiler=nothing)
    sample=trial.sample
    result=trial.effects
    sources=isnothing(observation) ? ports : observation.samples
    length(sources)==length(rule.effects) && trial.action==action && !isnothing(result) && result.action==action &&
        result.event_id==sample.event_id && result.before_id==sample.before_id || return nothing
    meters=if isnothing(observation)
        trial_meters(result)
    else
        bindings=MeterBinding[]
        for s in sources
            scope=get(s,:numeric_scope,nothing)
            isnothing(scope) && continue
            scope.family=="measurement" ? push!(bindings,scope.source.binding) : append!(bindings,scope.meters)
        end
        unique!(meter_identity,bindings)
    end
    groups=public_components(sample.before)
    eval=evaluate_joint_rule(rule,sample.before,groups,enclosure_pairs(groups),trial.action;
        meters,history=sample.previous_actions,before_ref=sample.before_id,joint_compiler)
    eval.truth==proven && allunique(scope_key.(eval.fragments)) || return nothing
    row=first(eval.fragments).joint_prediction.row
    actual=if isnothing(observation)
        measured=measure_joint((;model=rule,eval.fragments),sample.after;effects=result)
        joint_query_truth(measured.assessments)==proven || return nothing
        measured.actual
    else
        observation.event==sample.event_id && observation.before==sample.before_id && observation.row==row || return nothing
        nothing
    end
    output=NamedTuple[]
    for (slot,(source,part)) in enumerate(zip(sources,eval.fragments))
        operand=program_input(part)
        quantity=quantity_output(part.family)
        !quantity && (operand=sort(operand))
        model=rule.effects[slot]
        scope=quantity ? numeric_read_contract(model,part;value_only=true) : nothing
        value=if isnothing(observation)
            index=findfirst(e->local_effect_key(e)==source,result.effects)
            isnothing(index) && return nothing
            effect=result.effects[index]
            bound=observed_port(effect,false)
            part.family==:count && (bound=merge(bound,(;support=sort(bound.support))))
            !quantity && (bound=sort(bound))
            operand==bound || return nothing
            measured=actual[scope_key(part)]
            measured==local_query_observation(result,effect) || return nothing
            measured
        else
            operand==source.operand || return nothing
            if quantity
                frozen=source.numeric_scope
                scope.instance==frozen.instance && scope.source==frozen.source || return nothing
                scope=frozen
            end
            observation.values[slot]
        end
        push!(output,(;port=slot,definition=typed_output_interface(model),operand,value,numeric_scope=scope))
    end
    inputs=joint_input_tables(rule.effects,eval.fragments,typed_joint_image(rule))
    evidence=(;event=sample.event_id,before=sample.before_id,output,inputs,row)
    return isnothing(observation) ? evidence : merge(evidence,(observation=(;observation.scope,observation.question),))
end

typed_joint_proof(model) = !hasproperty(model,:output_relation) || isnothing(model.output_relation) ? nothing :
    get(model.output_relation.structure,:joint_output,nothing)

function typed_joint_image(rule)
    isempty(rule.effects) && return nothing
    model=first(rule.effects)
    return !hasproperty(model,:output_relation) || isnothing(model.output_relation) ? nothing :
        get(model.output_relation,:joint_image,nothing)
end

function advance_typed_joint_sources!(knowledge,directory,limits,work;published=false)
    problems=knowledge.constructions.joint_problems
    isempty(problems) && return
    withdraw_joint_publications!(knowledge)
    invalid=knowledge.dependencies.invalid
    requested(p)=published || p.dirty || get(p,:image_version,0)!=TYPED_JOINT_IMAGE_VERSION ||
        !isempty(invalid) && !isdisjoint(invalid,get(p,:joint_reads,())) ||
        !isempty(get(p,:joint_invalid,())) && !issubset(p.joint_invalid,invalid)
    any(requested,values(problems)) || return
    requested_ports=Set((p.model.action_id,port) for p in values(problems) if requested(p) && length(p.order)>=2 for port in p.ports)
    candidates=Dict{Any,Vector{NamedTuple}}()
    seen=Set()
    for rule in knowledge.rules
        length(rule.effects)==1 || continue
        effect=only(rule.effects)
        definition=typed_output_interface(effect)
        isnothing(definition) && continue
        key=(rule.action_id,typed_joint_port_key(effect))
        key in requested_ports || continue
        relation=effect.output_relation
        parent=joint_parent(definition,relation,rule.id;references=unique([rule.training_event;rule.references]))
        (key,parent.occurrence) in seen && continue
        push!(seen,(key,parent.occurrence))
        push!(get!(Vector{NamedTuple},candidates,key),parent)
    end
    by_domain=Dict()
    installed=Set(getproperty.(knowledge.rules,:id))
    schemas=NamedTuple[]
    pending=ActiveMechanism[]
    registrations=NamedTuple[]
    signature=nothing
    for key in sort!(collect(keys(problems)))
        owner=problems[key]
        if get(owner,:image_version,0)!=TYPED_JOINT_IMAGE_VERSION
            empty!(owner.tried)
            owner=merge(owner,(;dirty=true,image_version=TYPED_JOINT_IMAGE_VERSION))
        end
        requested(owner) || continue
        if work==0
            problems[key]=merge(owner,(;dirty=true))
            continue
        end
        if key!=get(owner,:joint_key,nothing)
            owner=merge(owner,(joint_key=key,joint_consumers=Set{String}(),joint_retired=Dict{Tuple,NamedTuple}()))
        end
        previous=get(owner,:joint_cursor,nothing)
        oldstamp=get(owner,:joint_stamp,nothing)
        owner=merge(owner,(dirty=false,joint_cursor=nothing,joint_stamp=nothing,joint_review=nothing))
        problems[key]=owner
        trials,domain_trials,removed=get!(by_domain,owner.domain) do
            rows=isnothing(knowledge.trial_scope) || owner.domain==knowledge.trial_scope ?
                knowledge.trials : get(knowledge.trial_archive,owner.domain,PublicTrial[])
            live=isempty(invalid) ? rows : filter(t->t.sample.event_id ∉ invalid && t.sample.before_id ∉ invalid,rows)
            removed=Dict{Int,Vector{String}}()
            if length(rows)!=length(live)
                for t in rows, ref in (t.sample.event_id,t.sample.before_id)
                    ref in invalid && push!(get!(Vector{String},removed,t.action["id"]),ref)
                end
            end
            Dict(t.sample.event_id=>t for t in live),live,removed
        end
        events=filter(in(keys(trials)),owner.order)
        blocked=intersect(get(owner,:joint_invalid,String[]),invalid)
        retired=get(removed,owner.model.action_id,String[])
        owner=merge(owner,(joint_reads=events,joint_invalid=union(blocked,retired,intersect(owner.order,invalid))))
        problems[key]=owner
        length(events)>=2 || continue
        model=owner.model
        refinement=get(owner,:refinement,nothing)
        choices=[get(candidates,(model.action_id,port),()) for port in owner.ports]
        if !isnothing(refinement)
            origins=filter(r->r.id==refinement.rule,knowledge.rules)
            isempty(origins) && continue
            origin=only(origins)
            choices=map(eachindex(choices)) do i
                parent=refinement.parents[i]
                if !isnothing(parent.task)
                    task=get(knowledge.constructions.tasks,parent.task,nothing)
                    isnothing(task) && return NamedTuple[]
                    allowed=task.accepted
                    return [p for p in choices[i] if p.definition in allowed]
                end
                relation=origin.effects[i].output_relation
                structure=Base.structdiff(relation.structure,(joint_output=nothing,))
                relation=merge(relation,(;structure))
                return [joint_parent(parent.definition,relation,origin.id;references=unique([origin.training_event;origin.references]))]
            end
        end
        # Necessary conditions of typed_joint_source, independent of the
        # parent implementation. Do not compile a product with no witnesses.
        observed=get(owner,:observations,Dict{String,NamedTuple}())
        eligible=filter(events) do event
            t=trials[event]
            obs=get(observed,event,nothing)
            ports=isnothing(obs) ? get(owner.sources,event,()) : obs.samples
            length(ports)==length(model.effects) && t.action==owner.action &&
                !isnothing(t.effects) && t.effects.action==owner.action &&
                t.effects.event_id==t.sample.event_id && t.effects.before_id==t.sample.before_id
        end
        if length(eligible)<2 || (!isnothing(refinement) && length(eligible)<length(owner.order))
            count_work!("joint_domains_without_witnesses")
            continue
        end
        comparison=[(t.sample.before_id,t.sample.event_id) for t in domain_trials if t.action["id"]==model.action_id]
        reads=String[owner.order...]
        append!(reads,Iterators.flatten(comparison))
        for port in choices, p in port
            append!(reads,joint_parent_reads(p))
        end
        unique!(reads)
        seen_invalid=union(owner.joint_invalid,intersect(reads,invalid))
        choices=[filter(p->live_joint_parent(p,invalid),port) for port in choices]
        owner=merge(owner,(joint_reads=setdiff(reads,seen_invalid),joint_invalid=seen_invalid))
        problems[key]=merge(owner,(dirty=false,joint_cursor=nothing))
        any(isempty,choices) && continue
        classes=joint_compiler_classes(choices)
        profiles=joint_parent_profiles(owner,choices,eligible,trials,observed,classes)
        review=(;eligible,profiles.identities,profiles.negative,profiles.pending,profiles.unbound,
            profiles.conflict,profiles.remainder)
        if !profiles.complete
            problems[key]=merge(owner,(joint_review=merge(review,(cut=nothing,)),))
            continue
        end
        needed=isnothing(refinement) ? 2 : length(owner.order)
        stamp=semantic_hash([profiles.stamp,needed,seen_invalid,comparison])
        profiles=merge(profiles,(;stamp))
        oldstamp==stamp || empty!(owner.tried)
        compilers=Dict{Tuple,Any}()
        reusable=any(port->!allunique(p.definition for p in port),choices)
        search=visit_joint_parents!(profiles,needed;cursor=previous) do slots
            parents=Tuple(choices[i][j] for (i,j) in pairs(slots))
            ids=Tuple(p.occurrence for p in parents)
            ids in owner.tried && return true
            role_slots=joint_role_slots([p.relation.structure for p in parents])
            version=role_slots==0 ? 2 : 3
            replaces=get(owner.joint_retired,ids,nothing)
            id=joint_publication_name(key,ids,version,replaces)
            (id in installed || id in invalid) && return true
            work==0 && return false
            push!(owner.tried,ids)
            work-=1
            effects=[bind_open_output(m,p.relation) for (m,p) in zip(model.effects,parents)]
            definitions=Tuple(p.definition for p in parents)
            function compile()
                count_work!("joint_parent_compilations")
                compile_joint_output(effects;role_slots)
            end
            image=if reusable
                get!(compile,compilers,(role_slots,Tuple(classes[p.occurrence] for p in parents)))
            else
                compile()
            end
            isnothing(image) && return true
            effects=[bind_open_output(e,merge(e.output_relation,(;joint_image=image))) for e in effects]
            draft=replace_open_outputs(model,effects)
            sources=NamedTuple[]
            joint_compiler=JointCompiler()
            for (i,event) in pairs(eligible)
                observation=get(observed,event,nothing)
                source=typed_joint_source(draft,trials[event],get(owner.sources,event,()),owner.action;observation,joint_compiler)
                if !isnothing(source) && all(i in profiles.masks[k][slots[k]] for k in eachindex(slots))
                    push!(sources,source)
                end
                count_work!("joint_parent_receipt_checks")
            end
            length(sources)>=needed || return true
            # Keep the historical minimum certificate and separately bind the
            # complete comparison domain. Extra positives are not new credits.
            compared=getproperty.(sources,:event)
            resize!(sources,needed)
            lineage=[(;port=i,p.origin,p.occurrence,p.binding,p.authority,p.sources,p.references,reads=p.relation.reads,
                refuted=eligible[profiles.negative[i][slots[i]]],
                pending=eligible[profiles.pending[i][slots[i]]]) for (i,p) in pairs(parents)]
            selection=(;version=1,stamp,problem=key,owner.ports,eligible,compared,lineage,replaces)
            def=image.definition
            symbol=def["definition"]["body"]["operator"]
            operator=only(o for o in image.signature["operators"] if o["symbol"]==symbol)
            sort=only(s for s in image.signature["sorts"] if s["id"]==operator["output"])
            constant=operator["descriptor"]["layout"]["constraint"]["operator"]
            condition=only(o for o in image.signature["operators"] if o["symbol"]==constant)
            proof=(;version,owner=id,owner.domain,owner.action,definitions,sources,selection,
                compiled=(;definition=def,operator,sort,condition,image.widths),
                expressions=[e.output_relation.structure for e in effects])
            isnothing(refinement) || (proof=merge(proof,(;refinement)))
            certificate=semantic_hash(parse_json(JSON.json(proof)))
            definition=def["stable_id"]
            reference=(;version,owner=id,certificate,definition,definitions,image.widths,sources=[(;s.event,s.before) for s in sources])
            isnothing(refinement) || (reference=merge(reference,(problem=key,)))
            effects=map(effects) do effect
                relation=effect.output_relation
                structure=merge(relation.structure,(;joint_output=reference))
                dependencies=union(relation.reads,eligible,[trials[event].sample.before_id for event in eligible])
                bind_open_output(effect,merge(relation,(;structure,reads=dependencies)))
            end
            rule=JointMechanism(id,model.action_id,effects,[definition;collect(definitions)],model.training_event,model.anchors,
                model.spacing,model.entry_colors,model.parent,nothing,model.click)
            # Check all applicable trials (including trials outside the
            # support intersection) in the very domain that provided the ports.
            active=fit_joint_condition(rule,domain_trials,limits;knowledge,joint_compiler,association_scope=owner.domain)
            joint_condition_covers(active) || return true
            roots=String[definition,certificate,model.training_event]
            for p in parents
                append!(roots,joint_parent_reads(p))
            end
            guard_sources=union(eligible,active.condition.support,active.condition.excluded,
                Iterators.flatten(values(active.condition.local_support)))
            append!(roots,guard_sources)
            append!(roots,(trials[event].sample.before_id for event in guard_sources if haskey(trials,event)))
            isdisjoint(roots,invalid) || return true
            origin=(;kind=:typed_joint,key,ids,certificate)
            push!(registrations,(;id,origin,reads=unique!(roots)))
            path=joinpath(directory,"joint-compositions",certificate*".json")
            isfile(path) || atomic_json(path,proof)
            evidence=(;certificate,definitions,samples=[(;s.event,s.before,s.inputs,s.row) for s in sources])
            schema=construction_source_schema(def,def["definition"]["body"],getproperty.(sources,:event),
                def["definition"]["parameter_sorts"],0)
            push!(schemas,merge(schema,(;joint_evidence=evidence)))
            signature=isnothing(signature) ? deepcopy(image.signature) : merge_semantic_signature!(signature,image.signature)
            push!(pending,active)
            push!(installed,id)
            true
        end
        problems[key]=merge(owner,(dirty=!search.complete,joint_cursor=search.next,joint_stamp=stamp,
            joint_review=merge(review,(;search.cut))))
    end
    isempty(schemas) && return
    publish_constructed_definitions!(directory,schemas,signature)
    for (;id,origin,reads) in registrations
        register_consumer!(knowledge.dependencies,id,origin;reads)
        push!(problems[origin.key].joint_consumers,id)
    end
    append!(knowledge.rules,getproperty.(pending,:rule))
    append!(knowledge.active,pending)
end

function support_relation_roles(row,view,language;dependencies=nothing)
    edits=get(row,:edits,nothing)
    changed = if isnothing(edits)
        Set((p[2]-1,p[1]-1) for p in CartesianIndices(row.before) if row.before[p]!=row.after[p])
    else
        Set((Int(edits[i]),Int(edits[i+1])) for i in 1:4:length(edits))
    end
    roles=Set{Tuple{Int,NamedTuple}}()
    for group in view.groups
        any(c->(c[1],c[2]) in changed,group) || continue
        ink=Int(first(group)[3])
        shape=canonical_bytes(shape_template(group))
        push!(roles,(ink,support_selector("shape";shape)))
        for (ref,definition) in language
            canonical_bytes(definition.template)==shape || continue
            proof=live_role_occurrence(dependencies,ref,definition)
            isnothing(proof) || push!(roles,(ink,support_role_selector(ref,proof,shape)))
        end
    end
    return roles
end

function support_relation_read(row,view,ink,selector)
    get(row,:aligned,size(row.before)==size(row.after)) || return nothing
    role=SupportTransform(ink,ink,[selector],("copy",0,0),false)
    selected,_=support_selection(role,view,row.origin)
    isempty(selected) && return nothing
    return [(point,screen_color(row.after,point)) for point in sort!(collect(selected))]
end

function support_relation_offsets(frame,outputs)
    palette=zeros(Int,16)
    for color in frame
        palette[color+1]+=1
    end
    (x,y),color=argmin(r->palette[last(r)+1],outputs)
    return Set((p[2]-1-x,p[1]-1-y) for p in CartesianIndices(frame) if frame[p]==color)
end

function support_transfer_term(operation,source,phase)
    before="before-role-"*semantic_hash([source.before_ref,source.origin,source.context])
    observed="output-role-"*semantic_hash([source.event,phase,source.digest])
    role=Call("confirmed_before_role",Literal("Atom",before))
    output=Call("confirmed_output_role",Literal("Atom",observed))
    kind,dx,dy=operation
    relative((x,y))=Call("relative_color_read",role,Call("vec",Literal("Integer",x),Literal("Integer",y)))
    read=relative((dx,dy))
    if kind=="lookup"
        table=Call("empty_color_relation")
        for (input,value) in reverse(operation[4:end])
            table=Call("color_pair",Literal("Color",input),Literal("Color",value),table)
        end
        read=Call("color_lookup",read,table)
    elseif kind=="joint_lookup"
        reads=Call("empty_color_reads")
        for offset in support_source_offsets(operation)
            reads=Call("append_color_read",reads,relative(offset))
        end
        table=Call("empty_color_cases")
        for row in reverse(operation[5:end])
            key=Call("empty_color_key")
            for input in Base.front(row)
                key=Call("append_color_key",key,Literal("Color",input))
            end
            table=Call("color_case",key,Literal("Color",last(row)),table)
        end
        read=Call("joint_color_lookup",reads,table)
    end
    return Call("support_color_transfer",role,output,read)
end

function support_transfer_signature()
    registry=evidence_signature()
    registry["confirmed_before_role"]=primitive(("Atom",),"RoleBefore")
    registry["confirmed_output_role"]=primitive(("Atom",),"RoleAfter")
    registry["relative_color_read"]=primitive(("RoleBefore","Delta"),"SupportRead")
    registry["empty_color_relation"]=primitive((),"ColorRelation")
    registry["color_pair"]=primitive(("Color","Color","ColorRelation"),"ColorRelation")
    registry["color_lookup"]=primitive(("SupportRead","ColorRelation"),"SupportRead")
    registry["empty_color_reads"]=primitive((),"ColorReads")
    registry["append_color_read"]=primitive(("ColorReads","SupportRead"),"ColorReads")
    registry["empty_color_key"]=primitive((),"ColorKey")
    registry["append_color_key"]=primitive(("ColorKey","Color"),"ColorKey")
    registry["empty_color_cases"]=primitive((),"ColorCases")
    registry["color_case"]=primitive(("ColorKey","Color","ColorCases"),"ColorCases")
    registry["joint_color_lookup"]=primitive(("ColorReads","ColorCases"),"SupportRead")
    registry["support_color_transfer"]=primitive(("RoleBefore","RoleAfter","SupportRead"),"Relation")
    return registry
end

function support_relative_offset(read,role)
    read.name=="relative_color_read" && render_term(first(read.children))==render_term(role) ||
        error("Lost the shared source of a support read")
    return Tuple(child.value for child in last(read.children).children)
end

function lower_support_transfer(transfer)
    transfer.name=="support_color_transfer" || error("Unresolved support color transfer")
    role,_,read=transfer.children
    if read.name=="color_lookup"
        read,table=read.children
        mapping=Tuple{Int,Int}[]
        while table.name=="color_pair"
            input,value,table=table.children
            push!(mapping,(input.value,value.value))
        end
        table.name=="empty_color_relation" || error("Unresolved support lookup table")
        return ("lookup",support_relative_offset(read,role)...,mapping...)
    elseif read.name=="joint_color_lookup"
        reads,table=read.children
        offsets=Pixel[]
        while reads.name=="append_color_read"
            reads,input=reads.children
            pushfirst!(offsets,support_relative_offset(input,role))
        end
        reads.name=="empty_color_reads" && length(offsets)>1 || error("Unresolved joint support inputs")
        cases=Tuple[]
        while table.name=="color_case"
            key,value,table=table.children
            inputs=Int[]
            while key.name=="append_color_key"
                key,input=key.children
                pushfirst!(inputs,input.value)
            end
            key.name=="empty_color_key" && length(inputs)==length(offsets) || error("Unresolved joint support key")
            push!(cases,(inputs...,value.value))
        end
        table.name=="empty_color_cases" || error("Unresolved joint support lookup table")
        return ("joint_lookup",first(offsets)...,Tuple(Iterators.flatten(offsets[2:end])),cases...)
    end
    return ("copy",support_relative_offset(read,role)...)
end

function compile_support_transfer(ink,selector,operation,sources,phase,registry)
    terms=map(source->support_transfer_term(operation,source,phase),sources)
    solved=anti_unify(terms[1],terms[2],registry)
    transfer=solved.pattern
    inputs=map(terms) do term
        args=match_term(transfer,term,solved.sorts,registry)
        isnothing(args) && error("Support transfer broke a repeated input binding")
        source=render_term(instantiate_term(transfer,args))
        source==render_term(term) || error("Support transfer did not reconstruct its source")
        (;term=source,arguments=render_term.(args))
    end
    derived=lower_support_transfer(transfer)
    derived==operation || error("Compiled support expression changed its measured column")
    rule=SupportTransform(ink,ink,[selector],derived,false)
    return (;rule,expression=(;body=render_term(transfer),sorts=solved.sorts,inputs))
end

function compile_support_image(operation)
    kind=first(operation)
    kind in ("copy","lookup","joint_lookup") || error("No finite output domain for this support relation")
    offsets=support_source_offsets(operation)
    width=length(offsets)
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"support-image-v1",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Color","Boolean")],
        "operators"=>Dict{String,Any}[])
    columns=[fill(("Integer","before"),2);fill(("Color","before"),width)]
    binding=relation_atom!(sig,"support-pixels",columns)
    operands=[binding]
    if kind=="copy"
        color=wire_parameter(2)
        constraint=wire_call(pure_scalar_operator!(sig,"true",String[]),[])
    else
        push!(operands,relation_atom!(sig,"color-cases",fill(("Color","timeless"),width+1)))
        equal=pure_scalar_operator!(sig,"equal",["Color","Color"])
        matches=[wire_call(equal,[wire_parameter(i+1),wire_parameter(i+width+1)]) for i in 1:width]
        constraint=if width==1
            only(matches)
        else
            both=pure_scalar_operator!(sig,"and",["Boolean","Boolean"])
            reduce((a,b)->wire_call(both,[a,b]),matches)
        end
        color=wire_parameter(2+2*width)
    end
    output=[("Integer","after"),("Integer","after"),("Color","after")]
    query=expected_rows_operator!(sig,operands,output,[wire_parameter(0),wire_parameter(1),color],constraint)
    return (;signature=sig,program=render_term(query.term))
end

# A public menu may ask the same image about exactly the same source
# pixels at many different origins. Keep at most one physical input per
# image for this menu. The original range and witness checks, compression
# trials and request accounting still run for each occurrence.
function support_image_table!(inputs,image,bindings,before_ref,cases,complete)
    start=time_ns()
    previous=get(inputs,image,nothing)
    if isnothing(previous) || !same_joint_definition(previous.definition,image)
        previous=nothing
        definition=deepcopy(image)
        prepared=prepare_relation_query(definition.program,definition.signature;
            slots=["SceneBefore"],library=get(definition,:library,[]))
        count_work!("support_image_compilations")
    else
        definition,prepared=previous.definition,previous.prepared
    end
    key=(;bindings,before_ref,cases,complete)
    if !isnothing(previous) && isequal(key,previous.key) && isempty(previous.evaluation.withdrawn)
        evaluation=previous.evaluation
        count_work!("support_image_input_reuses")
    else
        evaluation=relation_effect_inputs(definition,bindings,before_ref;name="support-pixels",cases,complete)
        inputs[image]=(;definition,prepared,key=merge(key,(;bindings=copy(bindings))),evaluation)
        count_work!("support_image_input_builds")
    end
    return prepared_output_request(definition,prepared,evaluation,start,nothing)
end

function support_image_input(rule,view,origin,proof,before_ref=nothing;support_inputs=nothing)
    isnothing(proof) && return endpoint_input(rule,view,origin)
    image=get(proof,:row_image,nothing)
    isnothing(image) && return endpoint_input(rule,view,origin)
    rule isa SupportTransform && !rule.total || error("Unsupported binding for learned pixel image")
    selected,_=support_selection(rule,view,origin)
    isempty(selected) && return nothing
    points=sort!(collect(selected))
    offsets=support_source_offsets(rule.operation)
    bindings=Tuple[]
    for (x,y) in points
        inputs=Tuple(screen_color(view.frame,(x+dx,y+dy)) for (dx,dy) in offsets)
        any(isnothing,inputs) || push!(bindings,(x,y,inputs...))
    end
    kind=first(rule.operation)
    cases=kind=="copy" ? nothing : kind=="lookup" ? rule.operation[4:end] : rule.operation[5:end]
    complete=length(bindings)==length(points)
    table=isnothing(support_inputs) ?
        evaluate_relation_effect(image,bindings,before_ref;name="support-pixels",cases,complete) :
        support_image_table!(support_inputs,image,bindings,before_ref,cases,complete)
    values=Dict{Pixel,Int}()
    for (x,y,color) in keys(table.rows)
        (x,y) in selected || error("A support prediction escaped its bound cells")
        get!(values,(x,y),color)==color || error("A functional color expression produced competing outputs")
    end
    # Each row is keyed by a fixed coordinate. An unread offset at a different
    # coordinate cannot change its output. A missing table case stays unknown.
    return [(x-origin[1],y-origin[2],1,get(values,(x,y),nothing)) for (x,y) in points]
end

function compile_support_offer(offer,registry)
    (;ink,selector,operation,proof,refinement,trigger,source)=offer
    seeds=isnothing(refinement) ? proof.reads[1:2] : proof.reads
    compiled=compile_support_transfer(ink,selector,operation,Tuple(seeds),proof.phase,registry)
    proof=merge(proof,(;compiled.expression,row_image=compile_support_image(compiled.rule.operation)))
    isnothing(refinement) || (proof=merge(proof,(;refinement)))
    return (;compiled.rule,trigger,source,proof)
end

function support_source_extent(frame,reads)
    points=first.(reads)
    lo_x,hi_x=extrema(first.(points))
    lo_y,hi_y=extrema(last.(points))
    return (-lo_x,size(frame,2)-1-hi_x,-lo_y,size(frame,1)-1-hi_y)
end

function support_color_table(frame,reads,(dx,dy))
    table=Dict{Int,Int}()
    for ((x,y),output) in reads
        input=screen_color(frame,(x+dx,y+dy))
        isnothing(input) && return nothing
        get!(table,input,output)==output || return nothing
    end
    return table
end

function support_lookup_operations(rows,outputs)
    operations=Dict{Pixel,Tuple}()
    first_frame,second_frame=first(rows).before,rows[2].before
    first_read,second_read=outputs[1:2]
    (allequal(last.(first_read)) || allequal(last.(second_read))) && return operations
    l=support_source_extent(first_frame,first_read)
    r=support_source_extent(second_frame,second_read)
    for dx in max(l[1],r[1]):min(l[2],r[2]), dy in max(l[3],r[3]):min(l[4],r[4])
        offset=(dx,dy)
        table=support_color_table(first_frame,first_read,offset)
        isnothing(table) && continue
        any(input!=output for (input,output) in table) || continue
        table==support_color_table(second_frame,second_read,offset) || continue
        pairs=sort!(collect(table);by=first)
        operations[offset]=("lookup",dx,dy,((input,output) for (input,output) in pairs)...)
    end
    return operations
end

function factored_support_offers!(offers,ink,selector,phase,events,rows,outputs,operations;refinement=nothing)
    seeds=isnothing(refinement) ? 2 : length(events)
    vocabulary=sort!(collect(keys(operations));by=d->(sum(abs,d),d))
    incidence=Dict((event,d)=>support_relation_truth(row.before,read,operations[d])
        for (event,row,read) in zip(events,rows,outputs) if !isnothing(read) for d in vocabulary)
    factors=relational_factors(events,vocabulary,incidence,[events[1:seeds]])
    isempty(factors.concepts) && return
    concept=only(factors.concepts)
    # Measured equivalent columns share rank work and retain distinct expressions.
    representatives=Dict{Tuple,Pixel}()
    for d in vocabulary
        truth=Tuple(get(incidence,(e,d),unknown_truth) for e in events)
        all(!=(unknown_truth),truth) && get!(representatives,truth,d)
    end
    distinct=sort!(collect(values(representatives));by=d->(sum(abs,d),d))
    cut=rational_cut([Int(incidence[(e,d)]==proven) for e in events,d in distinct])
    pivots=distinct[cut.factor.columns]
    candidates=sort!(copy(concept.intent);by=d->(d ∉ pivots,sum(abs,d),d))
    reads=map(events,rows,outputs) do event,row,output
        (;event,before_ref=row.previous,origin=row.origin,context=row.context,
            digest=isnothing(output) ? nothing : semantic_hash(output))
    end
    for offset in candidates
        cells=[string(get(incidence,(e,offset),unknown_truth)) for e in events]
        proof=(;phase,offset,reads,cells,extent=concept.extent,possible=concept.possible,
            rank=cut.factor.rank,pivots)
        push!(offers,(;ink,selector,operation=operations[offset],proof,refinement))
    end
end

function refined_support_operations(rows,outputs,parent)
    prefix=support_source_offsets(parent)
    limits=[support_source_extent(row.before,read) for (row,read) in zip(rows,outputs)]
    domain=[(row.before,point,output,map(d->screen_color(row.before,point.+d),prefix))
        for (row,read) in zip(rows,outputs) for (point,output) in read]
    any(r->any(isnothing,r[4]),domain) && return Dict{Pixel,Tuple}()
    operations=Dict{Pixel,Tuple}()
    for dx in maximum(l->l[1],limits):minimum(l->l[2],limits),
        dy in maximum(l->l[3],limits):minimum(l->l[4],limits)
        offset=(dx,dy)
        offset in prefix && continue
        table=Dict{Tuple,Int}()
        consistent=true
        for (frame,point,output,inputs) in domain
            key=(inputs...,screen_color(frame,point.+offset))
            if get!(table,key,output)!=output
                consistent=false
                break
            end
        end
        consistent || continue
        extra=Tuple(Iterators.flatten((Base.tail(prefix)...,offset)))
        cases=sort!([(key...,output) for (key,output) in table])
        operations[offset]=("joint_lookup",first(prefix)...,extra,cases...)
    end
    return operations
end

function refine_support_transfer(bank,events,rule,phase,ground,refinement)
    rows=[bank[event] for event in events]
    selector=only(rule.selectors)
    ink=rule.input_color
    outputs=[support_relation_read(row,ground(row.before),ink,selector) for row in rows]
    any(isnothing,outputs) && return NamedTuple[]
    support_relation_truth(last(rows).before,last(outputs),rule.operation)==disproven || return NamedTuple[]
    operations=refined_support_operations(rows,outputs,rule.operation)
    isempty(operations) && return NamedTuple[]
    offers=NamedTuple[]
    factored_support_offers!(offers,ink,selector,phase,events,rows,outputs,operations;refinement)
    return offers
end

function support_transfer_factors(bank,events,views;language,dependencies=nothing,action_id,phase)
    length(events) in (2,3) || error("A support factor needs two distinct source events")
    allunique(events) || error("A support factor repeated a confirmed event")
    rows=[bank[e] for e in events]
    all(row->get(row,:aligned,size(row.before)==size(row.after)),rows[1:2]) || return NamedTuple[]
    views=[views(row.before) for row in rows]
    roles=union((support_relation_roles(row,view,language;dependencies) for (row,view) in zip(rows[1:2],views[1:2]))...)
    if action_id==6
        ink=screen_color(rows[1].before,rows[1].origin)
        isnothing(ink) || push!(roles,(ink,support_selector("clicked")))
    end
    offers=NamedTuple[]
    for (ink,selector) in sort!(collect(roles);by=canonical_bytes)
        outputs=[support_relation_read(row,view,ink,selector) for (row,view) in zip(rows,views)]
        any(isnothing,outputs[1:2]) && continue
        first_values,second_values=last.(outputs[1]),last.(outputs[2])
        first_values==second_values && continue
        changed(row,reads)=any(p->screen_color(row.before,first(p))!=last(p),reads)
        any(changed(row,read) for (row,read) in zip(rows[1:2],outputs[1:2])) || continue
        offsets=union((support_relation_offsets(row.before,read) for (row,read) in zip(rows[1:2],outputs[1:2]))...)
        copies=Dict(offset=>("copy",offset...) for offset in offsets)
        factored_support_offers!(offers,ink,selector,phase,events,rows,outputs,copies)
        lookups=support_lookup_operations(rows,outputs)
        isempty(lookups) || factored_support_offers!(offers,ink,selector,phase,events,rows,outputs,lookups)
    end
    return offers
end

struct RelationPredicate <: MotionPredicate
    candidates::Vector{String}
    programs::Vector{String}
    signature::Dict{String,Any}
    certificate::Dict{String,Any}
    certificate_sha::String
    library::Vector{Dict{String,Any}}
    macro_refs::Vector{String}
    publication::Union{Nothing,String}
end

RelationPredicate(candidates,programs,signature,certificate,sha,library,macros) =
    RelationPredicate(candidates,programs,signature,certificate,sha,library,macros,nothing)

predicate_record(p::RelationPredicate) = Dict("kind"=>"relation_predicate","definition_ids"=>p.candidates,
    "view"=>"color-support","certificate_sha256"=>p.certificate_sha,"search_macros"=>p.macro_refs)
predicate_meaning(p::RelationPredicate) = (;kind="relation_predicate",definitions=sort(p.candidates),view="color-support")

"""Receipt-local grounding shared by all consumers of a bound relation guard."""
struct GuardQueryFrame
    event::String
    frame::Matrix{UInt8}
    bindings::Dict{String,NamedTuple}
end
GuardQueryFrame(event,frame) = GuardQueryFrame(event,frame,Dict())

function guard_context(frame,binding,source::GuardQueryFrame)
    frame === source.frame || throw(ArgumentError("Guard query belongs to a different public frame"))
    key = semantic_hash(relation_binding_identity(binding))
    return get!(source.bindings,key) do
        observed_relation_context(frame,binding,source.event)
    end
end

guard_context(frame,binding,source::AbstractString) = observed_relation_context(frame,binding,source)
guard_context(frame,binding,::Nothing) = observed_relation_context(frame,binding,
    binding isa MotionBinding && !isnothing(binding.grouping) ? binding.grouping.event :
        semantic_hash([size(frame),frame_key(frame)]);episode="hypothetical-frame")

function observed_relation_context(frame,binding,event; slot=0,episode="visible-frame")
    if binding isa MotionBinding && !isnothing(binding.grouping)
        binding.grouping.event==event && binding.grouping.phase=="before" ||
            throw(ArgumentError("Member interpretation escaped its before-frame"))
    end
    views = [(connectivity,support_features(frame,binding;connectivity,orders=false)) for connectivity in (4,8)]
    view = (binding isa CountRelationBinding ? "count-domain-" : "color-support-") *
        semantic_hash(relation_binding_identity(binding))
    scope = RelationScope(episode,event,"components-exact",view,"before")
    context = RelationEvaluation(scope,Dict(event=>0),1;slot)
    subjects = Dict{Int,Union{String,Nothing}}()
    for (connectivity,support) in views
        subjects[connectivity] = support.subject
        edges=observe_relation!(context,"adjacent-" * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN],
            support.neighbor;event_reads=[event],domain_complete=true)
        colors=observe_relation!(context,"color-" * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN],
            support.colors;event_reads=[event],domain_complete=true)
        # support_features emits a color for every distinct region_roles
        # entry. Both endpoints of every adjacency are images of this same
        # map. Extra domain/group subjects do not share this construction.
        if COMPONENT_KEY_PROOFS[] && binding isa MotionBinding && isnothing(binding.grouping) &&
                episode=="visible-frame" && slot==0
            issue_component_keys!(context,edges,colors)
        end
        observe_relation!(context,"member-" * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN],
            get(support,:membership,Tuple{String,String}[]);event_reads=[event],domain_complete=!isnothing(support.subject))
        if binding isa CountRelationBinding && !isnothing(support.subject)
            observe_relation!(context,"count-domain-" * string(connectivity),[BEFORE_ROLE_COLUMN],
                [(support.subject,)];event_reads=[event],domain_complete=true)
        elseif !(binding isa CountRelationBinding)
            for (label,rows) in (("member-color-",get(support,:member_colors,Tuple{String,Int}[])),
                                 ("member-contact-",get(support,:member_contacts,Tuple{String,Int}[])))
                observe_relation!(context,label*string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN],
                    rows;event_reads=[event],domain_complete=support.composite)
            end
        end
    end
    return (; context,subjects,predictions=Dict{Tuple,NamedTuple}())
end

# A bound support is the domain of these atoms. An off-frame leading edge
# is unreadable, even when the visible part alone contains a matching pixel.
const GUARD_DIRECTIONS=Base.ScopedValues.ScopedValue(false)
const ENTRY_DIRECTIONS=(("left",(-1,0)),("above",(0,-1)),("below",(0,1)),("right",(1,0)))

function install_entry_profile!(ctx,direction,profile)
    label="focus-entry-"*direction*"-4"
    haskey(ctx.context.atoms,label) && return
    ref=ctx.subjects[4]
    complete=!isnothing(ref) && !isnothing(profile)
    rows=complete ? [(ref,c-1) for c in eachindex(profile) if profile[c]>0] : Tuple{String,Int}[]
    observe_relation!(ctx.context,label,[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN],rows;
        event_reads=[ctx.context.scope.frame_ref],domain_complete=complete,enumerated=complete)
end

function entry_condition!(signature,direction,color)
    atom=relation_atom!(signature,"focus-entry-"*direction*"-4",[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN])
    op=relation_operator!(signature,"SelectEqual",[atom.sort],atom.sort;layout=Dict("left"=>1,"value"=>color))
    return relation_project!(signature,(;term=Call(op,atom.term),sort=atom.sort),[0])
end

function discover_entry_guards!(test,contexts,sources)
    positive=findall(s->s.verdict==proven,sources)
    negative=findall(s->s.verdict==disproven,sources)
    (isempty(positive) || isempty(negative)) && return
    labelled=[positive;negative]
    any(i->isnothing(contexts[i].subjects[4]),labelled) && return
    supports=[contrast_support(r.sample.before,r.binding) for r in sources]
    for (direction,shift) in ENTRY_DIRECTIONS
        profiles=[isnothing(cells) ? nothing : entry_profile(r.sample.before,cells,shift)
            for (r,cells) in zip(sources,supports)]
        any(i->isnothing(profiles[i]),labelled) && continue
        # The new question must distinguish every labelled source before
        # allocating relation tables. Unknown sources are still queried.
        common=findall(!iszero,profiles[first(positive)])
        filter!(c->all(i->profiles[i][c]>0,positive) && all(i->iszero(profiles[i][c]),negative),common)
        isempty(common) && continue
        for (ctx,profile) in zip(contexts,profiles)
            install_entry_profile!(ctx,direction,profile)
        end
        for c in common
            test(4,c-1;generator="directional_entry",direction)
        end
    end
end

function read_entry_directions!(observed,frame,binding,candidates)
    cells=nothing
    for candidate in candidates
        direction=get(candidate,"entry_direction",nothing)
        isnothing(direction) && continue
        haskey(observed.context.atoms,"focus-entry-"*direction*"-4") && continue
        pos=findfirst(p->first(p)==direction,ENTRY_DIRECTIONS)
        !isnothing(pos) && candidate["connectivity"]==4 || error("Invalid entry direction")
        isnothing(cells) && (cells=contrast_support(frame,binding))
        profile=isnothing(cells) ? nothing : entry_profile(frame,cells,last(ENTRY_DIRECTIONS[pos]))
        install_entry_profile!(observed,direction,profile)
    end
end

# A complete profile can license a negative as well as a positive. Inspect
# the current proof of every participating table, including the colour side
# of a join. An unavailable table is not an empty relation.
function closed_guard_atom(e,name,column)
    t=get(e.atoms,name,nothing)
    isnothing(t) && return nothing
    t.role===:observation && t.scope==e.scope && t.scope.phase=="before" &&
        length(t.columns)==2 && t.columns[1]==BEFORE_ROLE_COLUMN && t.columns[2]==column ||
        return nothing
    live=live_relation_table(e,t)
    live.enumerated && live.domain_complete && live.witnesses_complete &&
        !isnothing(live.completion_ref) || return nothing
    proof=get(e.witnesses,live.completion_ref,nothing)
    !isnothing(proof) && proof["scope"]==scope_identity(e.scope) &&
        all(ref->get(e.sequence_by_event,ref,e.cutoff)<e.cutoff,proof["event_reads"]) || return nothing
    return live
end

function member_contact_pairs(ctx,connectivity)
    subject=ctx.subjects[connectivity]
    isnothing(subject) && return nothing
    suffix=string(connectivity)
    edges=closed_guard_atom(ctx.context,"member-"*suffix,BEFORE_ROLE_COLUMN)
    (isnothing(edges) || isempty(edges.rows)) && return nothing
    pigments=closed_guard_atom(ctx.context,"member-color-"*suffix,BEFORE_COLOR_COLUMN)
    isnothing(pigments) && return nothing
    contacts=closed_guard_atom(ctx.context,"member-contact-"*suffix,BEFORE_COLOR_COLUMN)
    isnothing(contacts) && return nothing
    members=Set(id for (parent,id) in keys(edges.rows) if parent==subject)
    colors=Dict{String,Vector{Int}}()
    for (id,color) in keys(pigments.rows)
        id in members && push!(get!(Vector{Int},colors,id),color)
    end
    all(haskey(colors,id) for id in members) || return nothing
    return Set((color,other) for (id,other) in keys(contacts.rows)
        if id in members for color in colors[id])
end

function member_contact_condition!(signature,connectivity,pair)
    members=relation_atom!(signature,"member-"*string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN])
    function selected(label,color)
        a=relation_atom!(signature,label*string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN])
        op=relation_operator!(signature,"SelectEqual",[a.sort],a.sort;layout=Dict("left"=>1,"value"=>color))
        return (;term=Call(op,a.term),sort=a.sort)
    end
    # Join on the member before projecting to the whole.
    witnessed=relation_join!(signature,selected("member-color-",first(pair)),selected("member-contact-",last(pair));
        shared=[(0,0)],output=[0])
    return relation_join!(signature,members,witnessed;shared=[(1,0)],output=[0])
end

function relation_condition!(signature,connectivity,pigment;slot=0,neighbor_count=nothing,membership=false,count_subject=membership)
    graph = membership ? "member-" : "adjacent-"
    edges = relation_atom!(signature,graph * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN];slot)
    scope = count_subject ? relation_atom!(signature,"count-domain-" * string(connectivity),[BEFORE_ROLE_COLUMN];slot) : nothing
    if count_subject && !membership && !isnothing(neighbor_count)
        edges = relation_join!(signature,edges,scope;shared=[(0,0)],output=[0,1])
    end
    colors = relation_atom!(signature,"color-" * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN];slot)
    filtered = if isnothing(pigment)
        # A role with several observed colours still counts once. Keep its
        # original rows and their alternatives until CountDistinct groups them.
        isnothing(neighbor_count) && throw(ArgumentError("A role total requires a measured cardinality"))
        colors
    else
        selected = relation_operator!(signature,"SelectEqual",[colors.sort],colors.sort;
            layout=Dict("left"=>1,"value"=>pigment))
        (; term=Call(selected,colors.term),sort=colors.sort)
    end
    joined = relation_join!(signature,edges,filtered;shared=[(1,0)],output=[0,1,3])
    if !isnothing(neighbor_count)
        domain = isnothing(scope) ? relation_project!(signature,colors,[0]) : scope
        counts = relation_count_distinct!(signature,joined,domain;groups=[0],distinct=[1])
        matches = relation_operator!(signature,"SelectEqual",[counts.sort],counts.sort;
            layout=Dict("left"=>1,"value"=>neighbor_count))
        matched = (;term=Call(matches,counts.term),sort=counts.sort)
        return relation_project!(signature,matched,[0])
    end
    return relation_project!(signature,joined,[0])
end

function observed_neighbor_profile(observed,connectivity;membership=false)
    subject = observed.subjects[connectivity]
    isnothing(subject) && return nothing
    suffix = string(connectivity)
    graph = (membership ? "member-" : "adjacent-") * suffix
    edges=closed_guard_atom(observed.context,graph,BEFORE_ROLE_COLUMN)
    isnothing(edges) && return nothing
    pigments=closed_guard_atom(observed.context,"color-"*suffix,BEFORE_COLOR_COLUMN)
    isnothing(pigments) && return nothing
    colors = Dict{String,Vector{Int}}()
    for (role,pigment) in keys(pigments.rows)
        push!(get!(Vector{Int},colors,role),pigment)
    end
    counts = zeros(Int,16)
    roles = 0
    cursor = nothing
    while true
        page = relation_page!(observed.context,graph,(subject,nothing),64;cursor)
        page.execution == "completed" || return nothing
        # Each adjacency or membership fact is one distinct ordered pair.
        # Different pigments of a composite must not change the role count.
        for ((_,neighbor),_) in page.rows
            haskey(colors,neighbor) || return nothing
            roles += 1
            for pigment in colors[neighbor]
                counts[pigment+1] += 1
            end
        end
        page.coverage == "complete" && return (;counts,roles)
        cursor = page.cursor
        isnothing(cursor) && return nothing
    end
end

neighbor_pigments(profile) = isnothing(profile) ? nothing : profile.counts
observed_neighbor_counts(observed,connectivity;membership=false) =
    neighbor_pigments(observed_neighbor_profile(observed,connectivity;membership))

function separating_role_count(profiles,positive,negative)
    (isempty(positive) || isempty(negative)) && return nothing
    any(i->isnothing(profiles[i]),positive) && return nothing
    n=profiles[first(positive)].roles
    all(i->profiles[i].roles==n,positive) || return nothing
    all(i->!isnothing(profiles[i]) && profiles[i].roles!=n,negative) || return nothing
    return n
end

function pigment_extent(observations,examples)
    rows=[[v>0 ? proven : disproven for v in counts] for counts in observations]
    labels=[e.verdict for e in examples]
    bindings=[(e.sample.before_id,e.sample.event_id,relation_binding_identity(e.binding)) for e in examples]
    proof=inverse_extent(rows,labels;bindings)
    return (;proof,derived=derive_extent_columns(rows,labels,proof;bindings))
end

function paired_incidence!(signature,connectivity,program)
    colors=relation_atom!(signature,"color-"*string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN])
    edges=relation_atom!(signature,"adjacent-"*string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN])
    incidence=relation_join!(signature,edges,colors;shared=[(1,0)],output=[0,3])
    terms=map(program.columns) do column
        op=relation_operator!(signature,"SelectEqual",[incidence.sort],incidence.sort;
            layout=Dict("left"=>1,"value"=>column-1))
        Call(op,incidence.term)
    end
    combine=relation_operator!(signature,"Union",[incidence.sort,incidence.sort],incidence.sort)
    merged=(term=Call(combine,terms...),sort=incidence.sort)
    program.op=="either" && return relation_project!(signature,merged,[0])
    program.op=="exactly_one" || throw(ArgumentError("Unknown derived incidence reader"))
    domain=relation_project!(signature,colors,[0])
    count=relation_count_distinct!(signature,merged,domain;groups=[0],distinct=[1])
    one=relation_operator!(signature,"SelectEqual",[count.sort],count.sort;layout=Dict("left"=>1,"value"=>1))
    return relation_project!(signature,(term=Call(one,count.term),sort=count.sort),[0])
end

function conjoined_relation_condition!(signature,connectivity,pigments)
    clauses = [relation_condition!(signature,connectivity,pigment) for pigment in pigments]
    return reduce((left,right)->relation_join!(signature,left,right;shared=[(0,0)],output=[0]),clauses)
end

"""Close the exact count descriptions shared by the positives.

Only the seed's measured values can be in its intent. An unread row remains
possible and cannot witness either a distinction or its necessity.
"""
function count_guard_pattern(counts,positive,negative;comparisons=nothing)
    (isempty(positive) || length(negative)<2 || any(i->isnothing(counts[i]),[positive;negative])) && return nothing
    anchor=counts[first(positive)]
    incidence=Dict((i,j)=>(isnothing(row) ? unknown_truth :
        cardinality_equal(comparisons,i,j,row[j],anchor[j],"count_guard_pattern") ? proven : disproven)
        for (i,row) in enumerate(counts) for j in eachindex(anchor))
    view=relational_factors(eachindex(counts),eachindex(anchor),incidence,[positive])
    isempty(view.concepts) && return nothing
    concept=only(view.concepts)
    length(concept.intent)>1 || return nothing
    clauses=[[j for j in concept.intent if incidence[i,j]==disproven] for i in negative]
    cover=minimal_distinction_cover(clauses;sources=negative)
    cover.status==:covered && length(cover.selected)>1 || return nothing
    return (;version=1,anchor,concept,cover=merge(cover,(status=string(cover.status),)))
end

function count_conjunction!(signature,connectivity,pattern;membership,count_subject)
    clauses=[relation_condition!(signature,connectivity,j-1;neighbor_count=pattern.anchor[j],membership,count_subject)
        for j in pattern.cover.selected]
    return foldl((left,right)->relation_join!(signature,left,right;shared=[(0,0)],output=[0]),clauses)
end

"""Compose a witnessed binary edge with itself and then with a unary property.
Each join projects away its intermediate role. The new predicate can therefore
be applied to an arbitrary bound subject in another public frame.
"""
function path_condition!(signature,connectivity,pigment,depth)
    edges = relation_atom!(signature,"adjacent-" * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN])
    path = edges
    for _ in 2:depth
        path = relation_join!(signature,path,edges;shared=[(1,0)],output=[0,3])
    end
    colors = relation_atom!(signature,"color-" * string(connectivity),[BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN])
    select = relation_operator!(signature,"SelectEqual",[colors.sort],colors.sort;layout=Dict("left"=>1,"value"=>pigment))
    terminal = (;term=Call(select,colors.term),sort=colors.sort)
    return relation_join!(signature,path,terminal;shared=[(1,0)],output=[0])
end

"""Enumerate relational path definitions until a simultaneous frontier repeats.
The graph is finite. A repeated frontier has identical continuations at all
later depths. This compression affects search work only, not already created
definition IDs or evidence. Unknown role bindings leave the obligation open.
"""
function invent_path_conditions(contexts,examples,connectivity;max_depth=typemax(Int),outstanding=Ref(false))
    edges = Dict{String,Set{String}}[]
    pigments = Dict{String,Set{Int}}[]
    fronts = Set{String}[]
    for observed in contexts
        suffix = string(connectivity)
        subject = observed.subjects[connectivity]
        isnothing(subject) && return NamedTuple[]
        adjacent=closed_guard_atom(observed.context,"adjacent-"*suffix,BEFORE_ROLE_COLUMN)
        palette=closed_guard_atom(observed.context,"color-"*suffix,BEFORE_COLOR_COLUMN)
        if isnothing(adjacent) || isnothing(palette)
            outstanding[]=true
            return NamedTuple[]
        end
        graph = Dict{String,Set{String}}()
        colors = Dict{String,Set{Int}}()
        for (from,to) in keys(adjacent.rows)
            push!(get!(Set{String},graph,from),to)
        end
        for (role,color) in keys(palette.rows)
            push!(get!(Set{Int},colors,role),color)
        end
        push!(edges,graph)
        push!(pigments,colors)
        push!(fronts,Set([subject]))
    end
    # A new vector of new sets is built at every depth. Keep the old ones
    # unchanged as keys: the context order matters, the order within a
    # frontier does not. Tuple keys specialize on every combination of widths.
    visited = Set{Vector{Set{String}}}()
    result = NamedTuple[]
    depth = 0
    while true
        in!(fronts,visited) && return result
        if depth>max_depth
            outstanding[]=true
            return result
        end
        if depth > 1
            values = [Set(c for v in f for c in get(pigments[i],v,())) for (i,f) in enumerate(fronts)]
            for pigment in sort!(collect(reduce(union,values)))
                all((pigment in observed) == (row.verdict == proven) for (observed,row) in zip(values,examples)) &&
                    push!(result,(;depth,pigment))
            end
        end
        fronts = [Set{String}(v for u in f for v in get(edges[i],u,())) for (i,f) in enumerate(fronts)]
        depth += 1
    end
end

function relation_definition(program,signature,library=[];slots=["SceneBefore"])
    return relation_definition(prepare_relation_query(program,signature;slots,library))
end

function relation_definition(compiled)
    (;registry,wire,sort,slots)=compiled
    function parameterize(term)
        term["kind"] == "Slot" && return wire_parameter(term["index"])
        term["kind"] == "Call" || return term
        return wire_call(term["operator"],parameterize.(term["args"]))
    end
    body = parameterize(wire)
    return constructed_definition(registered_pattern(body),slots,sort,registry)
end

function relation_truth(program, signature, observed, connectivity; library=[],read_set=nothing,count_reads=nothing,
        caller=:certificate)
    ref = observed.subjects[connectivity]
    isnothing(ref) && return (; verdict=unknown_truth, witness=nothing)
    compiled=prepare_relation_query(program,signature;slots=["SceneBefore"],library)
    return requested_relation_truth(compiled,observed.context,ref;read_set,count_reads,caller)
end

function relation_truth(compiled,observed,connectivity;caller=:certificate)
    ref=observed.subjects[connectivity]
    isnothing(ref) && return (;verdict=unknown_truth,witness=nothing)
    return requested_relation_truth(compiled,observed.context,ref;caller)
end

function relation_guard_answer(result,ref)
    verdict = relation_member(result,(ref,))
    witness = verdict == proven ? result.rows[(ref,)] : result.completion_ref
    return (; verdict,witness)
end

function before_guard_method_wire(wire,signature,registry,definitions;atoms=nothing)
    kind=wire["kind"]
    kind in ("Param","Slot") && return true
    kind=="Call" || return false
    name=wire["operator"]
    op=get(registry,name,nothing)
    isnothing(op) && return false
    columns(sort)=sort=="SceneBefore" || startswith(sort,"rel_") &&
        all(c->last(c) in ("before","timeless"),query_columns(signature,sort))
    all(columns,[op["inputs"];op["output"]]) || return false
    if haskey(definitions,name)
        before_guard_method_wire(definitions[name]["body"],signature,registry,definitions;atoms) || return false
    else
        desc=get(op,"descriptor",Dict())
        operation=get(desc,"kind",nothing)
        operation in ("Atom","Join","Project","SelectEqual","CountDistinct","Union") || return false
        if operation=="Atom"
            layout=desc["layout"]
            layout["phase"]=="before" && (isnothing(atoms) || layout["name"] in atoms) || return false
        end
    end
    return all(arg->before_guard_method_wire(arg,signature,registry,definitions;atoms),wire["args"])
end

const GUARD_METHOD_LANGUAGE=("published-guard-methods",:guard)
const GUARD_SEARCH_HISTORY=("observed-guard-search",:guard)
const GUARD_REPAIR_COVER=Base.ScopedValues.ScopedValue(false)
const GUARD_ATTRIBUTION=Base.ScopedValues.ScopedValue(false)

function guard_transfer_credit(transfer,prior,lineage,sequence)
    return transfer["status"]=="witnessed" && !any(r->r.status=="refuted" && r.method in lineage &&
        0<r.sequence<sequence,prior)
end

function guard_search_read(q)
    reads=get(q,:relation_reads,())
    length(reads)==1 && get(q,:semantics,nothing)==:sufficient || return nothing
    r=only(reads)
    hasproperty(r,:method_origin) && r.truth=="proven" && r.port==q.port &&
        length(r.methods)==1 && r.method_origin.scope isa String || return nothing
    return r
end

"""Group competing output values by the guard and the actual input it read.
An inapplicable term makes no prediction. An unresolved one is still a rival."""
function collect_guard_attribution!(pending,q,row,groups)
    r=guard_search_read(q)
    (isnothing(r) || q.guard=="disproven") && return
    key=(q.definition_version,q.port,q.channel,q.predicate,effect_operand_digest(q),r.certificate,r.definition)
    eligible=q.guard=="proven" && q.holds===true && !isnothing(q.value) && row.observable &&
        row.independent && !isempty(q.reads) && (row.status==:refuted ||
            row.status==:supported && row.joint_status==:established) &&
        outside_confirmation_sources(groups,row.event,union(q.reads,get(r.method_origin,:ordering_reads,())))
    push!(pending,(;key,eligible,row.actual,row.status,q,row))
end

"""One measured contradiction can disprove a particular expression without
disproving the shared guard. A disagreement stays open for this entire receipt."""
function guard_attribution_verdicts(pending)
    results=Dict{Tuple,NamedTuple}()
    for r in pending
        current=(;r.status,r.actual)
        accepted=r.eligible && !isnothing(r.actual) && r.status in (:supported,:refuted) &&
            get(results,r.key,current)==current
        results[r.key]=accepted ? current : (status=:unresolved,actual=nothing)
    end
    return results
end

function settle_guard_attributions!(records,pending,sequence,groups;knowledge)
    isempty(pending) && return
    results=guard_attribution_verdicts(pending)
    # Preserve declaration order in the search history, including distinct
    # expressions reaching the same measured value through different reads.
    for r in pending
        results[r.key].status==:unresolved && continue
        observe_guard_search!(records,r.q,r.row,sequence,groups;knowledge)
    end
end

# Only a single, actually tested guard can supply a preference. A frozen query
# may still be read after retirement. It cannot reinstate its search priority.
function observe_guard_search!(records,q,row,sequence,groups;knowledge=nothing)
    r=guard_search_read(q)
    !isnothing(r) && q.holds===true && q.guard=="proven" || return
    row.status in (:supported,:refuted) || return
    reads=sort!(unique!(String[q.reads...,get(r.method_origin,:ordering_reads,())...]))
    if row.status==:supported
        origin=get(r,:method_generation,Dict())
        get(get(origin,"joint_binding",Dict()),"kind",nothing)=="recheck" && return
        transfer=get(origin,"repair_transfer",nothing)
        if !isnothing(transfer)
            language=guard_method_language(knowledge)
            isnothing(language) && return
            methods=Dict(m["id"]=>m for m in language.methods)
            haskey(methods,only(r.methods)) || return
            lineage=guard_repair_dependencies(methods[only(r.methods)],methods)
            prior=get(knowledge.access.languages,GUARD_SEARCH_HISTORY,nothing)
            guard_transfer_credit(transfer,isnothing(prior) ? () : prior.records,lineage,sequence) || return
        end
        row.independent && row.joint_status==:established && !isempty(q.reads) &&
            outside_confirmation_sources(groups,row.event,reads) || return
    end
    push!(records,(;method=only(r.methods),r.method_origin.operators,r.method_origin.scope,r.port,
        r.certificate,row.event,before=q.before_ref,query=q.query_ref,sequence,
        status=string(row.status),reads))
end

function guard_binding_support(default,sources,scope)
    # Repeats in one originating scope do not establish transfer. A
    # counterexample withdraws preference, never membership in the search.
    support=Dict{Tuple,Set{String}}()
    retired=Set{Tuple}()
    for row in sources
        key=Tuple(row.operators)
        row.status=="refuted" && push!(retired,key)
        row.status=="supported" && row.scope!=scope && push!(get!(Set{String},support,key),row.scope)
    end
    return [b in retired ? 0 : length(get(support,b,())) for b in default]
end

guard_binding_order(default,sources,scope) =
    sortperm(guard_binding_support(default,sources,scope);rev=true,alg=Base.Sort.MergeSort)

"""Infer a partial binding from independent successes and contrary applications.

An exact binding still has priority. A contrary observation sharing the current
problem cannot teach a column, but can veto a proposed generalization. Indices
refer to the frozen, ordered observations of this method on this effect port.
"""
function guard_binding_distinction(default,sources,scope,sequence,inputs;observed=sources)
    width=length(first(default))
    width>1 || return nothing
    independent(r)=r.sequence<sequence && r.scope!=scope && !isempty(r.reads) &&
        r.event ∉ inputs && r.before ∉ inputs && isdisjoint(inputs,r.reads)
    positive=findall(r->r.status=="supported" && independent(r),sources)
    length(positive)>=2 || return nothing
    anchor=sources[first(positive)]
    peer=findfirst(positive) do i
        r=sources[i]
        r.scope!=anchor.scope && r.operators!=anchor.operators && r.event!=anchor.event &&
            r.event ∉ anchor.reads && anchor.event ∉ r.reads
    end
    isnothing(peer) && return nothing
    confirmed=Set(sources[i].event for i in positive)
    negative=findall(r->r.status=="refuted" && independent(r) && r.event ∉ confirmed,sources)
    isempty(negative) && return nothing
    shared=[j for j in 1:width if all(i->sources[i].operators[j]==anchor.operators[j],positive)]
    clauses=[[j for j in shared if sources[i].operators[j]!=anchor.operators[j]] for i in negative]
    cover=minimal_distinction_cover(clauses;sources=negative)
    arguments=[anchor.operators[j] for j in cover.selected]
    agrees(bound)=all(j->bound[j]==anchor.operators[j],cover.selected)
    veto=cover.status==:covered ? findall(r->r.status=="refuted" && agrees(r.operators),sources) : Int[]
    # Even an overlapping call that cannot teach the rule prevents a binding
    # from being counted as a new application.
    known=Set(Tuple(r.operators) for r in observed)
    previous=findall(b->b in known,default)
    matches=cover.status==:covered && isempty(veto) ? findall(b->b ∉ known && agrees(b),default) : Int[]
    return (;positive,witnesses=[first(positive),positive[peer]],arguments,previous,
        cover=merge(cover,(status=string(cover.status),)),veto,matches)
end

# Carry the ordering evidence into the next search observation, separately from
# the predicate's own proof. A further transfer cannot reuse its ancestors as
# independent evidence, even when the arrived program has been renamed.
function guard_ordering_reads(generation,order)
    search=get(generation,"search",nothing)
    (isnothing(search) || search["version"]<3) && return String[]
    field(row,key)=row isa NamedTuple ? getproperty(row,key) : row[string(key)]
    for schedule in search["schedules"]
        isempty(field(schedule,:advanced)) && continue
        order in field(schedule,:attempted) || continue
        reads=String[]
        for source in field(schedule,:sources)
            push!(reads,field(source,:event),field(source,:before))
            append!(reads,field(source,:reads))
        end
        return sort!(unique!(reads))
    end
    return String[]
end

"""Replay the identical, fully evaluated binding block in its original order.
Count each new program once. No value is inferred for a skipped binding, a
previously available expression or a block interrupted by a failed evaluation."""
function guard_search_comparison(schedule,proposals)
    length(schedule.order)==length(schedule.attempted) || return nothing
    programs=Dict{Int,Tuple{String,String}}()
    for (index,attempt) in zip(schedule.order,schedule.attempted)
        attempt==0 && continue
        row=proposals[attempt]
        row["first"]<schedule.start && continue
        origin=proposals[row["first"]]
        origin["kind"]=="first_generation" && origin["outcome"] in ("supported","counterexample","unknown") ||
            return nothing
        programs[index]=(origin["program"],origin["outcome"])
    end
    function replay(order)
        seen=Set{String}()
        for index in order
            haskey(programs,index) || continue
            key,outcome=programs[index]
            key in seen && continue
            push!(seen,key)
            outcome=="supported" && return (;program=key,index,evaluations=length(seen))
        end
        return nothing
    end
    original=replay(eachindex(schedule.default))
    applied=replay(schedule.order)
    delta=isnothing(original) ? nothing : original.evaluations-applied.evaluations
    result=(;original,applied,delta,evaluated=length(Set(first(v) for v in values(programs))))
    hasproperty(schedule,:exact_order) || return result
    exact=replay(schedule.exact_order)
    transfer_delta=isnothing(exact) ? nothing : exact.evaluations-applied.evaluations
    return (;result...,exact,transfer_delta)
end

function order_guard_bindings!(generation,method,bindings,examples;joint=false)
    # New joint bindings already follow the product order. Only reorder the
    # fresh part, keeping the previous frontier independent of today's labels.
    default=joint ? collect(bindings) : sort!(collect(bindings))
    history=generation.history
    (isnothing(history) || length(default)<2 || !(generation.scope isa String)) && return default
    domain=joint ? Set(bindings) : bindings
    multiple=length(first(default))>1
    inputs=Set(ref for e in examples for ref in (e.sample.before_id,e.sample.event_id))
    sources=filter(history.records) do r
        r.method==method && r.port==generation.port && (multiple || Tuple(r.operators) in domain) &&
            0<r.sequence<=history.sequence &&
            (r.status=="refuted" || r.sequence<history.sequence && r.scope!=generation.scope &&
                r.event ∉ inputs && r.before ∉ inputs && isdisjoint(inputs,r.reads))
    end
    isempty(sources) && return default
    sort!(sources;by=r->(r.sequence,r.query))
    exact_order=guard_binding_order(default,sources,generation.scope)
    observed=(r for r in history.records if r.method==method && r.port==generation.port &&
        0<r.sequence<=history.sequence)
    distinction=guard_binding_distinction(default,sources,generation.scope,history.sequence,inputs;observed)
    order=exact_order
    if !isnothing(distinction) && !isempty(distinction.matches)
        preferred=BitSet(distinction.matches)
        support=guard_binding_support(default,sources,generation.scope)
        order=sort(exact_order;by=i->support[i]>0 ? 0 : i in preferred ? 1 : 2,alg=Base.Sort.MergeSort)
    end
    schedule=(;method,default,order,advanced=[i for (j,i) in enumerate(order) if i>j],
        sources,cutoff=history.cutoff,sequence=history.sequence,start=length(generation.proposals)+1,
        attempted=Int[],exact_order,distinction)
    push!(generation.schedules,joint ? merge(schedule,(joint=true,)) : schedule)
    return default[order]
end

function guard_method_language(knowledge)
    isnothing(knowledge) && return nothing
    return get(knowledge.access.languages,GUARD_METHOD_LANGUAGE,nothing)
end

function refresh_guard_methods!(knowledge,library)
    isnothing(knowledge) && return
    prior=guard_method_language(knowledge)
    !isnothing(prior) && prior.publication==library.ref && return
    methods=filter(m->startswith(m["header"],"guard_"),library.methods)
    if isempty(methods)
        delete!(knowledge.access.languages,GUARD_METHOD_LANGUAGE)
        return
    end
    sig=library.signature
    entries=library.snapshot.entries
    registry,defs=registry_from(sig,entries)
    roots=[wire_call(id,[]) for (id,def) in defs if def["parameter_sorts"]==["SceneBefore"] &&
        startswith(def["result_sort"],"rel_") && query_columns(sig,def["result_sort"])==[BEFORE_ROLE_COLUMN] &&
        before_guard_method_wire(def["body"],sig,registry,defs)]
    vocabulary=construction_vocabulary(sig,entries,roots)
    knowledge.access.languages[GUARD_METHOD_LANGUAGE]=(;publication=library.ref,methods,vocabulary...)
    return nothing
end

function eligible_guard_methods(language,examples)
    guards=NamedTuple[]
    isnothing(language) && return guards
    any(e->e.verdict==proven,examples) && any(e->e.verdict==disproven,examples) || return guards
    domains=[e.binding isa CountRelationBinding ? e.binding.instance : nothing for e in examples]
    allequal(domains) || return guards
    result=query_sort!(Dict("sorts"=>Any[]),[BEFORE_ROLE_COLUMN])
    sources=[(;event=e.sample.event_id,before=e.sample.before_id) for e in examples]
    for connectivity in (4,8)
        header=guard_method_header(["SceneBefore"],result,first(domains),connectivity)
        active=filter(m->m["header"]==header && construction_method_independent(m,"",sources),language.methods)
        isempty(active) || push!(guards,(;connectivity,header,active))
    end
    return guards
end

"""Collect the repair rules the proposed term actually expands through."""
function guard_repair_dependencies(method,methods)
    relevant=Dict{String,Bool}()
    function visit(id)
        haskey(relevant,id) && return relevant[id]
        current=methods[id]
        depends=haskey(current,"repair")
        for parent in construction_method_calls(current["body"])
            depends |= visit(parent)
        end
        return relevant[id]=depends
    end
    visit(method["id"])
    return sort!([id for (id,depends) in relevant if depends])
end

function independent_guard_repair(ids,methods,scope,port)
    return scope isa String && all(id->!haskey(methods[id],"repair") || all(s->s["port"]==port && s["scope"]!=scope,
        methods[id]["repair"]["sources"]),ids)
end

# Stop proposing a refuted procedure and every method that depends on it.
# Existing definitions and the original comparisons stay in the immutable library.
function applicable_guard_repairs(groups,language,scope,port,history)
    isempty(groups) && return groups,nothing
    methods=Dict(m["id"]=>m for m in language.methods)
    lineage=Dict{String,Vector{String}}()
    for group in groups, method in group.active
        ids=guard_repair_dependencies(method,methods)
        isempty(ids) || (lineage[method["id"]]=ids)
    end
    isempty(lineage) && return groups,nothing
    cutoff,sequence=isnothing(history) ? (nothing,0) : (history.cutoff,history.sequence)
    failures=isnothing(history) ? NamedTuple[] : filter(history.records) do r
        haskey(lineage,r.method) && r.status=="refuted" && 0<r.sequence<=sequence
    end
    sort!(failures;by=r->(r.sequence,r.query))
    retired=Set(r.method for r in failures)
    permitted=NamedTuple[]
    for group in groups
        active=filter(group.active) do method
            id=method["id"]
            !haskey(lineage,id) || (id ∉ retired && isdisjoint(lineage[id],retired) &&
                independent_guard_repair(lineage[id],methods,scope,port))
        end
        isempty(active) || push!(permitted,merge(group,(;active)))
    end
    policy=(;version=1,cutoff,sequence,lineage,failures)
    return permitted,policy
end

function shortest_guard_method_trace(wire,available,methods,registry,result)
    wire["kind"]=="Call" || return wire
    args=wire["args"]
    children=[shortest_guard_method_trace(child,available,methods,registry,result) for child in args]
    best=all(a===b for (a,b) in zip(children,args)) ? wire : wire_call(wire["operator"],children)
    registry[wire["operator"]]["output"]==result || return best
    cost=nothing
    for (;method,options) in available
        bound=match_construction_method(method,wire,methods,options)
        isnothing(bound) && continue
        trace=construction_method_call(method["id"],bound)
        size=ncodeunits(canonical_bytes(trace))
        isnothing(cost) && (cost=ncodeunits(canonical_bytes(best)))
        if size<cost
            best=trace
            cost=size
        end
    end
    return best
end

# Only proposals in one frozen port fit are comparable. A later spelling may
# share that evaluation but can never replace the first producer.
function guard_generation(groups,scope,port;history=nothing,repairs=nothing,meter=nothing)
    isempty(groups) && isnothing(repairs) && return nothing
    available=sort!(unique(String[m["id"] for g in groups for m in g.active]))
    return (;scope,port,available,history,repairs,meter,schedules=NamedTuple[],joints=NamedTuple[],
        proposals=Dict{String,Any}[],first=Dict{String,Int}())
end

# These monotonic offsets describe one execution only. Never attach them to
# guard_generation_record, an expression, a continuation or a certificate.
guard_cost_meter() = (;origin=time_ns(),evaluations=NamedTuple[],maintenance=NamedTuple[])
guard_clock(meter) = isnothing(meter) ? 0 : Int(time_ns()-meter.origin)

function guard_maintenance!(generation,phase,start_ns;method=nothing,joint=false)
    meter=generation.meter
    isnothing(meter) && return
    push!(meter.maintenance,(;phase,method,joint,after=length(generation.proposals),start_ns,stop_ns=guard_clock(meter)))
end

function guard_evaluation!(generation,proposal,start_ns)
    meter=generation.meter
    isnothing(meter) && return
    push!(meter.evaluations,(;order=proposal["order"],start_ns,stop_ns=guard_clock(meter)))
end

function guard_cost_summary(record,meter)
    proposals=record["proposals"]
    expense(rows)=sum(r->r.stop_ns-r.start_ns,rows;init=0)
    function first_hit(rows,start_ns)
        for (n,r) in enumerate(rows)
            p=proposals[r.order]
            p["outcome"]=="supported" || continue
            maintenance_ns=expense(x for x in meter.maintenance if start_ns<=x.start_ns && x.stop_ns<=r.stop_ns)
            return (;r.order,program=p["program"],evaluations=n,elapsed_ns=r.stop_ns-start_ns,maintenance_ns)
        end
        return nothing
    end
    blocks=map(record["search"]["schedules"]) do s
        joint=get(s,:joint,false)
        start=only(x.start_ns for x in meter.maintenance if x.phase=="ordering" && x.method==s.method && x.joint==joint)
        attempts=Set(s.attempted)
        rows=filter(r->r.order in attempts,meter.evaluations)
        (;method=s.method,joint,evaluations=length(rows),first=first_hit(rows,start))
    end
    return (;evaluations=length(meter.evaluations),evaluation_ns=expense(meter.evaluations),
        maintenance_ns=expense(meter.maintenance),first=first_hit(meter.evaluations,0),blocks)
end

function propose_guard!(generation,program,connectivity,kind;trace=nothing,generator=nothing,parents=Int[],joint_binding=nothing)
    isnothing(generation) && return nothing
    order=length(generation.proposals)+1
    origin=get!(generation.first,program,order)
    proposal=Dict{String,Any}("program"=>content_hash(program),"connectivity"=>connectivity,
        "kind"=>kind,"first"=>origin,"order"=>order)
    isnothing(generator) || (proposal["generator"]=generator)
    isnothing(trace) || (proposal["trace"]=trace)
    isnothing(joint_binding) || (proposal["joint_binding"]=joint_binding)
    isempty(parents) || (proposal["parents"]=parents)
    push!(generation.proposals,proposal)
    return proposal
end

function guard_generation_record(generation)
    schedules=[merge(s,(;support=guard_binding_support(s.default,s.sources,generation.scope),
        comparison=guard_search_comparison(s,generation.proposals))) for s in generation.schedules]
    result=Dict{String,Any}("version"=>1,"scope"=>generation.scope,"port"=>generation.port,
        "available"=>generation.available,"proposals"=>generation.proposals,
        "search"=>Dict("version"=>3,"schedules"=>schedules))
    isnothing(generation.repairs) || (result["repairs"]=generation.repairs)
    isempty(generation.joints) || (result["joint_bindings"]=Dict("version"=>2,"blocks"=>generation.joints))
    return result
end

function finish_guard_generation!(generation)
    started=guard_clock(generation.meter)
    result=guard_generation_record(generation)
    guard_maintenance!(generation,"trace",started)
    return result
end

function record_guard_cost!(generation,record,examples,certificate)
    meter=generation.meter
    isnothing(meter) && return
    elapsed_ns=last(meter.maintenance).stop_ns
    operation=isnothing(certificate) ? "unpublished" : "search_cost"
    # A fit can be rejected by its caller after successful generation. Retain
    # that execution without claiming publication, adoption or transfer credit.
    record_operation!("guard_generation",operation,1;required=true,reference=Ref{String}()) do
        (;generation=record,certificate,
          comparisons=[(;event_ref=e.sample.event_id,before_ref=e.sample.before_id,verdict=string(e.verdict)) for e in examples],
          cost=(;version=1,elapsed_ns,meter.evaluations,meter.maintenance,summary=guard_cost_summary(record,meter)))
    end
end

function record_unpublished_guard!(generation,examples)
    isnothing(generation) && return
    record_guard_cost!(generation,finish_guard_generation!(generation),examples,nothing)
end

function guard_application(proposal,port,trace,reads)
    source=Dict("version"=>1,"kind"=>proposal["kind"],"order"=>proposal["order"],"first"=>proposal["first"])
    haskey(proposal,"repair_transfer") && (source["repair_transfer"]=proposal["repair_transfer"])
    haskey(proposal,"joint_binding") && (source["joint_binding"]=proposal["joint_binding"])
    return Dict("port"=>port,"term"=>trace,"reads"=>reads,"generation"=>source)
end

function judge_guard!(evaluate,generation,proposal,examples,labelled)
    isnothing(proposal) && return evaluate()
    started=guard_clock(generation.meter)
    judged=try
        evaluate()
    catch err
        proposal["outcome"]="evaluation_error"
        proposal["error_type"]=string(typeof(err))
        guard_evaluation!(generation,proposal,started)
        record_unpublished_guard!(generation,examples)
        rethrow()
    end
    # A known contrary reading refutes this candidate even when another
    # binding is unreadable. Keep both witnesses when both occurred.
    unknown=findfirst(i->judged[i].verdict==unknown_truth,labelled)
    contrary=findfirst(i->judged[i].verdict!=unknown_truth && judged[i].verdict!=examples[i].verdict,labelled)
    for (reason,index) in (("unknown",unknown),("counterexample",contrary))
        isnothing(index) && continue
        i=labelled[index]
        proposal[reason]=Dict("index"=>i,"observed"=>string(judged[i].verdict),"witness"=>judged[i].witness)
    end
    proposal["outcome"]=!isnothing(contrary) ? "counterexample" : !isnothing(unknown) ? "unknown" : "supported"
    guard_evaluation!(generation,proposal,started)
    return judged
end

"""Grow the ordinal prefix beyond the original one-parameter substitutions.

The first parameter moves fastest, as in the previous product order. A digit
per port avoids constructing the product or overflowing its cardinality. Only
the position is durable. Refit every exposed binding on the current evidence.
"""
function guard_joint_prefix(options,singles,previous,work)
    previous>=0 && work>0 && !isempty(options) && all(!isempty,options) ||
        error("Invalid joint guard binding domain")
    digits=ones(Int,length(options))
    bindings=Tuple[]
    while true
        bound=Tuple(options[i][digits[i]] for i in eachindex(options))
        if bound ∉ singles
            length(bindings)-previous>=work && return (;bindings,exhausted=false)
            push!(bindings,bound)
        end
        i=findfirst(k->digits[k]<length(options[k]),eachindex(options))
        isnothing(i) && break
        digits[i]+=1
        fill!(@view(digits[1:i-1]),1)
    end
    length(bindings)>=previous || error("Joint guard frontier no longer matches the operator domain")
    return (;bindings,exhausted=true)
end

function guard_joint_identity(scope,port,method,bindings,options)
    return semantic_hash(["guard-joint-v1",scope,port,method,bindings,options])
end

function guard_method_terms!(candidates,clauses,generated_by,signature,library,language,contexts,examples,port,groups,generation;
                             index=nothing,joint_work=nothing)
    isempty(groups) && return library
    labelled=findall(e->e.verdict!=unknown_truth,examples)
    result=query_sort!(signature,[BEFORE_ROLE_COLUMN])
    methods=Dict(m["id"]=>m for m in language.methods)
    referenced=Set{String}()
    used=copy(library)
    merge_semantic_signature!(signature,language.signature)
    vocabulary=unique(e->e["stable_id"],[library;language.library])
    registry,definitions=registry_from(signature,vocabulary)
    positions=Dict(c.term=>i for (i,c) in enumerate(candidates))
    for (;connectivity,header,active) in groups
        needed_ports=Set((Tuple(p["inputs"]),p["output"]) for m in active for p in m["parameters"])
        atoms=intersect((Set(name for name in keys(ctx.context.atoms) if endswith(name,"-"*string(connectivity)))
            for ctx in contexts)...)
        by_ports=Dict{Tuple,Vector{String}}()
        for name in sort!(collect(keys(registry)))
            op=registry[name]
            ports=(Tuple(op["inputs"]),op["output"])
            ports in needed_ports || continue
            args=wire_parameter.(0:length(op["inputs"])-1)
            before_guard_method_wire(wire_call(name,args),signature,registry,definitions;atoms) || continue
            push!(get!(Vector{String},by_ports,ports),name)
        end
        available=NamedTuple[]
        for method in active
            options=[get(by_ports,(Tuple(p["inputs"]),p["output"]),String[]) for p in method["parameters"]]
            any(isempty,options) && continue
            push!(available,(;method,options))
        end
        isempty(available) && continue
        for (i,candidate) in enumerate(candidates)
            candidate.connectivity==connectivity || continue
            body=candidate.entry["definition"]["body"]
            trace=shortest_guard_method_trace(body,available,methods,registry,result)
            trace===body && continue
            expanded=expand_construction_calls(trace,methods,registry,header)
            expanded==body || error("Guard method changed the original observed query")
            before_guard_method_wire(expanded,signature,registry,definitions;atoms) || continue
            reads=sort!(unique!([read for id in construction_method_calls(trace) for read in methods[id]["reads"]]))
            proposal=propose_guard!(generation,candidate.term,connectivity,"definition_compression";trace)
            proposal["outcome"]="reused"
            use=guard_application(proposal,port,trace,reads)
            candidates[i]=merge(candidate,(;method_use=use))
            push!(generated_by[candidate.term],"typed_construction_method")
        end
        for (;method,options) in available
            bindings=Set{Tuple}()
            for source in method["bindings"], i in eachindex(source), name in options[i]
                bound=copy(source)
                bound[i]=name
                all(v->v[1] in v[2],zip(bound,options)) && push!(bindings,Tuple(bound))
            end
            function apply_binding(bound,joint_binding)
                trace=construction_method_call(method["id"],collect(bound))
                wire=expand_construction_calls(trace,methods,registry,header)
                program=wire_text(instantiate_wire(wire,[wire_slot(0)]))
                before_guard_method_wire(wire,signature,registry,definitions;atoms) || return false
                if haskey(generated_by,program)
                    proposal=propose_guard!(generation,program,connectivity,"equivalent_source";trace,joint_binding)
                    proposal["outcome"]="reused"
                    position=get(positions,program,nothing)
                    if !isnothing(position) && !hasproperty(candidates[position],:method_use)
                        # The executed method constructed exactly the proved expression.
                        # Keep its original witness and include the callable used to produce it.
                        use=guard_application(proposal,port,trace,method["reads"])
                        candidates[position]=merge(candidates[position],(;method_use=use))
                        push!(generated_by[program],"typed_construction_method")
                    end
                    return !isnothing(position)
                end
                proposal=propose_guard!(generation,program,connectivity,"first_generation";trace,joint_binding)
                generated_by[program]=Set(["typed_construction_method"])
                judged=judge_guard!(generation,proposal,examples,labelled) do
                    [relation_truth(program,signature,ctx,connectivity;library=vocabulary) for ctx in contexts]
                end
                if haskey(method,"repair") && proposal["outcome"]=="supported"
                    proposal["repair_transfer"]=guard_repair_transfer(wire,signature,vocabulary,connectivity,contexts,examples;
                        width=guard_repair_width(method))
                end
                use=guard_application(proposal,port,trace,method["reads"])
                entry=relation_definition(program,signature,vocabulary)
                if !all(i->judged[i].verdict==examples[i].verdict,labelled)
                    if all(i->judged[i].verdict==proven || examples[i].verdict!=proven,labelled)
                        parents=entry["definition"]["dependencies"]
                        query=(term=registered_pattern(instantiate_wire(wire,[wire_slot(0)])),sort=result)
                        push!(clauses,(;query,answers=getproperty.(judged,:verdict),connectivity,
                            library=dependency_entries(vocabulary,parents),method_use=use,operand=nothing))
                    end
                    return false
                end
                union!(referenced,entry["definition"]["dependencies"])
                push!(candidates,(;term=program,entry,connectivity,judged,neighbor_count=nothing,
                    depth=1,membership=false,method_use=use))
                positions[program]=length(candidates)
                return true
            end
            prior_schedules=length(generation.schedules)
            started=guard_clock(generation.meter)
            ordered=order_guard_bindings!(generation,method["id"],bindings,examples)
            guard_maintenance!(generation,"ordering",started;method=method["id"])
            schedule=length(generation.schedules)==prior_schedules ? nothing : last(generation.schedules)
            single_start=length(generation.proposals)+1
            single_attempted=isnothing(schedule) ? Int[] : schedule.attempted
            function attempt!(attempted,bound,joint_binding=nothing,extra=nothing)
                prior=length(generation.proposals)
                push!(attempted,prior+1)
                isnothing(extra) || push!(extra,prior+1)
                apply_binding(bound,joint_binding)
                if length(generation.proposals)==prior
                    attempted[end]=0
                    isnothing(extra) || (extra[end]=0)
                end
            end
            for bound in ordered
                attempt!(single_attempted,bound)
            end
            length(options)>1 || continue
            id=method["id"]
            started=guard_clock(generation.meter)
            identity=guard_joint_identity(generation.scope,port,id,method["bindings"],options)
            previous=if isnothing(index)
                0
            else
                lock(index.orders.lock) do
                    key,position=get(index.guard_bindings,id,("",0))
                    key==identity ? position : 0
                end
            end
            work=something(joint_work,max(1,length(bindings)))
            frontier=guard_joint_prefix(options,bindings,previous,work)
            guard_maintenance!(generation,"frontier",started;method=id,joint=true)
            isempty(frontier.bindings) && continue
            attempted=Int[]
            push!(generation.joints,(;method=id,identity,options,sources=method["bindings"],previous,work,
                single_start,single_attempted,start=length(generation.proposals)+1,attempted,
                position=length(frontier.bindings),frontier.exhausted))
            for i in 1:previous
                attempt!(attempted,frontier.bindings[i],Dict("kind"=>"recheck","position"=>i))
            end
            fresh=@view frontier.bindings[previous+1:end]
            positions_in_product=Dict(b=>i+previous for (i,b) in enumerate(fresh))
            first_schedule=length(generation.schedules)
            started=guard_clock(generation.meter)
            newly_ordered=order_guard_bindings!(generation,id,fresh,examples;joint=true)
            guard_maintenance!(generation,"ordering",started;method=id,joint=true)
            extra=first_schedule==length(generation.schedules) ? nothing : last(generation.schedules).attempted
            for bound in newly_ordered
                info=Dict("kind"=>"new","position"=>positions_in_product[bound])
                attempt!(attempted,bound,info,extra)
            end
            if !isnothing(index)
                started=guard_clock(generation.meter)
                lock(index.orders.lock) do
                    key,position=get(index.guard_bindings,id,("",0))
                    index.guard_bindings[id]=(identity,max(key==identity ? position : 0,length(frontier.bindings)))
                end
                guard_maintenance!(generation,"checkpoint",started;method=id,joint=true)
            end
        end
    end
    append!(used,dependency_entries(vocabulary,referenced))
    return unique(e->e["stable_id"],used)
end

# The same ordered program can be proved by different interventions. Share
# its evaluation, but defer the choice of proof until both arms are known.
function guard_parent_certificate(operand,methods)
    all(isnothing,methods) && return operand.certificate
    for source in get(operand,:origins,(operand,))
        reads=get(source,:reads,())
        isempty(reads) && continue
        all(use->isnothing(use) || (!isempty(use["reads"]) && isdisjoint(reads,use["reads"])),methods) &&
            return source.certificate
    end
    return nothing
end

# Only a currently used relation with a published callable body supplies a
# construction operand. Its earlier verdicts never label the new examples.
function published_guard_operands(knowledge)
    result = NamedTuple[]
    isnothing(knowledge) && return result
    sources = Dict{Tuple,Vector{NamedTuple}}()
    for (certificate,p) in sort!(collect(current_relation_predicates(knowledge));by=first)
        domain = get(p.certificate,"count_domain",nothing)
        reads = nothing
        for (program,record) in zip(p.programs,p.certificate["candidates"])
            haskey(record,"entry") || continue
            # A focus-only table cannot be reused as a relation on every
            # role of a different operand, particularly across the border.
            haskey(record,"entry_direction") && continue
            original = record["entry"]
            ref = original["stable_id"]
            if haskey(knowledge.definition_depths,ref)
                available = unique(e->e["stable_id"],[p.library;[original]])
            else
                # The worker can have folded the entire guard to a different
                # stable ID. An inner call alone does not identify this guard.
                tokens = stitch_tokens(program)
                length(tokens)==4 && tokens[1]=="(" && tokens[3]==wire_text(wire_slot(0)) &&
                    tokens[4]==")" && tokens[2] in p.macro_refs || continue
                ref = tokens[2]
                available = p.library
            end
            key = (ref,record["connectivity"],domain)
            if isnothing(reads)
                reads=unique([r[k] for r in p.certificate["comparison"] for k in ("event_ref","before_ref")])
            end
            if haskey(sources,key)
                origins=sources[key]
                last(origins).certificate==certificate || push!(origins,(;certificate,reads))
                continue
            end
            entries = dependency_entries(available,[ref])
            def = only(e["definition"] for e in entries if e["stable_id"]==ref)
            def["parameter_sorts"]==["SceneBefore"] || continue
            query_columns(p.signature,def["result_sort"])==[BEFORE_ROLE_COLUMN] || continue
            origins=sources[key]=NamedTuple[(;certificate,reads)]
            push!(result,(;ref,connectivity=key[2],domain,certificate,entries,signature=p.signature,reads,origins,
                sort=def["result_sort"]))
        end
    end
    return result
end

function guard_join_omissions(left,right,negative)
    # Dropping each arm has to restore a verified false positive. An unknown
    # member cannot supply the contrary reading for either deletion.
    function witness(a,b)
        i=findfirst(k->a[k]==disproven && b[k]==proven,negative)
        return isnothing(i) ? nothing : negative[i]
    end
    a,b=witness(left,right),witness(right,left)
    return isnothing(a) || isnothing(b) ? nothing : [a,b]
end

function guard_transfer_witnesses(left,right,negative,origin)
    local_pair=guard_join_omissions(left,right,eachindex(negative))
    pair=isnothing(local_pair) ? nothing : negative[local_pair]
    if !isnothing(pair) && !allunique(origin(i) for i in pair)
        pair=nothing
    end
    return Dict("version"=>1,"status"=>isnothing(pair) ? "unproven" : "witnessed","omissions"=>pair)
end

"""Find a minimal repair while retaining a private counterexample for the
failed parent itself. A colour can constrain the call only if it was read on
the whole labelled domain. Single-colour repairs stay in the original lane."""
function guard_repair_cover(primary,counts,positive,negative,origin=identity)
    isempty(positive) && return nothing
    length(negative)>=3 || return nothing
    all(i->primary[i]==proven,positive) || return nothing
    all(i->primary[i] in (proven,disproven),negative) || return nothing
    all(i->!isnothing(counts[i]),Iterators.flatten((positive,negative))) || return nothing
    missed=[i for i in negative if primary[i]==proven]
    length(missed)>=2 || return nothing
    columns=[c for c in 0:15 if all(i->counts[i][c+1]>0,positive) &&
        any(i->iszero(counts[i][c+1]),missed)]
    length(columns)>=2 || return nothing
    for omit_parent in negative
        primary[omit_parent]==disproven || continue
        available=filter(c->counts[omit_parent][c+1]>0,columns)
        length(available)>=2 || continue
        any(c->all(i->iszero(counts[i][c+1]),missed),available) && continue
        clauses=[[j for (j,c) in pairs(available) if iszero(counts[i][c+1])] for i in missed]
        cover=minimal_distinction_cover(clauses;sources=missed)
        cover.status==:covered && length(cover.selected)>=2 || continue
        # Preserve the first root deletion observed by the old two-arm verifier.
        selected=available[cover.selected]
        first_parent=findfirst(i->primary[i]==disproven && all(c->counts[i][c+1]>0,selected),negative)
        negative[first_parent]==omit_parent || continue
        origin(omit_parent)!=origin(first(missed)) &&
            allunique(origin(i) for i in [omit_parent;getproperty.(cover.deletion,:source)]) || continue
        return (;version=1,columns=available,negative=missed,omit_parent,cover=merge(cover,(status="covered",)))
    end
    return nothing
end

function repair_condition_query!(signature,connectivity,pigments)
    terms=(relation_condition!(signature,connectivity,c) for c in pigments)
    return foldl((left,right)->relation_join!(signature,left,right;shared=[(0,0)],output=[0]),terms)
end

function guard_repair_clause!(signature,connectivity,left,counts,positive,negative,examples)
    use=get(left,:method_use,nothing)
    isnothing(use) && return nothing
    parent=use["generation"]
    parent["kind"]=="first_generation" && parent["order"]==parent["first"] || return nothing
    proof=guard_repair_cover(left.answers,counts,positive,negative,i->examples[i].sample.event_id)
    isnothing(proof) && return nothing
    pigments=proof.columns[proof.cover.selected]
    query=repair_condition_query!(signature,connectivity,pigments)
    answers=[isnothing(row) ? unknown_truth : all(c->row[c+1]>0,pigments) ? proven : disproven for row in counts]
    return (;query,answers,operand=nothing,repair_cover=proof)
end

"""Replay the parent and every added condition separately at the transfer site.
Neither the old deletion rows nor an unobserved operand can serve as evidence."""
function guard_condition_omissions(answers,negative,origin)
    length(answers)>=3 && length(negative)>=length(answers) || return nothing
    witnesses=Int[]
    for j in eachindex(answers)
        row=findfirst(eachindex(negative)) do i
            answers[j][i]==disproven && all(k->k==j || answers[k][i]==proven,eachindex(answers))
        end
        isnothing(row) && return nothing
        push!(witnesses,negative[row])
    end
    return allunique(origin(i) for i in witnesses) ? witnesses : nothing
end

function guard_condition_transfer(root,columns,negative,origin)
    witnesses=guard_condition_omissions(columns,negative,origin)
    status=isnothing(witnesses) || isnothing(root["omissions"]) ? "unproven" : "witnessed"
    return Dict{String,Any}("version"=>2,"status"=>status,"omissions"=>root["omissions"],
        "condition_omissions"=>witnesses)
end

function guard_repair_transfer(wire,signature,library,connectivity,contexts,examples;width=0)
    negative=findall(e->e.verdict==disproven,examples)
    function read_arm(arg)
        program=wire_text(instantiate_wire(arg,[wire_slot(0)]))
        [relation_truth(program,signature,contexts[i],connectivity;library,caller=:repair_transfer).verdict for i in negative]
    end
    answers=map(read_arm,wire["args"])
    origin(i)=examples[i].sample.event_id
    root=guard_transfer_witnesses(answers...,negative,origin)
    iszero(width) && return root
    # Only the outer conjunctions of the right branch belong to this
    # procedure. Never flatten a join inside a parent or a learned leaf.
    right=wire["args"][2]
    leaves=Any[]
    for _ in 2:width
        right["kind"]=="Call" && right["operator"]==wire["operator"] && length(right["args"])==2 ||
            error("Guard repair changed its condition join")
        push!(leaves,right["args"][2])
        right=right["args"][1]
    end
    push!(leaves,right)
    columns=[answers[1],map(read_arm,reverse!(leaves))...]
    return guard_condition_transfer(root,columns,negative,origin)
end

function compose_guard_conditions!(candidates,generated_by,signature,operands,contexts,examples,port;
        method_clauses=(),generation=nothing,deferred_joins=nothing)
    positive = findall(e->e.verdict==proven,examples)
    negative = findall(e->e.verdict==disproven,examples)
    domain = first(examples).binding isa CountRelationBinding ? first(examples).binding.instance : nothing
    library = Dict{String,Any}[]
    length(negative)>=2 && !isempty(positive) || return library
    useful(answers) = all(i->answers[i]==proven,positive) && any(i->answers[i]==proven,negative) &&
        any(i->answers[i]==disproven,negative)
    for connectivity in (4,8)
        clauses = NamedTuple[]
        for operand in operands
            operand.domain==domain && operand.connectivity==connectivity || continue
            query = (;term=Call(operand.ref,Slot(0)),operand.sort)
            program=render_term(query.term)
            answers=map(contexts) do ctx
                with_guard_operand(deferred_joins,ctx.context) do
                    relation_truth(program,operand.signature,ctx,connectivity;
                        library=operand.entries,caller=:operand_screen).verdict
                end
            end
            useful(answers) || continue
            push!(clauses,(;query,answers,operand))
        end
        append!(clauses,(clause for clause in method_clauses if clause.connectivity==connectivity && useful(clause.answers)))
        published = length(clauses)
        iszero(published) && continue
        counts = [observed_neighbor_counts(ctx,connectivity) for ctx in contexts]
        for c in 0:15
            answers = [isnothing(row) ? unknown_truth : row[c+1]>0 ? proven : disproven for row in counts]
            useful(answers) || continue
            query = relation_condition!(signature,connectivity,c)
            push!(clauses,(;query,answers,operand=nothing))
        end
        ordinary=((i,j) for i in 1:published for j in i+1:length(clauses))
        extra=GUARD_REPAIR_COVER[] ? ((i,0) for i in 1:published if hasproperty(clauses[i],:method_use)) : ()
        for (i,j) in Iterators.flatten((ordinary,extra))
            left=clauses[i]
            right=iszero(j) ? guard_repair_clause!(signature,connectivity,left,counts,positive,negative,examples) : clauses[j]
            isnothing(right) && continue
            all(k->left.answers[k]==disproven || right.answers[k]==disproven,negative) || continue
            parents = filter(!isnothing,[left.operand,right.operand])
            methods=[get(clause,:method_use,nothing) for clause in (left,right)]
            certificates=[guard_parent_certificate(p,methods) for p in parents]
            any(isnothing,certificates) && continue
            for parent in parents
                merge_semantic_signature!(signature,parent.signature)
            end
            entries=Dict{String,Any}[e for p in parents for e in p.entries]
            append!(entries,get(left,:library,()))
            append!(entries,get(right,:library,()))
            unique!(e->e["stable_id"],entries)
            query = relation_join!(signature,left.query,right.query;shared=[(0,0)],output=[0])
            term = render_term(query.term)
            haskey(generated_by,term) && continue
            method_parents=Int[use["generation"]["order"] for use in methods if !isnothing(use)]
            generated_by[term]=Set([isempty(method_parents) ? "published_relation_join" : "typed_construction_method"])
            proposal=propose_guard!(generation,term,connectivity,
                isempty(method_parents) ? "published_relation_join" : "method_composition";parents=method_parents)
            iszero(j) && (proposal["repair_cover"]=right.repair_cover)
            judged=judge_guard!(generation,proposal,examples,[positive;negative]) do
                [relation_truth(term,signature,ctx,connectivity;library=entries) for ctx in contexts]
            end
            all(k->judged[k].verdict==examples[k].verdict,[positive;negative]) || continue
            entry = relation_definition(term,signature,entries)
            composition = Dict("port"=>port,"definitions"=>[p.ref for p in parents],
                "certificates"=>certificates,
                "operands"=>[render_term(x.query.term) for x in (left,right)],
                "comparisons"=>[(;event=e.sample.event_id,before=e.sample.before_id,left=string(left.answers[k]),
                    right=string(right.answers[k])) for (k,e) in enumerate(examples)])
            candidate=(;term,entry,connectivity,pigment=nothing,judged,neighbor_count=nothing,depth=1,membership=false)
            if !isempty(parents)
                candidate=merge(candidate,(;composition))
            end
            if any(!isnothing,methods)
                wire=entry["definition"]["body"]
                args=[isnothing(use) ? wire["args"][i] : use["term"] for (i,use) in enumerate(methods)]
                trace=wire_call(wire["operator"],args)
                reads=sort!(unique!([ref for use in methods if !isnothing(use) for ref in use["reads"]]))
                proposal["trace"]=trace
                # Omitting each arm restores a distinct measured false positive.
                # Keep the indices into the original comparison, not just the join.
                omissions=guard_join_omissions(left.answers,right.answers,negative)
                isnothing(omissions) || (proposal["omissions"]=omissions)
                candidate=merge(candidate,(method_use=guard_application(proposal,port,trace,reads),))
            end
            push!(candidates,candidate)
            append!(library,entries)
        end
    end
    return unique(e->e["stable_id"],library)
end

function construct_relation(examples;index=AssociationIndex(),registered=false,operands=(),port=1,methods=nothing,
                            local_sources=nothing,published_only=false,guard_scope=nothing,search_history=nothing,joint_work=nothing,
                            role_proposal=nothing,directional=GUARD_DIRECTIONS[])
    isempty(examples) && return nothing
    recalled = if isnothing(local_sources)
        registered || foreach(example->index_association!(index,example),examples)
        for (axis,domain) in keys(index.orders.domains)
            close_order_domain!(index.orders,axis,domain)
        end
        recall_associations(index,last(examples))
    else
        local_sources
    end
    isnothing(role_proposal) || (recalled=apply_role_proposal(recalled,role_proposal))
    any(entry->entry.verdict == proven,recalled) || return nothing
    meter=isnothing(methods) || isnothing(OPERATION_RECEIPTS[]) ? nothing : guard_cost_meter()
    method_groups=eligible_guard_methods(methods,recalled)
    method_groups,repairs=applicable_guard_repairs(method_groups,methods,guard_scope,port,search_history)
    generation=guard_generation(method_groups,guard_scope,port;history=search_history,repairs,meter)
    isnothing(generation) || guard_maintenance!(generation,"eligibility",0)
    if published_only && isempty(method_groups)
        record_unpublished_guard!(generation,recalled)
        return nothing
    end
    contexts = [observed_relation_context(example.sample.before,example.binding,example.sample.before_id)
        for example in recalled]
    signature = Dict{String,Any}("schema_version"=>3,"signature_id"=>"observed-guard-v1",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    candidates = []
    generated_by = Dict{String,Set{String}}()
    closures = NamedTuple[]
    factorizations=NamedTuple[]
    labelled=findall(e->e.verdict!=unknown_truth,recalled)
    count_subject = first(recalled).binding isa CountRelationBinding
    function test_candidate(connectivity,pigment;generator,neighbor_count=nothing,depth=1,membership=false,pattern=nothing,derived=nothing,direction=nothing)
        query = !isnothing(direction) ? entry_condition!(signature,direction,pigment) :
            !isnothing(derived) ? paired_incidence!(signature,connectivity,derived) :
            generator=="same_member_contact" ? member_contact_condition!(signature,connectivity,pigment) :
            !isnothing(pattern) ? count_conjunction!(signature,connectivity,pattern;membership,count_subject) :
            depth > 1 ? path_condition!(signature,connectivity,pigment,depth) : pigment isa Tuple ? conjoined_relation_condition!(signature,connectivity,pigment) :
            relation_condition!(signature,connectivity,pigment;neighbor_count,membership,count_subject)
        published_only && return
        term = render_term(query.term)
        if haskey(generated_by,term)
            push!(generated_by[term],generator)
            return
        end
        proposal=propose_guard!(generation,term,connectivity,"ordinary";generator)
        generated_by[term] = Set([generator])
        if all(observed->isnothing(observed.subjects[connectivity]),contexts)
            isnothing(proposal) || (proposal["outcome"]="unreadable")
            return
        end
        # Candidate generation owns this signature. It will next add operators
        # only after every source and the accepted definition have been read.
        compiled=prepare_relation_query(term,signature;slots=["SceneBefore"])
        judged=judge_guard!(generation,proposal,recalled,labelled) do
            judge_member_contexts(compiled,contexts,connectivity,recalled,labelled)
        end
        all(i->judged[i].verdict==recalled[i].verdict,labelled) || return
        entry = relation_definition(compiled)
        push!(candidates,(;term,entry,connectivity,pigment,judged,neighbor_count,depth,membership,pattern,derived,direction))
    end
    for connectivity in (4,8)
        profiles = [observed_neighbor_profile(ctx,connectivity) for ctx in contexts]
        counts = neighbor_pigments.(profiles)
        positive = findall(r->r.verdict==proven,recalled)
        negative = findall(r->r.verdict==disproven,recalled)
        if !count_subject && !published_only && !isempty(negative) &&
                !isdisjoint(counts[positive],counts[negative])
            contact_sets=[member_contact_pairs(ctx,connectivity) for ctx in contexts]
            if all(i->!isnothing(contact_sets[i]),labelled)
                shared=reduce(intersect,contact_sets[positive])
                for pair in sort!(collect(shared))
                    any(i->pair in contact_sets[i],negative) && continue
                    test_candidate(connectivity,pair;generator="same_member_contact")
                end
            end
        end
        incidence = Dict((i,c)=>(isnothing(counts[i]) ? unknown_truth : counts[i][c+1]>0 ? proven : disproven) for i in eachindex(counts) for c in 0:15)
        seeds = [positive,([i] for i in positive)...]
        view = relational_factors(eachindex(counts),0:15,incidence,seeds)
        source_operands=[(;event=r.sample.event_id,before=r.sample.before_id,port=association_port(r),support=r.binding.support)
            for r in recalled]
        if count_subject
            source_operands=[merge(row,(count_domain=r.binding.instance,members=r.binding.members))
                for (row,r) in zip(source_operands,recalled)]
        elseif any(r->!isnothing(r.binding.grouping),recalled)
            source_operands=[merge(row,(;r.binding.grouping)) for (row,r) in zip(source_operands,recalled)]
        end
        push!(factorizations,(;connectivity,operands=source_operands,view=factor_certificate(view,incidence,seeds)))
        if published_only
            # A published path may bind an operator for a color observed beyond this role's neighbors.
            color_atom="color-"*string(connectivity)
            pigments=Set{Int}()
            for ctx in contexts
                palette=closed_guard_atom(ctx.context,color_atom,BEFORE_COLOR_COLUMN)
                isnothing(palette) || union!(pigments,(pigment for (_,pigment) in keys(palette.rows)))
            end
            for pigment in sort!(collect(pigments))
                relation_condition!(signature,connectivity,pigment;count_subject)
            end
        end
        for concept in view.concepts
            length(concept.intent)>1 && issubset(positive,concept.extent) && isdisjoint(negative,concept.extent) || continue
            test_candidate(connectivity,Tuple(concept.intent);generator="incidence_closure")
            push!(closures,(;connectivity,intent=concept.intent,
                observed=[recalled[i].sample.event_id for i in concept.extent],
                possible=[recalled[i].sample.event_id for i in concept.possible],
                bindings=[(;event=recalled[i].sample.event_id,before=recalled[i].sample.before_id,
                    port=association_port(recalled[i]),role=contexts[i].subjects[connectivity]) for i in concept.extent]))
        end
        any(i->isnothing(counts[i]),labelled) && continue
        comparisons=count_subject ? nothing :
            begin_cardinality_batch(contexts,recalled,connectivity,incidence,positive,labelled)
        for pigment in 0:15
            values = [isnothing(row) ? nothing : row[pigment+1] for row in counts]
            if all(i->values[i]>0,positive) && all(i->iszero(values[i]),negative)
                test_candidate(connectivity,pigment;generator="positive_incidence")
            end
            length(unique(values[positive]))==1 || continue
            n = first(values[positive])
            all(i->!cardinality_equal(comparisons,i,pigment+1,values[i],n,"distinct_count"),negative) &&
                test_candidate(connectivity,pigment;neighbor_count=n,generator="distinct_count")
        end
        total=separating_role_count(profiles,positive,negative)
        isnothing(total) || test_candidate(connectivity,nothing;neighbor_count=total,generator="role_cardinality")
        extent=pigment_extent(counts[labelled],recalled[labelled])
        factorizations[end]=merge(last(factorizations),(;labelled,inversion=extent.proof))
        for alt in extent.proof.alternatives
            pigments=Tuple(alt.selected .- 1)
            length(pigments)>1 && test_candidate(connectivity,pigments;generator="minimal_conjunction")
        end
        if !published_only && !count_subject
            for derived in extent.derived
                test_candidate(connectivity,Tuple(derived.columns .- 1);generator="derived_extent",derived)
            end
        end
        if !published_only
            pattern=count_guard_pattern(counts,positive,negative;comparisons)
            isnothing(pattern) || test_candidate(connectivity,nothing;generator="count_conjunction",pattern)
        end
        finish_cardinality_batch!(comparisons)
    end
    if count_subject
        profiles = [observed_neighbor_profile(ctx,4;membership=true) for ctx in contexts]
        values = neighbor_pigments.(profiles)
        if all(i->!isnothing(values[i]),labelled)
            positive = findall(row->row.verdict==proven,recalled)
            negative = findall(row->row.verdict==disproven,recalled)
            for pigment in 0:15
                n = values[first(positive)][pigment+1]
                all(i->values[i][pigment+1]==n,positive) && all(i->values[i][pigment+1]!=n,negative) || continue
                n == 0 && isempty(negative) && continue
                test_candidate(4,pigment;neighbor_count=n,generator="count_domain_members",membership=true)
            end
            total=separating_role_count(profiles,positive,negative)
            isnothing(total) || test_candidate(4,nothing;neighbor_count=total,generator="role_cardinality",membership=true)
            if !published_only
                pattern=count_guard_pattern(values,positive,negative)
                isnothing(pattern) || test_candidate(4,nothing;generator="count_conjunction",pattern,membership=true)
            end
        end
    end
    if !published_only && any(row->row.verdict == disproven,recalled)
        # Continue testing relational paths when a shorter explanation already
        # fits. The previous finite graph closure never excludes a new scope.
        max_depth=isempty(candidates) ? typemax(Int) : lock(()->index.next_path_depth,index.orders.lock)
        outstanding=Ref(false)
        for connectivity in (4,8), path in invent_path_conditions(contexts[labelled],recalled[labelled],connectivity;
                                                                  max_depth,outstanding)
            test_candidate(connectivity,path.pigment;depth=path.depth,generator="invented_path")
        end
        if outstanding[]
            lock(index.orders.lock) do
                index.next_path_depth=max(index.next_path_depth,max_depth+1)
            end
        end
    end
    method_clauses=NamedTuple[]
    library=guard_method_terms!(candidates,method_clauses,generated_by,signature,Dict{String,Any}[],methods,contexts,recalled,port,
        method_groups,generation;index,joint_work)
    # An existing candidate already requires all offered witnesses. In that
    # case do the ordinary work once, with no speculative reconstruction.
    deferred_joins=isempty(operands) || !isempty(candidates) ? nothing : DeferredGuardJoin[]
    if !isempty(operands) || !isempty(method_clauses)
        combined=with_guard_operand(deferred_joins,nothing) do
            compose_guard_conditions!(candidates,generated_by,signature,operands,contexts,recalled,port;
                method_clauses,generation,deferred_joins)
        end
        library=unique(e->e["stable_id"],[library;combined])
    end
    if directional && !count_subject && !published_only && isempty(candidates)
        with_guard_operand(deferred_joins,nothing) do
            discover_entry_guards!(test_candidate,contexts,recalled)
        end
    end
    if isempty(candidates)
        record_unpublished_guard!(generation,recalled)
        return nothing
    end
    isnothing(deferred_joins) || restore_guard_joins!(deferred_joins)
    certificate = Dict("kind"=>"constructed-query",
        "closed_intensions"=>closures,"incidence_views"=>factorizations,
        "recalled_events"=>unique([event.sample.event_id for event in recalled]),
        "precise_ports"=>[association_port(event) for event in recalled],
        "comparison"=>[Dict("event_ref"=>entry.sample.event_id,"before_ref"=>entry.sample.before_id,
            "verdict"=>string(entry.verdict),"witnesses"=>[candidate.judged[i].witness for candidate in candidates],
            "dag"=>contexts[i].context.witnesses) for (i,entry) in enumerate(recalled)],
        "candidates"=>[begin
            certificate = Dict("program"=>candidate.term,"entry"=>candidate.entry,
                "connectivity"=>candidate.connectivity,"path_length"=>candidate.depth,
                "generators"=>sort!(collect(generated_by[candidate.term])))
            if hasproperty(candidate,:method_use)
                certificate["construction_method"] = candidate.method_use
            end
            isnothing(get(candidate,:derived,nothing)) || (certificate["derived_extent"]=candidate.derived)
            isnothing(get(candidate,:direction,nothing)) || (certificate["entry_direction"]=candidate.direction)
            if hasproperty(candidate,:composition)
                certificate["composition"] = candidate.composition
            elseif !isnothing(get(candidate,:pattern,nothing))
                certificate["count_pattern"] = candidate.pattern
                certificate["pigments"] = candidate.pattern.cover.selected .- 1
            elseif "role_cardinality" in generated_by[candidate.term]
                certificate["role_cardinality"] = true
            elseif hasproperty(candidate,:pigment) && (!hasproperty(candidate,:method_use) || !isnothing(candidate.pigment))
                if candidate.pigment isa Tuple
                    certificate["pigments"] = collect(candidate.pigment)
                else
                    certificate["pigment"] = candidate.pigment
                end
            end
            isnothing(candidate.neighbor_count) || (certificate["neighbor_count"] = candidate.neighbor_count)
            candidate.membership && (certificate["relation"] = "domain_membership")
            certificate
        end for candidate in candidates])
    count_subject && (certificate["count_domain"] = first(recalled).binding.instance)
    isnothing(generation) || (certificate["guard_generation"]=finish_guard_generation!(generation))
    if !isnothing(role_proposal) && hasproperty(role_proposal,:positions)
        certificate["role_recall"]=phase_guard_receipt(role_proposal,first(candidates).entry["stable_id"])
    end
    guard_witness_closure!(certificate)
    certificate_sha=semantic_hash(certificate)
    isnothing(generation) || record_guard_cost!(generation,certificate["guard_generation"],recalled,certificate_sha)
    return RelationPredicate([candidate.entry["stable_id"] for candidate in candidates],
        [candidate.term for candidate in candidates],signature,certificate,certificate_sha,
        library,[entry["stable_id"] for entry in library])
end

function relation_certificate_parents(predicate)
    entries=[row["entry"] for row in predicate.certificate["candidates"]]
    required=[id for entry in entries for id in entry["definition"]["dependencies"]]
    parents=dependency_entries(predicate.library,required)
    registry_from(predicate.signature,unique(e->e["stable_id"],[parents;entries]))
    return parents
end

function write_relation_certificate(path,predicate,parents)
    semantic_hash(predicate.certificate)==predicate.certificate_sha ||
        error("Relation evidence changed before publication")
    packet=Dict{String,Any}("certificate"=>predicate.certificate,"signature"=>predicate.signature,
        "certificate_sha256"=>predicate.certificate_sha)
    isempty(parents) || (packet["definition_library"]=parents)
    atomic_json(path,packet)
end

# A fit between two receipts can change again on the very next outcome.
# Freeze the evidence actually read before exposing the decision. Do not
# promote this reading to a learned method or change the library head.
function freeze_relation_reads!(store,knowledge,decision)
    refs=Set{String}()
    for candidate in decision["candidates"], reading in candidate["relation_reads"]
        predicate=get(reading,"predicate",reading)
        push!(refs,predicate["certificate_sha256"])
    end
    for claim in get(decision,"effect_declarations",()), reading in response_field(claim,:relation_reads,())
        ref=response_field(reading,:certificate,nothing)
        isnothing(ref) || push!(refs,ref)
    end
    missing=String[]
    for ref in refs
        occursin(r"^[a-f0-9]{64}\z",ref) || error("Invalid relation certificate reference")
        isfile(store_path(store,"publication","constructed",ref*".json")) || push!(missing,ref)
    end
    isempty(missing) && return missing
    predicates=current_relation_predicates(knowledge)
    all(ref->haskey(predicates,ref),missing) || error("A relation read has no current proof")
    for ref in sort!(missing)
        predicate=predicates[ref]
        path=store_path(store,"publication","constructed",ref*".json")
        write_relation_certificate(path,predicate,relation_certificate_parents(predicate))
    end
    return missing
end

function persist_relation_certificates!(store, models;knowledge=nothing)
    for model in models, term in model.condition.atoms, atom in guard_leaves(term)
        predicate = inner_predicate(atom)
        predicate isa RelationPredicate || continue
        path = store_path(store,"publication","constructed",predicate.certificate_sha * ".json")
        records = predicate.certificate["candidates"]
        recorded = isfile(path)
        state = isnothing(knowledge) ? nothing : relation_learning_state(knowledge,predicate.certificate_sha)
        default=atom isa EffectPortPredicate ? atom.port : default_effect_port(model.rule.effects)
        source_reads=unique([r[k] for r in predicate.certificate["comparison"] for k in ("event_ref","before_ref")])
        minimum=MINIMUM_CONSTRUCTION_METHOD_LENGTH+ncodeunits(canonical_bytes(source_reads))
        eligible=findall(records) do row
            haskey(row,"composition") || haskey(row,"construction_method") ||
                !isnothing(default) && ncodeunits(canonical_bytes(row["entry"]["definition"]["body"]))>minimum
        end
        if recorded && (isempty(eligible) || (!isnothing(state) && get(state,:guard_sources_published,false)))
            continue
        end
        parents=relation_certificate_parents(predicate)
        schemas = NamedTuple[]
        for i in eligible
            record = records[i]
            comparisons = filter(row->row["verdict"] in ("proven","disproven") &&
                !isnothing(row["witnesses"][i]),predicate.certificate["comparison"])
            rows = unique(row->row["event_ref"],comparisons)
            length(unique(row["verdict"] for row in rows))==2 || continue
            application=get(record,"construction_method",nothing)
            port=isnothing(application) ? get(get(record,"composition",Dict()),"port",default) : application["port"]
            sources = [row["event_ref"] for row in rows]
            schema=(ref=record["entry"]["stable_id"],entry=record["entry"],sources,
                guard_certificate=predicate.certificate_sha,
                inputs=fill(record["program"],length(rows)),substitutions=fill([render_term(Slot(0))],length(rows)),
                slot_sorts=fill(["SceneBefore"],length(rows)),ports=fill(port,length(rows)))
            push!(schemas,isnothing(application) ? schema : merge(schema,(guard_method_application=application,)))
        end
        recorded || write_relation_certificate(path,predicate,parents)
        if !isempty(schemas)
            head = publish_constructed_definitions!(store_path(store,"publication"),schemas,predicate.signature)
            if !isnothing(knowledge)
                merge!(knowledge.definition_depths,definition_depths(head.snapshot.entries))
                knowledge.relation_publications[predicate.certificate_sha] = merge(state,(guard_sources_published=true,))
                refresh_guard_methods!(knowledge,head)
            end
        end
    end
end

evaluate_predicate(predicate::RelationPredicate,frame,binding,delta,history) =
    evaluate_relation_predicate(predicate,frame,binding,nothing)

# A published fold may replace the original program by a call. Freeze only
# the definitions actually reachable from this bound call, never the whole
# mutable publication head. The original certificate remains the meaning.
function frozen_guard_program(predicate,program)
    registry,_=registry_from(predicate.signature,predicate.library)
    used=definition_dependencies(decode_program(program,registry),registry)
    entries=dependency_entries(predicate.library,used)
    frozen=(;program,entries=[(;stable_id=e["stable_id"],definition=e["definition"]) for e in entries])
    publication=hasproperty(predicate,:publication) ? predicate.publication : nothing
    return isnothing(publication) ? frozen : merge(frozen,(;publication))
end

"""Each definition predicts independently even when all currently agree."""
function relation_predictions(predicate::RelationPredicate,frame,binding,source;verdict_only=false)
    domain = get(predicate.certificate,"count_domain",nothing)
    if isnothing(binding) || (!isnothing(domain) && (!(binding isa CountRelationBinding) || binding.instance!=domain))
        return Dict(ref=>(verdict=unknown_truth,witness=nothing) for ref in predicate.candidates)
    end
    observed = guard_context(frame,binding,source)
    read_entry_directions!(observed,frame,binding,predicate.certificate["candidates"])
    return Dict(map(zip(predicate.candidates,predicate.programs,predicate.certificate["candidates"])) do item
        ref,program,record = item
        before=source isa GuardQueryFrame ? source.event : source isa AbstractString ? source : nothing
        capture=isnothing(before) ? nothing : count_read_buffer(predicate.signature,before;guard=true)
        capture_key=isnothing(capture) ? nothing : count_capture_key()
        if verdict_only && isnothing(capture) && membership_route_live()
            return ref=>relation_truth(program,predicate.signature,observed,record["connectivity"];
                library=predicate.library,caller=:effect_condition)
        end
        function direct(read_set=nothing)
            answer=relation_truth(program,predicate.signature,observed,record["connectivity"];
                library=predicate.library,read_set,count_reads=capture)
            (isnothing(capture) || answer.verdict==unknown_truth) && return answer
            # Keep operation receipts local to this closure. The enclosing
            # prediction cache stores a dictionary of RelationRead dependencies.
            count_links=frozen_count_reads(capture,before,program)
            joins=frozen_join_reads(capture,before,program)
            if (!isempty(joins) || !isempty(count_links)) && program!=record["program"]
                answer=merge(answer,(guard_program=frozen_guard_program(predicate,program),))
            end
            isempty(joins) || (answer=merge(answer,(join_reads=joins,)))
            return isempty(count_links) ? answer : merge(answer,(count_reads=count_links,))
        end
        if isnothing(COMPRESSION_RUN[]) || !haskey(observed,:predictions)
            return ref=>direct()
        end
        # Different intensions retain separate identities, even when they fit
        # identical examples. Each grounded result stays in its own public frame.
        key = (ref,predicate.certificate_sha,program,Tuple(predicate.macro_refs),predicate.publication)
        old = get(observed.predictions,key,nothing)
        !isnothing(old) && get(old,:count_capture,nothing)!=capture_key && (old=nothing)
        subject=observed.subjects[record["connectivity"]]
        isnothing(subject) && return ref=>direct()
        check = isnothing(old) ? nothing : @timed begin
            compiled=prepare_relation_query(program,predicate.signature;slots=["SceneBefore"],library=predicate.library)
            contract=checked_relation_request(compiled,observed.context,:filter;target=subject)
            old.context===contract.context && old.target===subject &&
                all(read->relation_read_current(read,observed.context;preserve_proof=true),values(old.reads)) &&
                (isnothing(old.answer.witness) || isempty(observed.context.withdrawn) ||
                    relation_support(observed.context,old.answer.witness).valid)
        end
        if !isnothing(check) && check.value
            reads = [semantic_hash(scope_identity(observed.context.scope)),predicate.certificate_sha]
            append!(reads,[semantic_hash([r.name,r.pattern,r.digest,r.completion_ref]) for r in values(old.reads)])
            # The logical operand has no physical address. A fresh operation
            # can prove the very same answer as a retained, earlier delivery.
            fresh=Ref{NamedTuple}()
            meaning(x)=(;x.verdict,x.witness)
            function recompute()
                fresh[]=direct()
                return meaning(fresh[])
            end
            use = compression_choice(:semantic,ref,reads,recompute,()->meaning(old.answer),isequal;
                consumer="relation-predicate-prediction",setup_ns=old.setup_ns,setup_token=string(objectid(old.reads)),setup_allocated=old.setup_allocated,
                lookup_ns=compression_ns(check),lookup_allocated=check.bytes)
            merge!(observed.context.reads,old.reads)
            selected=use.alternate ? old.answer : fresh[]
            meaning(selected)==use.value || error("Guard selection changed the certified answer")
            return ref=>selected
        end
        saved = @timed begin
            reads = empty(observed.context.reads)
            answer = direct(reads)
            scope=observed.context
            context=computation_context(Tuple(scope_identity(scope.scope)),scope.cutoff,relation_slot_identity(scope),
                [r.name for r in values(reads)])
            (;answer,reads,count_capture=capture_key,context,target=subject)
        end
        if isnothing(COMPRESSION_TRIAL[])
            observed.predictions[key] = merge(saved.value,(;setup_ns=compression_ns(saved),setup_allocated=saved.bytes))
        end
        return ref=>saved.value.answer
    end)
end

function evaluate_relation_predicate(predicate::RelationPredicate,frame,binding,source)
    answers = relation_predictions(predicate,frame,binding,source;verdict_only=true)
    worlds = [(;ref,factors=[(ref=ref,complete=answer.verdict != unknown_truth,
        rows=answer.verdict == unknown_truth ? Dict{String,Any}[] :
            [Dict{String,Any}("condition"=>(answer.verdict == proven))])]) for (ref,answer) in answers]
    return competing_query(worlds,"condition").consensus
end


const OUTPUT_PREDICTION_CATALOG_VERSION=6

function before_residual_header(signature,definition)
    definition["parameter_sorts"]==["SceneBefore"] || return nothing
    sort=findfirst(s->s["id"]==definition["result_sort"],signature["sorts"])
    isnothing(sort) && return nothing
    descriptor=get(signature["sorts"][sort],"descriptor",Dict())
    get(descriptor,"kind",nothing)=="relation" || return nothing
    header=relation_columns(descriptor["columns"])
    all(c->c[2] in ("before","timeless"),header) && any(c->c[1] in ("Integer","Color"),header) || return nothing
    return header
end

function before_residual_vocabulary(signature,library,ref,family)
    entry=findfirst(e->e["stable_id"]==ref,library)
    isnothing(entry) && return nothing
    definition=library[entry]["definition"]
    header=before_residual_header(signature,definition)
    isnothing(header) && return nothing
    call=wire_call(ref,[wire_slot(0)])
    vocabulary=construction_vocabulary(signature,library,[call])
    available=output_atoms(family)
    all(vocabulary.signature["operators"]) do op
        desc=get(op,"descriptor",Dict())
        kind=get(desc,"kind",nothing)
        kind=="Atom" && return desc["layout"]["phase"]=="before" && desc["layout"]["name"] in available
        return kind in ("Join","Project","SelectEqual","Union","CountDistinct")
    end || return nothing
    return (;vocabulary...,program=wire_text(call),header)
end

output_probe(image) = get(image,:prediction_probe,get(image,:attribute_probe,nothing))

"""Freeze the pre-action algebra shared by the open scalar and relational generators."""
function output_construction_language(family,library;access=nothing)
    methods=isnothing(library) ? () : filter(m->startswith(m["header"],"rel_"),get(library,:methods,()))
    key=if isnothing(library)
        nothing
    else
        revision=isempty(methods) ? library.snapshot.version :
            semantic_hash([library.snapshot.version,[haskey(m,"support_paths") ?
                (m["id"],[construction_path_id(m["id"],p) for p in m["support_paths"]]) : m["id"] for m in methods]])
        (revision,family)
    end
    if !isnothing(access) && !isnothing(key) && haskey(access.languages,key)
        cached=access.languages[key]
        get(cached,:version,0)==OUTPUT_PREDICTION_CATALOG_VERSION && return cached
    end
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"public-role-construction-v1",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Color","Boolean")],
        "operators"=>Dict{String,Any}[])
    literals=typed_motion_signature([(-1,0),(0,1)])
    append!(sig["operators"],[op for op in literals["operators"] if isempty(op["inputs"]) &&
        occursin(r"^(?:i-?[0-9]+|color[0-9]+)$",op["symbol"])])
    columns=output_input_columns(family)
    binding=relation_atom!(sig,primary_output_atom(family),columns)
    prior=relation_atom!(sig,"before-public-action",[("Integer","before")])
    relation_join!(sig,binding,prior;shared=Tuple{Int,Int}[],output=collect(0:length(columns)))
    if !quantity_output(family)
        counts=relation_atom!(sig,"interface-component-count",fill(("Integer","before"),3))
        relation_join!(sig,binding,counts;shared=[(2,0),(3,1)],output=[0,1,2,3,4,7])
    end
    # The complete bound row and its projections are relations on the same before scene.
    for (i,column) in enumerate(columns)
        domain=relation_project!(sig,binding,[i-1])
        relation_count_distinct!(sig,binding,domain;groups=[i-1],distinct=setdiff(0:length(columns)-1,[i-1]))
        for other in unique(columns)
            j=findfirst(==(other),columns)-1
            j==i-1 && continue
            relation_join!(sig,binding,domain;shared=[(i-1,0)],output=[i-1,j])
        end
    end
    for op in ("add","subtract","multiply","less","less_equal")
        pure_scalar_operator!(sig,op,["Integer","Integer"])
    end
    for sort in ("Integer","Color","Boolean")
        pure_scalar_operator!(sig,"equal",[sort,sort])
        pure_scalar_operator!(sig,"choose",["Boolean",sort,sort])
    end
    for op in ("true","false","not","and","or")
        pure_scalar_operator!(sig,op,fill("Boolean",op in ("true","false") ? 0 : op=="not" ? 1 : 2))
    end
    output=output_columns(family)
    predicted=query_sort!(sig,output)
    entries=Dict{String,Any}[]
    if !isnothing(library) && !isnothing(library.signature)
        # Carry only callable definitions in the declared input and result types.
        registry,defs=registry_from(library.signature,library.snapshot.entries)
        allowed=Set(s["id"] for s in sig["sorts"])
        delete!(allowed,predicted)
        push!(allowed,"SceneBefore")
        candidates=if isnothing(access)
            keys(defs)
        else
            index_definition_access!(access,library.snapshot.entries)
            Set(id for sort in allowed for id in access_ids(access,"definition",(mechanism=[("result",sort)],)) if haskey(defs,id))
        end
        backed=Set(e["stable_id"] for e in get(library,:evidence,()) if haskey(e,"typed_evidence"))
        predictions=Set(id for id in backed if scene_prediction_definition(defs[id],registry))
        before=Set(e["stable_id"] for e in library.snapshot.entries if
            !isnothing(before_residual_header(library.signature,defs[e["stable_id"]])) &&
            !isnothing(before_residual_vocabulary(library.signature,library.snapshot.entries,e["stable_id"],family)))
        ids=union(predictions,Set(id for id in candidates if defs[id]["result_sort"] in allowed &&
            all(in(allowed),defs[id]["parameter_sorts"]) &&
            (startswith(defs[id]["result_sort"],"rel_") || is_scalar_definition(id,registry,defs))),before)
        filter!(ids) do id
            used=construction_vocabulary(library.signature,library.snapshot.entries,[wire_call(id,[])])
            all(used.signature["operators"]) do op
                desc=get(op,"descriptor",nothing)
                isnothing(desc) || (id in predictions || desc["kind"]!="ExpectedRows") && (desc["kind"]!="Atom" ||
                    desc["layout"]["name"] in output_atoms(family) && desc["layout"]["phase"]=="before")
            end
        end
        if !isempty(ids)
            scoped=construction_vocabulary(library.signature,library.snapshot.entries,
                [wire_call(id,[]) for id in sort!(collect(ids))])
            append!(entries,scoped.library)
            merge_semantic_signature!(sig,scoped.signature)
        end
    end
    result=(;sig,entries,methods,output,version=OUTPUT_PREDICTION_CATALOG_VERSION)
    isnothing(access) || isnothing(key) || (access.languages[key]=result)
    return result
end

"""Retain the actual pre-action and adjacent reads of the selected source port."""
function construction_windows(example;points=nothing)
    pattern=get(example,:pattern,nothing)
    isnothing(pattern) && return NamedTuple[]
    if isnothing(points)
        points=sort!(unique([example.effect.changed;[(x,y) for (x,y,_) in example.effect.before]]))
    end
    isempty(points) && return NamedTuple[]
    result=get(example,:result,nothing)
    if isnothing(result)
        return [(;phase=i-1,alignment=w.alignment,read=nothing) for (i,w) in enumerate(pattern.windows)]
    end
    return map(enumerate(pattern.windows)) do (i,w)
        frame=result.observation.frames[i]
        inside=filter(p->checkbounds(Bool,frame,p[2]+1,p[1]+1),points)
        missing=setdiff(points,inside)
        isempty(inside) && return (;phase=i-1,alignment=w.alignment,read=nothing,missing)
        read=receipt_relation_material(pattern,i-1,example.prior,result,inside)
        rows=sort!(collect(keys(read.observed.rows)))
        proofs=[r for r in get(example,:phase_proofs,()) if get(r,"window","final")=="indexed" &&
            r["phase"]==i-1 && all(p->Tuple(p) in inside,r["points"])]
        (;phase=i-1,alignment=w.alignment,read=read.read.digest,sources=read.sources,rows,missing,proofs)
    end
end

function write_construction_owner!(knowledge,id,origin;reads,watches=())
    entry=register_consumer!(knowledge.dependencies,id,origin;reads,watches)
    mark_cognitive_write!(:knowledge)
    mark_cognitive_write!(:relations)
    return entry
end

function construction_source_row(event,before,domain,group,query,scope,answer,reason;binding=nothing)
    action=event["action"]
    rule=isnothing(binding) ? nothing : (;(k=>getproperty(binding,k) for k in keys(binding) if k!=:source_contract)...)
    family=response_digest([domain,action_key(action),scope,rule])
    origin=(;kind=:construction_source,event=event["event_id"],before=before.event["event_id"],
        response=event["response_blob"],cutoff=event["sequence"],action,domain,group,
        source_query=query,question_family=family,family_version=1,read_scope=scope,answer,reason,before_binding=binding)
    id="construction-source/"*semantic_hash([origin.event,query])
    return (;id,origin)
end

function register_construction_source!(knowledge,observation,before,after,effects,contracts;endpoint_view=nothing)
    event=after.event
    event["action"]["id"]==0 && return NamedTuple[]
    base=before.event["event_id"]
    effects.event_id==event["event_id"] && effects.before_id==event["before_ref"]==base &&
        event["action"]==effects.action || error("Construction source changed its confirmed intervention")
    domain=trial_domain(before.observation)
    group=observation.confirmation_group
    rows=NamedTuple[]
    for p in observation.residual_questions
        p.event==effects.event_id && p.before_ref==base && p.action==effects.action && p.blob==event["response_blob"] ||
            error("Construction residual changed its original source")
        scope=(;window=p.window,phase=p.phase,comparison=:pre_action,extent=p.shape,points=p.points)
        push!(rows,construction_source_row(event,before,domain,group,p.id,scope,:changed,:unexplained))
    end
    pattern=effects.pattern
    needed=NamedTuple[]
    for c in contracts
        variable=get(get(c,:observation,(;)),:variable,())
        if !isempty(variable) && first(variable) in ("pixel","support") && length(variable)>=5
            push!(needed,(;query=c.question,points=Pixel[(variable[2],variable[3])],phase=last(variable),
                binding=(;kind=:fixed_coordinate,variable)))
        end
        probe=get(c,:output_observation,nothing)
        if !isnothing(probe) && !isempty(get(probe,:operand,()))
            points=sort!(unique(Pixel[(x,y) for (x,y,_) in probe.operand]))
            push!(needed,(;query=c.question,points,phase=-1,binding=(;kind=:operand,family=probe.family)))
        end
    end
    if isnothing(pattern) || isempty(pattern.windows)
        scope=(;window="final",phase=-1,comparison=:pre_action,extent=domain[3],points=nothing)
        query=response_digest([:construction_read,scope,nothing])
        push!(rows,construction_source_row(event,before,domain,group,query,scope,:unread,:missing_phase))
    else
        aligned=true
        fully_held=true
        for (i,w) in enumerate(pattern.windows)
            aligned &= w.alignment==:aligned
            fully_held &= aligned && isempty(w.edits)
            scope=(;window="indexed",phase=i-1,comparison=:adjacent,extent=w.after_size,points=nothing)
            if w.alignment!=:aligned
                height,width=w.after_size
                points=Pixel[(x,y) for y in 0:height-1 for x in 0:width-1]
                isempty(points) && continue
                read=receipt_relation_material(pattern,i-1,before,after,points)
                query=response_digest([:construction_read,scope,nothing])
                push!(rows,construction_source_row(event,before,domain,group,query,scope,:after_only,read.reason))
            end
            for port in needed
                phase=port.phase==-1 ? length(pattern.windows)-1 : port.phase
                phase==i-1 && !isempty(port.points) || continue
                # The fixed range must be readable in full. A missing address does not establish a hold.
                height,width=w.after_size
                complete=all(p->0<=p[1]<width && 0<=p[2]<height,port.points)
                scope=port.phase==-1 ? (;window="final",phase=-1,comparison=:pre_action,extent=w.after_size,points=port.points) :
                    (;window="indexed",phase=i-1,comparison=:pre_action,extent=w.after_size,points=port.points)
                reason=:missing_address
                answer=:unread
                if complete
                    material=receipt_relation_material(pattern,i-1,before,after,port.points;from_before=true)
                    reason=material.reason
                    answer=reason!=:aligned ? :after_only : all(r->r[3]==r[4],keys(material.observed.rows)) ? :held : :changed
                end
                query=response_digest([:construction_read,scope,port.query])
                left=last(before.observation.frames)
                colors=[checkbounds(Bool,left,y+1,x+1) ? Int(left[y+1,x+1]) : nothing for (x,y) in port.points]
                binding=merge(port.binding,(;colors,source_contract=port.query))
                push!(rows,construction_source_row(event,before,domain,group,query,scope,answer,reason;binding))
            end
        end
        if fully_held
            scope=(;window="all",phase=-1,comparison=:adjacent,extent=domain[3],points=nothing,
                phases=collect(0:length(pattern.windows)-1))
            query=response_digest([:construction_read,scope,nothing])
            push!(rows,construction_source_row(event,before,domain,group,query,scope,:held,:observed_equality))
        elseif aligned && isempty(last(receipt_endpoint_edits(pattern,endpoint_view)))
            scope=(;window="final",phase=-1,comparison=:pre_action,extent=domain[3],points=nothing)
            query=response_digest([:construction_read,scope,nothing])
            push!(rows,construction_source_row(event,before,domain,group,query,scope,:held,:returned_after_change))
        end
    end
    if isempty(rows) && !isnothing(pattern) && !isempty(pattern.windows)
        scope=(;window="final",phase=-1,comparison=:pre_action,extent=domain[3],points=nothing)
        query=response_digest([:construction_read,scope,nothing])
        push!(rows,construction_source_row(event,before,domain,group,query,scope,:changed,:visible_effect))
    end
    index=knowledge.dependencies
    for i in eachindex(rows)
        row=rows[i]
        old=get(index.owners,row.id,nothing)
        isnothing(old) && continue
        if !hasproperty(old.origin,:family_version)
            all(k->k in (:family_version,:question_family) || isequal(get(old.origin,k,nothing),getproperty(row.origin,k)),keys(row.origin)) ||
                error("Confirmed construction source changed on re-read")
            rows[i]=(;row.id,origin=old.origin)
        else
            isequal(old.origin,row.origin) || error("Confirmed construction source changed on re-read")
        end
    end
    for row in rows
        haskey(index.owners,row.id) && continue
        r=row.origin
        watches=r.answer==:held ? [(;kind=:interest,space="construction-hold",pattern=(domain,action_key(r.action)))] : ()
        write_construction_owner!(knowledge,row.id,r;reads=[r.before,r.event,r.response,r.source_query],watches)
    end
    return rows
end

function verify_construction_receipt!(knowledge,event)
    index=knowledge.dependencies
    for id in get(index.readers,event["event_id"],())
        owner=get(index.owners,id,nothing)
        isnothing(owner) && continue
        r=owner.origin
        r.kind==:construction_source && r.event==event["event_id"] || continue
        r.before==event["before_ref"] && r.response==event["response_blob"] &&
            r.cutoff==event["sequence"] && r.action==event["action"] || error("Recovered construction source differs from its original receipt")
    end
    return nothing
end

function construction_operand_points(operand)
    (operand isa Tuple || operand isa AbstractVector) || return Set{Pixel}()
    return Set{Pixel}((p[1],p[2]) for p in operand if (p isa Tuple || p isa AbstractVector) &&
        length(p)==3 && all(strict_integer,p))
end

function construction_observation_offers(knowledge,obs,before_ref,ranked_actions)
    index=knowledge.dependencies
    isempty(get(index.watches,(:interest,"construction-hold",:all),())) && return NamedTuple[]
    domain=trial_domain(obs)
    frame=last(obs.frames)
    offers=Dict{String,NamedTuple}()
    for item in ranked_actions
        item.action["id"] in obs.available_actions || continue
        values=(domain,action_key(item.action))
        updates=((;kind=:interest,space="construction-hold",values),)
        for hit in affected_by(index;updates)
            r=hit.origin
            binding=r.before_binding
            scope=r.read_scope
            (r.kind==:construction_source && r.answer==:held && !isnothing(binding) && r.before!=before_ref) || continue
            points=scope.points
            all(checkbounds(Bool,frame,y+1,x+1) && Int(frame[y+1,x+1])==color
                for ((x,y),color) in zip(points,binding.colors)) || continue
            candidates=get(item,:forecasts,())
            target=Set(points)
            matches(q)=q.before_ref==before_ref && q.action==item.action && q.guard=="proven" &&
                string(q.window)==scope.window && q.phase==scope.phase && q.holds===true && !isnothing(q.value) &&
                target==construction_operand_points(get(q,:operand,nothing))
            # All aliases share the operand and value of their body. Look up
            # definitions only if two different outcomes really compete.
            length(unique(q.value for f in candidates for q in comparison_bodies(f.claims) if matches(q)))>=2 || continue
            expected=[(;q.definition,q.query_ref,q.value) for f in candidates
                for q in (any(matches,comparison_bodies(f.claims)) ? f.claims : ()) if matches(q)]
            family=r.question_family
            id=response_digest([family,sort!(unique(response_digest([q.definition,q.value]) for q in expected))])
            candidate=(;id,version=1,question_family=family,before_ref,item.action,origin=hit.id,scope,binding,
                expected,training=[r.event,r.before],source_group=r.group)
            old=get(offers,family,nothing)
            if isnothing(old) || candidate.origin<old.origin
                offers[family]=candidate
            end
        end
    end
    return [offers[k] for k in sort!(collect(keys(offers)))]
end

function construction_probe_answer(probe,before,after,pattern,forecasts,groups)
    event=after.event
    probe.before_ref==event["before_ref"] && probe.action==event["action"] ||
        error("Construction observation changed its frozen source")
    needed=Set(q.query_ref for q in probe.expected)
    declared=Set(q.query_ref for f in forecasts for q in f.claims)
    scope=probe.scope
    before_frame=last(before.observation.frames)
    phases=isnothing(pattern) ? Int[] : collect(0:length(pattern.windows)-1)
    readable=issubset(needed,declared) && !isempty(phases) && all(begin
        frame=after.observation.frames[i+1]
        all(p->checkbounds(Bool,frame,p[2]+1,p[1]+1),scope.points)
    end for i in phases)
    readings=readable ? [receipt_relation_material(pattern,i,before,after,scope.points;from_before=true) for i in phases] : ()
    readable &= all(r->r.reason==:aligned,readings) &&
        all(checkbounds(Bool,before_frame,y+1,x+1) && Int(before_frame[y+1,x+1])==color
            for ((x,y),color) in zip(scope.points,probe.binding.colors))
    status=if !readable
        :unread
    elseif all(r->all(p->p[3]==p[4],keys(r.observed.rows)),readings)
        :held
    else
        :changed
    end
    observed_group=confirmation_group(groups,event["event_id"])
    independent=(!isnothing(probe.source_group) && !isnothing(observed_group) && probe.source_group!=observed_group)
    return (;event=event["event_id"],probe.origin,status,independent,phases,
        reads=readable ? [r.read.digest for r in readings] : String[])
end

function link_construction_sources!(knowledge,task)
    index=knowledge.dependencies
    for s in task.front.sources
        s.readable && !isnothing(s.command) || continue
        proofs=collect(get(s,:residual_sources,()))
        indexed=[p for w in get(s,:observed_windows,()) for p in get(w,:proofs,())]
        isempty(proofs) && isempty(indexed) && continue
        witnesses=Iterators.flatten((proofs,indexed))
        events=unique([s.event;s.before;[p["event"] for p in witnesses]])
        for hit in affected_by(index;changed=events)
            r=hit.origin
            r.kind==:construction_source && r.action==s.command || continue
            scope=r.read_scope
            points=Set(something(scope.points,()))
            isempty(points) && continue
            any(witnesses) do p
                p["event"]==r.event && p["source_before"]==r.before && p["problem"]==r.source_query &&
                    p["consumer_event"]==s.event && p["before_ref"]==s.before &&
                    get(p,"window","final")==scope.window && get(p,"phase",-1)==scope.phase &&
                    points==Set(Tuple(q) for q in p["points"])
            end || continue
            origin=(;kind=:construction_source_use,task=task.base_question,source=hit.id,r.source_query,
                s.event,s.before,binding=s.role,scope,use=:output_port)
            id="construction-source-use/"*response_digest(origin)
            haskey(index.owners,id) || write_construction_owner!(knowledge,id,origin;
                reads=[hit.id,s.event,s.before,task.base_question])
        end
    end
end

const CONSTRUCTION_RESIDUAL_INTERFACE="construction-residual"

function construction_receipt_ref(knowledge,source)
    for id in get(knowledge.dependencies.readers,source.event,())
        owner=get(knowledge.dependencies.owners,id,nothing)
        isnothing(owner) && continue
        r=owner.origin
        r.kind==:construction_source && r.event==source.event || continue
        r.before==source.before && r.action==source.command &&
            (isnothing(source.cutoff) || r.cutoff==source.cutoff) || error("Residual source changed its receipt")
        return merge(source,(;r.response,r.group))
    end
    return merge(source,(;response=nothing,group=nothing))
end

function record_partition_conflicts!(knowledge,task,diagnostics)
    isempty(diagnostics) && return
    front=task.front
    index=knowledge.dependencies
    if !any(d->d.status==:conflict,diagnostics) && !any(id->get(index.owners,id,(origin=(kind=:other,),)).origin.kind==:construction_residual,
            get(index.readers,task.base_question,()))
        return
    end
    sources=sort!(residual_source_reference.(front.sources);by=s->s.event)
    receipts=[construction_receipt_ref(knowledge,s) for s in sources]
    source_set=response_digest(receipts)
    scopes=unique((isnothing(s.command) ? nothing : action_key(s.command),s.domain,s.phase) for s in receipts)
    watches=[(;kind=:interest,space=CONSTRUCTION_RESIDUAL_INTERFACE,pattern=(string(task.family),domain))
        for domain in unique(s.domain for s in receipts) if !isnothing(domain)]
    for diagnostic in diagnostics
        d=diagnostic
        id="construction-residual/"*response_digest([task.base_question,d.baseline,front.output,
            task.selector,task.role_layout,sources])
        old=get(index.owners,id,nothing)
        isnothing(old) && d.status!=:conflict && continue
        prior=isnothing(old) ? nothing : old.origin
        isnothing(prior) || prior.receipts==receipts || error("Residual problem changed its frozen sources")
        before_reads=sort!(unique(a.relation for a in d.attributes if hasproperty(a,:relation)))
        status=if d.status==:separated
            :awaiting_independent_receipt
        elseif d.status==:conflict
            comparable_binding=!isnothing(task.selector) || quantity_output(task.family)
            comparable_binding && any(c->!isempty(c.comparable),d.collisions) ? :needs_before_attribute : :uncomparable
        else
            :blocked_read
        end
        versions=isnothing(prior) ? Dict{String,NamedTuple}() : copy(prior.versions)
        language=response_digest([front.catalog,d.attributes])
        reading=(;d.status,d.attributes,d.collisions,d.separators,before_reads)
        if isequal(get(versions,language,nothing),reading)
            continue
        end
        versions[language]=reading
        reopen=isnothing(prior) ? Dict{String,NamedTuple}() : copy(prior.reopen)
        for definition in intersect(keys(reopen),before_reads)
            reopen[definition]=merge(reopen[definition],(;language,status=d.status))
        end
        # Re-evaluation can add a conflict without invalidating a distinct, already separated expression.
        if !isnothing(prior) && (prior.status==:adopted ||
                prior.status in (:awaiting_independent_receipt,:externally_limited) && status!=:awaiting_independent_receipt)
            status=prior.status
        end
        origin=(;kind=:construction_residual,key=task.base_question,task.family,d.baseline,front.output,task.selector,
            receipts,source_set,scopes,status,language,versions,reopen,uses=get(something(prior,(;)),:uses,NamedTuple[]),
            qualified_uses=get(something(prior,(;)),:qualified_uses,()),
            publications=get(something(prior,(;)),:publications,NamedTuple[]),
            physical_sources=get(something(prior,(;)),:physical_sources,NamedTuple[]))
        reads=unique([task.base_question;[r.event for r in receipts];[r.before for r in receipts];before_reads;
            isnothing(old) ? String[] : old.reads])
        write_construction_owner!(knowledge,id,origin;reads,watches)
    end
    return nothing
end

function record_missing_construction_attribute!(knowledge,task,definition,missing)
    index=knowledge.dependencies
    for hit in affected_by(index;changed=(task.base_question,definition))
        r=hit.origin
        r.kind==:construction_residual && r.key==task.base_question && haskey(r.reopen,definition) || continue
        reopen=copy(r.reopen)
        reopen[definition]=merge(reopen[definition],(;status=:missing_read,events=sort!(missing)))
        old=index.owners[hit.id]
        write_construction_owner!(knowledge,hit.id,merge(r,(;reopen));reads=old.reads,watches=old.watches)
    end
end

function bind_partition_publication!(knowledge,task,partition,definition,proof,image)
    isnothing(partition) && return
    attributes=get(partition,:attributes,())
    learned=sort!(unique(a.relation for a in attributes if hasproperty(a,:relation)))
    isempty(learned) && return
    index=knowledge.dependencies
    for hit in affected_by(index;changed=(task.base_question,))
        r=hit.origin
        r.kind==:construction_residual && r.key==task.base_question &&
            r.status in (:awaiting_independent_receipt,:adopted,:externally_limited) || continue
        relevant=first(r.baseline)==:joint ? filter(a->hasproperty(a,:relation),attributes) : attributes
        matches(v)=v.status==:separated && any(columns->!isempty(columns) && all(in(columns),relevant),v.separators)
        any(matches,values(r.versions)) || continue
        all(id->get(get(r.reopen,id,(;)),:status,nothing)==:separated,learned) || continue
        factors=[(;s.id,s.request,s.before,s.column) for s in get(r,:physical_sources,()) if hasproperty(s,:proof) &&
            any(a->get(a,:relation,nothing)==s.column.definition && a.column==s.column.column && a.sort==s.column.sort,attributes)]
        published=(;definition,proof,attributes=learned,program=image.program)
        isempty(factors) || (published=merge(published,(;factors)))
        publications=get(r,:publications,())
        any(p->p.definition==definition && p.proof==proof,publications) && continue
        old=index.owners[hit.id]
        write_construction_owner!(knowledge,hit.id,merge(r,(publications=[publications;published],));
            reads=[old.reads;definition],watches=old.watches)
    end
end

function bind_method_publication!(knowledge,task,rows,definition,proof,invoked;method_dependencies=String[])
    isempty(invoked) && return
    methods=sort!(unique(invoked))
    question=task.base_question
    id="construction-method-application/"*semantic_hash([question,definition,proof,methods])
    haskey(knowledge.dependencies.owners,id) && return
    sources=sort!(residual_source_reference.(rows);by=s->s.event)
    receipts=[construction_receipt_ref(knowledge,s) for s in sources]
    origin=(;kind=:construction_method_application,key=question,task.family,receipts,
        source_set=response_digest(receipts),status=:awaiting_independent_receipt,uses=NamedTuple[],
        publications=[(;definition,proof,methods)])
    reads=[question;definition;methods;method_dependencies;[s.event for s in receipts];[s.before for s in receipts]]
    write_construction_owner!(knowledge,id,origin;reads=unique!(reads),watches=())
end

function matching_construction_publications(owner,definition,origin;head=true)
    owner.kind in (:construction_residual,:construction_method_application) && !isnothing(origin) || return ()
    return filter(get(owner,:publications,())) do p
        p.definition==definition && (head && origin.question==owner.key && origin.evidence==p.proof ||
            any(a->a.definition==p.definition && a.question==owner.key && a.evidence==p.proof,
                get(origin,:ancestor_evidence,())))
    end
end

function construction_lineage_row(problem,query,definition,question,publication)
    row=(;problem,query,definition,question,proof=publication.proof)
    return hasproperty(publication,:methods) ? merge(row,(;publication.methods)) : row
end

function freeze_construction_use_lineage(knowledge,claims)
    index=knowledge.dependencies
    lineage=NamedTuple[]
    seen=Set{NTuple{4,String}}()
    by_definition=Dict{String,Any}()
    for q in output_readers(claims), read in get(q,:output_reads,())
        origin=get(q,:qualification_origin,nothing)
        isnothing(origin) && continue
        hits=get!(()->affected_by(index;changed=(read.definition,)),by_definition,read.definition)
        for hit in hits
            hit.id in index.invalid && continue
            for published in matching_construction_publications(hit.origin,read.definition,origin;
                    head=read.definition==first(q.output_reads).definition)
                key=(hit.id,q.query_ref,read.definition,published.proof)
                key in seen && continue
                push!(seen,key)
                push!(lineage,construction_lineage_row(hit.id,q.query_ref,read.definition,hit.origin.key,published))
            end
        end
    end
    return sort!(lineage;by=r->(r.problem,r.query,r.definition,r.proof))
end

function construction_settlement_lineage(index,q,frozen)
    isnothing(frozen) || return get(frozen,q.query_ref,())
    return freeze_construction_use_lineage((;dependencies=index),[q])
end

function settle_construction_consumers!(knowledge,forecasts,checks,event,group,decision,contracts;groups)
    by_query=Dict(c.query_ref=>c for c in checks if !isnothing(c.query_ref))
    index=knowledge.dependencies
    results=NamedTuple[]
    staged=Dict{String,Vector{NamedTuple}}()
    scoped=get(decision,"scoped_use_version",0)>=2
    applications=Dict{Tuple,Vector{String}}()
    if scoped
        for e in decision["scoped_uses"].constructed
            push!(get!(Vector{String},applications,(e.query,e.definition,e.question,e.proof)),e.id)
        end
    end
    frozen = if haskey(decision,"construction_use_lineage")
        rows=Dict{String,Vector{NamedTuple}}()
        for row in decision["construction_use_lineage"]
            push!(get!(Vector{NamedTuple},rows,row.query),row)
        end
        rows
    end
    for f in forecasts, q in f.claims
        c=get(by_query,q.query_ref,nothing)
        isnothing(c) && continue
        lineage=construction_settlement_lineage(index,q,frozen)
        isempty(lineage) && continue
        q.before_ref==event["before_ref"] && q.action==event["action"] ||
            error("Construction consumer changed its frozen action")
        for reading in lineage
            owner=get(index.owners,reading.problem,nothing)
            scoped && isnothing(owner) && error("Construction lost its frozen owner")
            isnothing(owner) && continue
            r=owner.origin
            r.kind in (:construction_residual,:construction_method_application) && r.key==reading.question || continue
            publications=get(r,:publications,())
            at=findfirst(p->p.definition==reading.definition && p.proof==reading.proof,publications)
            scoped && isnothing(at) && error("Construction lost its frozen proof")
            isnothing(at) && continue
            proof=publications[at]
            get(reading,:methods,())==get(proof,:methods,()) || error("Construction method changed its frozen definition")
            independent=!isempty(r.receipts) && !isnothing(group) && confirmation_group(groups,event["event_id"])==group && all(r.receipts) do s
                !isnothing(s.cutoff) && s.cutoff<event["sequence"] && !isnothing(s.group) &&
                    confirmation_group(groups,s.event)==s.group &&
                    s.group!=group && s.event!=event["event_id"] && s.before!=event["before_ref"]
            end
            ancestors=[v for v in q.reads if v!=event["before_ref"]]
            independent &= outside_confirmation_sources(groups,event["event_id"],ancestors)
            adopted=any(p->get(p,:query_ref,nothing)==q.query_ref,decision["adopted_proofs"])
            purpose=scoped ? :prediction : adopted ? :control :
                any(k->q.query_ref in k.queries,contracts) ? :accompanying : :prediction
            training=[(;s.event,s.before,s.response,s.cutoff,s.group) for s in r.receipts]
            use=(;reading.problem,question=r.key,r.source_set,proof=proof.proof,training,reading.definition,
                q.definition_version,query=q.query_ref,purpose,
                event=event["event_id"],before=event["before_ref"],response=event["response_blob"],
                action=event["action"],cutoff=event["sequence"],c.status,independent,group)
            hasproperty(proof,:factors) && (use=merge(use,(;proof.factors)))
            hasproperty(proof,:methods) && (use=merge(use,(;proof.methods)))
            if scoped
                ids=applications[(reading.query,reading.definition,reading.question,reading.proof)]
                use=merge(use,(applications=sort!(unique(ids)),))
            end
            key=(use.event,use.query,use.definition,use.proof)
            batch=get!(Vector{NamedTuple},staged,reading.problem)
            previous=findfirst(x->(x.event,x.query,x.definition,x.proof)==key,r.uses)
            if !isnothing(previous)
                r.uses[previous]==use || error("Construction receipt replay changed a consumer")
                continue
            end
            eligible=independent && q.holds===true && q.guard=="proven"
            any(w->w.use==use,batch) || push!(batch,(;use,eligible))
        end
    end
    for id in sort!(collect(keys(staged)))
        batch=staged[id]
        isempty(batch) && continue
        owner=index.owners[id]
        r=owner.origin
        sort!(batch;by=w->(w.use.query,w.use.definition,w.use.proof))
        fresh=[w.use for w in batch]
        qualified=Set{Tuple}(get(r,:qualified_uses,()))
        for w in batch
            u=w.use
            w.eligible && push!(qualified,(u.event,u.query,u.definition,u.proof))
        end
        uses=sort!([r.uses;fresh];by=u->(u.cutoff,u.event,u.query,u.definition,u.proof))
        # This label is for discovery only. A scoped reader always consults
        # its own proof and purpose, never the problem-level label.
        statuses=Set(u.status for u in uses if (u.event,u.query,u.definition,u.proof) in qualified)
        status=:refuted in statuses ? :externally_limited : :supported in statuses ? :adopted : r.status
        origin=merge(r,(;status,uses,qualified_uses=sort!(collect(qualified))))
        reads=scoped ? owner.reads : [owner.reads;getproperty.(fresh,:event);getproperty.(fresh,:query)]
        write_construction_owner!(knowledge,id,origin;reads,watches=owner.watches)
        append!(results,fresh)
    end
    return results
end

function register_output_task!(knowledge,source_schema,model,family,root,selector,layout,sources,language;library_ready,
                               seed_batch=IdDict{Any,Any}())
    question=semantic_hash([root,selector])
    typed_requirement!(knowledge,root,(;selector,atoms=output_atoms(family)),language.output,0;key=question)
    count(s->s.readable && !isempty(s.rows),sources)>=2 || return
    bank=knowledge.constructions
    haskey(bank.tasks,question) && return
    front=typed_relation_catalog(question,language.sig,language.entries,output_atoms(family),language.output,sources;
        methods=get(language,:methods,()),share_catalog=true)
    seeds=initial_output_seeds(front,family;seed_batch)
    bank.tasks[question]=(;front,selector,role_layout=layout,root,family,model,parent=source_schema,accepted=Set{String}(),
        accepted_proofs=Set{String}(),seeds,
        inherited=Set{String}(),base_question=question,domain=knowledge.trial_scope,
        prediction_catalog_version=library_ready ? language.version : 0)
    push!(bank.queue,question)
    register_output_construction_interest!(knowledge,bank.tasks[question])
    link_construction_sources!(knowledge,bank.tasks[question])
end

function register_output_construction_interest!(knowledge,task)
    kinds=Set{String}()
    headers=Set{String}()
    for r in task.front.rules, s in [r.result;r.inputs]
        (startswith(s,"scalar/") || startswith(s,"relation/")) && push!(kinds,last(split(s,'/')))
        r.kind in (:image,:joint_image) && push!(headers,r.symbol)
    end
    space="typed-output-construction"
    watches=NamedTuple[(;kind=:interest,space,pattern=(s,)) for s in sort!(collect(kinds))]
    append!(watches,[(;kind=:interest,space,pattern=("method",header)) for header in sort!(collect(headers))])
    push!(watches,(;kind=:interest,space,pattern=("before-relation",string(task.family))))
    question=task.base_question
    sources=task.front.sources
    # The question needs the role definition. A particular result must
    # separately bind the exact occurrence it used at publication.
    role=isnothing(task.role_layout) ? String[] : String[task.selector]
    register_consumer!(knowledge.dependencies,"construction/"*question,(;kind=:typed_construction,key=question);
        reads=unique([task.parent;[s.before for s in sources];[s.event for s in sources];role]),watches)
end

# Finite calls share the construction bank. They carry a typed signature
# instead of a scene adapter, including when only one fact has arrived.
function register_output_construction!(knowledge,signature,scope::String,sources;work=128)
    construct_finite!(knowledge,signature,scope,sources;work)
end

function register_output_construction!(knowledge,schema,examples,model,library;new_roles=nothing,
                                       seed_batch=IdDict{Any,Any}())
    isempty(examples) && return
    family=first(examples).effect.family
    # The observation is retained before deciding whether any existing
    # adapter can generalize it. Unsupported readers leave an open demand.
    for x in examples
        effect=x.effect
        port=get(x,:port,nothing)
        key=semantic_hash([schema.ref,"effect",string(effect.family),length(effect.values),port])
        request=typed_requirement!(knowledge,schema.ref,(:before,:command,port),
            (effect.family,length(effect.values)),0;key)
        source=(;before=x.before_ref,x.event,port)
        get!(request.evidence,x.event,source)==source || error("Rebound observed occurrence")
    end
    length(examples)>=2 && family in (:pigment,:translation) && all(r->r.effect.family==family,examples) || return
    raw=[get(x,:expected,family==:pigment ? (last(x.effect.values),) : Tuple(x.effect.values)) for x in examples]
    length(unique(v for v in raw if !isnothing(v)))>=2 || return
    views=[public_components(x.before) for x in examples]
    selectors=sort!(collect(union((keys(open_effect_rows(family,x.effect.before,groups))
        for (x,groups) in zip(examples,views) if !isempty(x.effect.before))...)))
    bank=knowledge.constructions
    root=semantic_hash([schema.ref,string(family),[x.event for x in examples],
        [x.before_ref for x in examples],get(schema,:ports,()),get(schema,:source_proof,nothing)])
    if !haskey(bank.role_problems,root)
        bank.role_problems[root]=(;schema,examples,model)
        templates=Set(semantic_hash(shape_template(g)) for groups in views for g in groups)
        watches=[(kind=:interest,space="typed-output-roles",pattern=(s,)) for s in sort!(collect(templates))]
        register_consumer!(knowledge.dependencies,"construction-roles/"*root,(;kind=:typed_roles,key=root);
            reads=unique([schema.ref;[x.before_ref for x in examples];[x.event for x in examples]]),watches)
    end
    if isnothing(new_roles)
        if knowledge.access.role_count!=length(knowledge.role_language)
            index_partition_access!(knowledge.access,knowledge.role_language)
            knowledge.access.role_count=length(knowledge.role_language)
        end
        templates=Set(semantic_hash(shape_template(g)) for groups in views for g in groups)
        append!(selectors,sort!(unique([id for t in templates for id in access_ids(knowledge.access,"role",(object=[("parent",t)],))])))
    else
        selectors=sort!(unique(new_roles))
    end
    windows=construction_windows.(examples)
    language=nothing
    for selector in selectors
        layout=get(knowledge.role_language,selector,nothing)
        if !isnothing(layout)
            layout=live_role_occurrence(knowledge.dependencies,selector,layout)
            isnothing(layout) && continue
        end
        sources=map(zip(examples,views,raw,windows)) do (x,groups,expected,observed_windows)
            bound=x.effect.before
            other=isempty(bound) ? nothing : selected_before_role(selector,bound,groups;layout)
            rows=isnothing(other) ? NTuple{5,Int}[] : [(anchor(bound)...,anchor(other)...,Int(first(other)[3]))]
            interface_rows=isnothing(other) ? nothing : [interface_component_count(other,groups)]
            pattern=get(x,:pattern,nothing)
            readable=isnothing(pattern) || pattern.boundary==:continuous && all(w->w.alignment==:aligned,pattern.windows)
            prior=get(x,:prior,nothing)
            domain=isnothing(prior) ? nothing : trial_domain(prior.observation)
            (;before=x.before_ref,x.event,domain,rows,interface_rows,expected,readable,pattern,phase=:final,
                role=semantic_hash(bound),operand=bound,command=get(x,:command,nothing),observed_windows,
                residual_sources=[r for r in get(schema,:residual_sources,()) if r["consumer_event"]==x.event &&
                    r["port"]==get(x,:port,nothing)],previous_action=get(x,:previous_action,nothing),
                cutoff=isnothing(get(x,:result,nothing)) ? nothing : get(x.result.event,"sequence",nothing))
        end
        count(s->s.readable && !isempty(s.rows),sources)>=2 || continue
        haskey(bank.tasks,semantic_hash([root,selector])) && continue
        isnothing(language) && (language=output_construction_language(family,library;access=knowledge.access))
        register_output_task!(knowledge,schema.ref,model,family,root,selector,layout,sources,language;
            seed_batch,library_ready=!isnothing(library))
    end
end

function output_verdict(t,expected)
    (!t.enumerated || !t.domain_complete || isnothing(t.completion_ref)) && return :unknown
    return length(t.rows)==1 && haskey(t.rows,expected) ? :supported : :refuted
end

function judge_constructed_output(image,sources)
    supported,refuted,unknown,errors=String[],String[],String[],String[]
    for source in sources
        if !source.readable || isempty(source.rows) || isnothing(source.expected)
            push!(unknown,source.event)
            continue
        end
        t=try
            evaluate_relation_effect(image,source.rows,source.before;previous_action=get(source,:previous_action,nothing),interface_rows=get(source,:interface_rows,nothing))
        catch ex
            ex isa OverflowError || rethrow()
            push!(errors,source.event)
            continue
        end
        verdict=output_verdict(t,source.expected)
        push!(verdict==:supported ? supported : verdict==:refuted ? refuted : unknown,source.event)
    end
    return (;supported,refuted,unknown,errors)
end

"""Only the built-in image generated from a family may be deferred. A
program name alone cannot distinguish a learned image from its base."""
struct PendingBaseImage
    family::Symbol
    version::Int
    digest::String
end

const BASE_OUTPUT_IMAGES=(lock=ReentrantLock(), by_family=Dict{Symbol,NamedTuple}())
base_image_digest(image)=semantic_hash((image.program,image.signature))

function initial_output_seeds(front,family;seed_batch=IdDict{Any,Any}())
    if !isempty(front.library)
        # Initial tasks see the entire declared vocabulary. Only a reopened
        # task filters against previously tested programs and fresh entries.
        # The cache dies with this registration batch. Each task owns a
        # separate queue, its evidence, generation paths and withdrawal state.
        seeds=NamedTuple[]
        prior=length(seed_batch)
        candidates=output_catalog_candidates!(seed_batch,front,family)
        count_work!(length(seed_batch)==prior ? "initial_output_catalog_reuses" : "initial_output_catalog_builds")
        pending=0
        for row in candidates
            image=row.image
            if !isnothing(row.pending)
                pending+=1
                push!(seeds,row.pending)
            elseif hasproperty(image,:catalog_template)
                push!(seeds,(;signature=deepcopy(image.signature),image.program,image.library))
            else
                # Match the eager constructor's aliasing. A fresh vector of
                # selected definitions still points into this task's library.
                push!(seeds,merge(deepcopy(image),(library=copy(image.library),)))
            end
        end
        pending>0 && count_work!("initial_output_predictions_deferred",pending)
        return seeds
    end
    template=lock(BASE_OUTPUT_IMAGES.lock) do
        get!(BASE_OUTPUT_IMAGES.by_family,family) do
            base=compile_relation_effect(family)
            pending_base=PendingBaseImage(family,1,base_image_digest(base))
            (;base.signature,recipe=(;base.program,pending_base))
        end
    end
    # Keep the original collision check. The merge appends to the two
    # directories only. No dictionary reachable from a template escapes.
    sig=copy(front.signature)
    for field in ("sorts","operators")
        sig[field]=copy(sig[field])
    end
    merge_semantic_signature!(sig,template.signature)
    return NamedTuple[template.recipe]
end

# Only catalog-generated scalar calls share an unexecuted signature. The
# template is data, not an observed answer or a permission to use the method.
catalog_image_digest(family,image)=semantic_hash(["typed-output-template-v1",String(family),
    image.program,image.signature,image.library])

include("DeferredPredictions.jl")

function take_output_seed!(task,prediction_batch=nothing)
    seed=first(task.seeds)
    if hasproperty(seed,:pending_prediction)
        image=expand_prediction(task,seed,prediction_batch)
        popfirst!(task.seeds)
        return image
    end
    if hasproperty(seed,:catalog_template)
        keys(seed) in ((:signature,:program,:library,:catalog_template),
            (:signature,:program,:library,:catalog_template,:generation_paths)) &&
            !isempty(seed.library) && seed.library===task.front.library &&
            seed.catalog_template==catalog_image_digest(task.family,seed) ||
            error("Incompatible queued catalog image")
        # Give the evaluator a private signature, as with an eagerly generated
        # candidate. Keep the precise local proof paths, including withdrawals.
        image=(;signature=deepcopy(seed.signature),seed.program,seed.library)
        hasproperty(seed,:generation_paths) && (image=merge(image,(;seed.generation_paths)))
        popfirst!(task.seeds)
        return image
    end
    token=get(seed,:pending_base,nothing)
    token isa PendingBaseImage || return popfirst!(task.seeds)
    token.family===task.family && token.version==1 &&
        keys(seed) in ((:program,:pending_base),(:program,:pending_base,:generation_paths)) ||
        error("Incompatible deferred base image")
    base=compile_relation_effect(token.family)
    seed.program==base.program && token.digest==base_image_digest(base) ||
        error("Deferred base image changed")
    image=(;base...,library=Dict{String,Any}[])
    hasproperty(seed,:generation_paths) && (image=merge(image,(;seed.generation_paths)))
    popfirst!(task.seeds)
    return image
end

function output_construction_seeds(front,family)
    # The existing geometric hypothesis supplies witnessed input expressions. A
    # learned scalar may consume them at any compatible port of the joint head.
    base=compile_relation_effect(family)
    signature=deepcopy(front.signature)
    merge_semantic_signature!(signature,base.signature)
    ops=Dict(op["symbol"]=>op for op in base.signature["operators"])
    body=decode_program(base.program,first(registry_from(base.signature,[])))
    d=ops[body["operator"]]["descriptor"]["layout"]
    head=d["head"]
    params=d["parameter_sorts"]
    atom=registered_pattern(only(body["args"]))
    binding=(term=atom,sort=ops[atom.name]["output"])
    seeds=NamedTuple[(;signature=base.signature,program=base.program,library=Dict{String,Any}[])]
    registry,defs=registry_from(signature,front.library)
    for entry in front.library
        ref=entry["stable_id"]
        if scene_prediction_definition(defs[ref],registry)
            parent=wire_call(ref,[wire_slot(0)])
            vocabulary=construction_vocabulary(signature,front.library,[parent])
            push!(seeds,(;vocabulary...,program=wire_text(parent),prediction_probe=ref))
        else
            vocabulary=before_residual_vocabulary(signature,front.library,ref,family)
            isnothing(vocabulary) || push!(seeds,(;vocabulary...,attribute_probe=ref))
        end
    end
    for entry in front.library
        ref=entry["stable_id"]
        is_scalar_definition(ref,registry,defs) || continue
        def=defs[ref]
        pool=[head;[wire_parameter(i-1) for i in eachindex(params)]]
        choices=[[w for w in pool if wire_sort(w,registry;params)==t] for t in def["parameter_sorts"]]
        any(isempty,choices) && continue
        # Leave the full Cartesian enumeration to the resumable grammar.
        for port in eachindex(head)
            first(front.output[port])==def["result_sort"] || continue
            args=[head[port] in terms ? head[port] : first(terms) for terms in choices]
            modified=copy(head)
            modified[port]=wire_call(ref,args)
            sig=deepcopy(signature)
            q=expected_rows_operator!(sig,[binding],front.output,modified,d["constraint"];library=front.library)
            push!(seeds,(;signature=sig,program=render_term(q.term),library=front.library))
        end
    end
    return seeds
end

function output_row_residual(columns,baseline,expected)
    return Tuple(map(columns,collect(baseline),collect(expected)) do (sort,_),predicted,actual
        sort=="Integer" ? Base.Checked.checked_sub(actual,predicted) : actual==predicted ? nothing : actual
    end)
end

function residual_output_head!(signature,columns,baseline,residual)
    return map(columns,baseline,collect(residual)) do (sort,_),wire,correction
        if sort=="Integer" && correction!=0
            add=pure_scalar_operator!(signature,"add",["Integer","Integer"])
            return wire_call(add,[wire,wire_const(sort,correction)])
        end
        return sort=="Color" && !isnothing(correction) ? wire_const(sort,correction) : wire
    end
end

residual_sources_readable(sources) = length(sources)>=2 && allunique(s.event for s in sources) &&
    all(s->s.readable && length(s.rows)==1 && !isnothing(s.expected) && !isnothing(s.command),sources)

function constant_residual_seeds(base,operand,output,baseline,residual)
    all((isnothing(v) || sort=="Integer" && v==0) for (v,(sort,_)) in zip(residual,output)) &&
        return NamedTuple[]
    signature=deepcopy(base.signature)
    library=get(base,:library,Dict{String,Any}[])
    ints=[(v,) for (v,(sort,_)) in zip(residual,output) if sort=="Integer"]
    merge_semantic_signature!(signature,typed_motion_signature(ints))
    head=residual_output_head!(signature,output,baseline,residual)
    yes=pure_scalar_operator!(signature,"true",String[])
    typed=expected_rows_operator!(signature,[operand],output,head,wire_call(yes,[]);library)
    return [(;signature,program=render_term(typed.term),library)]
end

function corrected_prediction_seeds(front,image,forecasts;required_attribute=nothing,diagnostics=nothing)
    baseline=(image.prediction_probe,)
    if !residual_sources_readable(front.sources) || !all(s->haskey(forecasts,s.event),front.sources)
        residual_diagnostic!(diagnostics,baseline,:missing_read)
        return NamedTuple[]
    end
    registry,_=registry_from(image.signature,image.library)
    parent=decode_program(image.program,registry)
    parent_sort=registry[image.prediction_probe]["output"]
    query_columns(image.signature,parent_sort)==front.output || return NamedTuple[]
    residuals=try
        [output_row_residual(front.output,forecasts[s.event],s.expected) for s in front.sources]
    catch ex
        ex isa OverflowError || rethrow()
        residual_diagnostic!(diagnostics,baseline,:overflow)
        return NamedTuple[]
    end
    if !allequal(residuals)
        return conditioned_residual_outputs(front,image,residuals;forecasts,required_attribute,diagnostics)
    end
    isnothing(required_attribute) || return NamedTuple[]
    operand=(term=registered_pattern(parent),sort=parent_sort)
    baseline=wire_parameter.(0:length(front.output)-1)
    return constant_residual_seeds(image,operand,front.output,baseline,first(residuals))
end

function joint_integer_head!(signature,groups,rows,answers,port)
    operations=(("add",Base.Checked.checked_add),("subtract",Base.Checked.checked_sub),
        ("multiply",Base.Checked.checked_mul))
    for (operation,calculate) in operations, a in eachindex(groups), b in a+1:length(groups),
            left in groups[a], right in groups[b], (i,j) in ((left,right),(right,left))
        matched=try
            all(calculate(r[i],r[j])==answer[port] for (r,answer) in zip(rows,answers))
        catch ex
            ex isa OverflowError || rethrow()
            false
        end
        matched || continue
        op=pure_scalar_operator!(signature,operation,["Integer","Integer"])
        return wire_call(op,[wire_parameter(i-1),wire_parameter(j-1)])
    end
    return nothing
end

function measured_joint_prediction_head!(signature,output,headers,inputs,answers)
    offsets=cumsum([0;length.(headers)])
    rows=[Tuple(v for row in values for v in row) for values in inputs]
    head=Dict{String,Any}[]
    for (port,(sort,_)) in enumerate(output)
        groups=[findall(c->first(c)==sort,header) .+ offsets[i] for (i,header) in pairs(headers)]
        matching=reduce(vcat,groups)
        matched=findfirst(j->all(r[j]==y[port] for (r,y) in zip(rows,answers)),matching)
        if isnothing(matched)
            sort=="Integer" || return nothing
            term=joint_integer_head!(signature,groups,rows,answers,port)
            isnothing(term) && return nothing
            push!(head,term)
        else
            push!(head,wire_parameter(matching[matched]-1))
        end
    end
    return head
end

function joint_residual_inputs(headers,parents,inputs,answers,baseline;before=())
    attributes=NamedTuple[]
    for (i,header) in pairs(headers)
        i==baseline && isempty(before) && continue
        for (k,(sort,_)) in pairs(header)
            attribute=(;definition=parents[i],column=k-1,sort)
            push!(attributes,(;attribute,values=[rows[i][k] for rows in inputs]))
        end
    end
    append!(attributes,before)
    residuals=[output_row_residual(headers[baseline],rows[baseline],answer)
        for (rows,answer) in zip(inputs,answers)]
    return (;attributes,residuals)
end

function joint_residual_image(signature,library,operands,output,headers,parents,baseline,partition)
    sig=deepcopy(signature)
    offsets=cumsum([0;length.(headers)])
    head_base=wire_parameter.(offsets[baseline] .+ (0:length(output)-1))
    positions=Dict(p=>offsets[i] for (i,p) in pairs(parents))
    relations=unique(a.relation for a in partition.attributes if hasproperty(a,:relation))
    if !isempty(relations)
        operands=copy(operands)
        registry,_=registry_from(sig,library)
        width=last(offsets)
        for ref in relations
            operand=(term=Call(ref,Slot(0)),sort=registry[ref]["output"])
            push!(operands,operand)
            positions[ref]=width
            width+=length(query_columns(sig,operand.sort))
        end
    end
    ports=[(;column=positions[residual_attribute_source(a)]+a.column,a.sort) for a in partition.attributes]
    (;head,constraint)=residual_class_expressions!(sig,output,head_base,ports,partition.cases)
    image=expected_rows_operator!(sig,operands,output,head,constraint;library,joint=isempty(relations),
        unique_before=!isempty(relations))
    info=partition.information
    scores=(;before=string(info.before),after=string(info.after),recovered=string(info.recovered))
    input_partition=(;version=isempty(relations) ? 4 : 7,baseline=parents[baseline],partition.attributes,
        partition.cases,information=scores,partition.minimality)
    return (;signature=sig,library,program=render_term(image.term),input_partition)
end

function joint_residual_images(signature,library,operands,output,headers,parents,inputs,sources;before=(),diagnostics=nothing)
    images=NamedTuple[]
    answers=getproperty.(sources,:expected)
    for i in eachindex(headers)
        headers[i]==output || continue
        residual=try
            joint_residual_inputs(headers,parents,inputs,answers,i;before)
        catch ex
            ex isa OverflowError || rethrow()
            residual_diagnostic!(diagnostics,(parents[i],Tuple(parents)),:overflow)
            continue
        end
        result=measured_residual_partitions(sources,residual.attributes,residual.residuals)
        residual_partition_diagnostic!(diagnostics,(parents[i],Tuple(parents)),residual.attributes,result)
        for partition in result.partitions
            all(a->a.attribute in partition.attributes,before) || continue
            push!(images,joint_residual_image(signature,library,operands,output,headers,parents,i,partition))
        end
    end
    return images
end

function joint_prediction_seeds(front;required=nothing,required_attribute=nothing,parents_in_scope=nothing,diagnostics=nothing)
    sources=front.sources
    if !residual_sources_readable(sources)
        residual_diagnostic!(diagnostics,(:joint,),isempty(sources) ? :empty : :missing_read)
        return NamedTuple[]
    end
    events=getproperty.(sources,:event)
    answers=getproperty.(sources,:expected)
    call(id)=wire_call(id,[wire_slot(0)])
    registry,definitions=registry_from(front.signature,front.library)
    available=Dict{String,Vector{Tuple}}()
    for entry in front.library
        id=entry["stable_id"]
        isnothing(parents_in_scope) || id in parents_in_scope || continue
        scene_prediction_definition(entry["definition"],registry) || continue
        tested=get(front.tested,wire_text(call(id)),(;))
        readings=get(tested,:forecasts,nothing)
        isnothing(readings) && continue
        all(in(keys(readings)),events) || continue
        available[id]=Tuple[readings[e] for e in events]
    end
    if length(available)<2 || (!isnothing(required) && !haskey(available,required))
        residual_diagnostic!(diagnostics,(:joint,),:missing_parent_read)
        return NamedTuple[]
    end
    if !isnothing(parents_in_scope) && length(available)!=length(parents_in_scope)
        residual_diagnostic!(diagnostics,(:joint,parents_in_scope),:missing_parent_read)
        return NamedTuple[]
    end
    names=sort!(collect(keys(available)))
    before=residual_before_attributes(sources,measured_before_relations(front))
    actions=[action_key(s.command) for s in sources]
    predicted_rows=[Tuple(available[name][i] for name in names) for i in eachindex(events)]
    context=residual_input_rows(before,length(events))
    fine=[(r...,c...) for (r,c) in zip(predicted_rows,context)]
    seeds=NamedTuple[]
    result=residual_input_partitions(fine,answers)
    vocabulary=[[(;definition,column=0,sort="Prediction") for definition in names];getproperty.(before,:attribute)]
    projections=[(;attributes=[vocabulary[i] for i in r.columns]) for r in result.partitions
        if count(i->i<=length(names),r.columns)>=2]
    residual_partition_diagnostic!(diagnostics,(:joint,Tuple(names)),[(;attribute) for attribute in vocabulary],
        (;partitions=projections,collisions=measured_residual_collisions(result.collisions,sources,answers)))
    for (;columns) in result.partitions
        indices=[i for i in columns if i<=length(names)]
        length(indices)>=2 || continue
        parents=names[indices]
        isnothing(required) || required in parents || continue
        selected=[before[i-length(names)] for i in columns if i>length(names)]
        isnothing(required_attribute) || any(a->a.attribute.relation==required_attribute,selected) || continue
        inputs=[Tuple(row[i] for i in indices) for row in predicted_rows]
        selected_rows=[Tuple(row[i] for i in columns) for row in fine]
        distinctions=isempty(selected) ? input_distinction_events(events,selected_rows,answers) :
            input_distinction_events(events,selected_rows,answers;actions)
        isnothing(distinctions) && continue
        roots=call.(parents)
        before_roots=call.(unique(a.attribute.relation for a in selected))
        (;signature,library)=construction_vocabulary(front.signature,front.library,[roots;before_roots])
        sorts=[definitions[id]["result_sort"] for id in parents]
        headers=[query_columns(signature,sort) for sort in sorts]
        operands=[(term=registered_pattern(w),sort) for (w,sort) in zip(roots,sorts)]
        head=isempty(selected) ? measured_joint_prediction_head!(signature,front.output,headers,inputs,answers) : nothing
        if isnothing(head)
            append!(seeds,joint_residual_images(signature,library,operands,front.output,headers,parents,inputs,sources;
                before=selected,diagnostics))
        else
            yes=pure_scalar_operator!(signature,"true",String[])
            compiled=expected_rows_operator!(signature,operands,front.output,head,wire_call(yes,[]);library,joint=true)
            push!(seeds,(;signature,library,program=render_term(compiled.term)))
        end
    end
    return seeds
end

function reopened_joint_parent_scopes(knowledge,task,attribute)
    scopes=Tuple[]
    for hit in affected_by(knowledge.dependencies;changed=(task.base_question,attribute))
        r=hit.origin
        r.kind==:construction_residual && r.key==task.base_question && haskey(r.reopen,attribute) || continue
        length(r.baseline)==2 && last(r.baseline) isa Tuple || continue
        push!(scopes,last(r.baseline))
    end
    return sort!(unique!(scopes))
end

residual_attribute_source(a) = hasproperty(a,:relation) ? a.relation : hasproperty(a,:definition) ? a.definition : a.atom

function residual_class_expressions!(signature,columns,baseline,ports,cases)
    integers=Int[v for c in cases for (v,p) in zip(c.values,ports) if p.sort=="Integer"]
    append!(integers,[v for c in cases for (v,(sort,_)) in zip(c.residual,columns) if sort=="Integer"])
    merge_semantic_signature!(signature,typed_motion_signature([(n,) for n in integers]))
    equalities=[pure_scalar_operator!(signature,"equal",fill(p.sort,2)) for p in ports]
    both=pure_scalar_operator!(signature,"and",["Boolean","Boolean"])
    either=pure_scalar_operator!(signature,"or",["Boolean","Boolean"])
    tests=map(cases) do c
        comparisons=[wire_call(eq,[wire_parameter(p.column),wire_const(p.sort,v)])
            for (p,eq,v) in zip(ports,equalities,c.values)]
        foldl((a,b)->wire_call(both,[a,b]),comparisons)
    end
    constraint=foldl((a,b)->wire_call(either,[a,b]),tests)
    branch_heads=[residual_output_head!(signature,columns,baseline,c.residual) for c in cases]
    head=map(eachindex(columns)) do i
        sort=first(columns[i])
        answers=[branch[i] for branch in branch_heads]
        allequal(answers) && return first(answers)
        choose=pure_scalar_operator!(signature,"choose",["Boolean",sort,sort])
        return foldr(eachindex(answers)[1:end-1];init=last(answers)) do j,otherwise
            wire_call(choose,[tests[j],answers[j],otherwise])
        end
    end
    return (;head,constraint)
end

function residual_output_image(base,columns,measured;catalog=base)
    (;attributes,cases,information,minimality)=measured
    signature=deepcopy(base.signature)
    library=get(base,:library,Dict{String,Any}[])
    relations=unique(a.relation for a in attributes if hasproperty(a,:relation))
    if !isempty(relations)
        dependencies=construction_vocabulary(catalog.signature,catalog.library,
            [wire_call(ref,[wire_slot(0)]) for ref in relations])
        merge_semantic_signature!(signature,dependencies.signature)
        library=unique(e->e["stable_id"],[library;dependencies.library])
    end
    registry,_=registry_from(signature,library)
    body=decode_program(base.program,registry)
    op=registry[body["operator"]]
    parent=get(base,:prediction_probe,nothing)
    if isnothing(parent)
        operands=[(term=registered_pattern(only(body["args"])),sort=only(op["inputs"]))]
        baseline=op["descriptor"]["layout"]["head"]
        atom=registry[only(body["args"])["operator"]]["descriptor"]["layout"]["name"]
        offsets=Dict(atom=>0)
        width=length(op["descriptor"]["layout"]["parameter_sorts"])
    else
        operands=[(term=registered_pattern(body),sort=op["output"])]
        baseline=wire_parameter.(0:length(columns)-1)
        offsets=Dict(parent=>0)
        width=length(columns)
    end
    for atom in unique(residual_attribute_source(a) for a in attributes)
        haskey(offsets,atom) && continue
        operand=if atom in relations
            (term=Call(atom,Slot(0)),sort=registry[atom]["output"])
        else
            header=if atom=="open-role-pair"
                output_input_columns(:translation)
            elseif atom==BEFORE_ROLE_ORDER
                ROLE_ORDER_COLUMNS
            else
                fill(("Integer","before"),atom=="interface-component-count" ? 3 : 1)
            end
            relation_atom!(signature,atom,header)
        end
        push!(operands,operand)
        offsets[atom]=width
        width+=length(query_columns(signature,operand.sort))
    end
    ports=[(;column=offsets[residual_attribute_source(a)]+a.column,a.sort) for a in attributes]
    (;head,constraint)=residual_class_expressions!(signature,columns,baseline,ports,cases)
    image=expected_rows_operator!(signature,operands,columns,head,constraint;library,unique_before=!isempty(relations))
    scores=(;before=string(information.before),after=string(information.after),recovered=string(information.recovered))
    partition=if !isempty(relations)
        (;version=6,attributes,cases,information=scores)
    elseif any(a->get(a,:atom,nothing)==BEFORE_ROLE_ORDER,attributes)
        (;version=5,attributes,cases,information=scores)
    elseif !isnothing(parent)
        (;version=3,attributes,cases,information=scores)
    elseif length(attributes)==1
        (;version=1,attribute=only(attributes),cases=[(;value=only(c.values),c.residual) for c in cases],information=scores)
    else
        (;version=2,attributes,cases,information=scores)
    end
    return (;signature,program=render_term(image.term),library,input_partition=merge(partition,(;minimality)))
end

function scan_residual_cells(fine,residuals,columns)
    cells=Dict{Tuple,Int}()
    for (i,row) in pairs(fine)
        key=Tuple(row[j] for j in columns)
        first_seen=get!(cells,key,i)
        residuals[first_seen]==residuals[i] || return (;cells,conflict=(fine[first_seen],row))
    end
    return (;cells,conflict=nothing)
end

"""Find minimal separating projections or retain all readings of each conflicting full input."""
function residual_input_partitions(fine,residuals)
    length(fine)==length(residuals) || throw(ArgumentError("Unpaired residual sources"))
    collisions=NamedTuple[]
    isempty(fine) && return (;partitions=NamedTuple[],collisions)
    width=length(first(fine))
    all(row->length(row)==width,fine) || throw(ArgumentError("Inconsistent residual input width"))
    groups=Dict{Tuple,Dict{Tuple,Vector{Int}}}()
    for (position,(input,outcome)) in enumerate(zip(fine,residuals))
        outcomes=get!(Dict{Tuple,Vector{Int}},groups,input)
        push!(get!(Vector{Int},outcomes,outcome),position)
    end
    for (input,outcomes) in groups
        length(outcomes)>1 && push!(collisions,(;input,outcomes))
    end
    isempty(collisions) || return (;partitions=NamedTuple[],collisions)
    queue=[BitSet()]
    seen=Set(queue)
    sufficient=NamedTuple[]
    next=1
    while next<=length(queue)
        columns=queue[next]
        next+=1
        any(parent->issubset(parent.columns,columns),sufficient) && continue
        (;cells,conflict)=scan_residual_cells(fine,residuals,columns)
        if isnothing(conflict)
            push!(sufficient,(;columns,cells))
            continue
        end
        # Every sufficient extension must distinguish these two readings.
        # Visit only attributes that do so, in increasing projection size.
        left,right=conflict
        for j in eachindex(left)
            left[j]==right[j] && continue
            child=union(columns,BitSet([j]))
            child in seen && continue
            push!(seen,child)
            push!(queue,child)
        end
    end
    return (;partitions=sufficient,collisions)
end

function residual_source_attributes(sources,output;parent=nothing,forecasts=nothing,before=())
    function source_columns(source,rows,sorts)
        return [(;attribute=(;source...,column=i-1,sort),values=[r[i] for r in rows]) for (i,sort) in enumerate(sorts)]
    end
    quantity=get(first(sources),:numeric_scope,nothing)
    family=isnothing(quantity) ? :translation : Symbol(response_field(quantity,:family))
    attributes=NamedTuple[source_columns((;atom=primary_output_atom(family)),only.(getproperty.(sources,:rows)),
        first.(output_input_columns(family)))...]
    if all(s->!isnothing(s.previous_action),sources)
        append!(attributes,source_columns((;atom="before-public-action"),[(s.previous_action,) for s in sources],["Integer"]))
    end
    if all(s->!isnothing(s.interface_rows) && length(s.interface_rows)==1,sources)
        append!(attributes,source_columns((;atom="interface-component-count"),[only(s.interface_rows) for s in sources],fill("Integer",3)))
    end
    if !isnothing(parent)
        append!(attributes,source_columns((;definition=parent),[forecasts[s.event] for s in sources],first.(output)))
    end
    if !quantity_output(family)
        orders=[role_pair_order(only(s.rows)) for s in sources]
        append!(attributes,source_columns((;atom=BEFORE_ROLE_ORDER),orders,first.(ROLE_ORDER_COLUMNS)))
    end
    append!(attributes,residual_before_attributes(sources,before))
    return attributes
end

function residual_before_attributes(sources,before)
    attributes=NamedTuple[]
    for r in before, (i,(sort,_)) in pairs(r.header)
        sort in ("Integer","Color") || continue
        attribute=(;relation=r.definition,column=i-1,sort)
        push!(attributes,(;attribute,values=[r.readings[s.event][i] for s in sources]))
    end
    return attributes
end

residual_input_rows(attributes,n) = [Tuple(a.values[i] for a in attributes) for i in 1:n]

function measured_residual_partition(sources,attributes,fine,residuals,columns,cells)
    # Leave event-sized lookup tables to the ordinary grammar.
    1<length(cells)<length(sources) || return nothing
    rows=[(;s.event,weight=1,action=action_key(s.command),fine=f,old=0,
        refined=Tuple(f[j] for j in columns),output=residual) for (s,f,residual) in zip(sources,fine,residuals)]
    information=input_partition_information(rows)
    information.recovered>information.tolerance || return nothing
    minimality=residual_omission_witnesses(getproperty.(rows,:event),getproperty.(rows,:refined),
        residuals,getproperty.(rows,:action))
    isnothing(minimality) && return nothing
    cases=[(;values,residual=residuals[cells[values]]) for values in sort!(collect(keys(cells)))]
    return (;attributes=[attributes[j].attribute for j in columns],cases,information,minimality)
end

function measured_residual_partitions(sources,attributes,residuals)
    fine=residual_input_rows(attributes,length(sources))
    candidates=NamedTuple[]
    (;partitions,collisions)=residual_input_partitions(fine,residuals)
    for (;columns,cells) in partitions
        candidate=measured_residual_partition(sources,attributes,fine,residuals,columns,cells)
        isnothing(candidate) || push!(candidates,candidate)
    end
    sort!(candidates;by=c->(-c.information.recovered,length(c.attributes),length(c.cases),
        Tuple((residual_attribute_source(a),a.column) for a in c.attributes)))
    return (;partitions=candidates,collisions=measured_residual_collisions(collisions,sources,residuals))
end

function residual_source_reference(source)
    operand=get(source,:operand,nothing)
    binding=get(source,:role,nothing)
    geometry=isempty(construction_operand_points(operand)) ? binding : Tuple(shape_template(collect(ColorCell,operand)))
    return (;source.event,source.before,command=source.command,actual=source.expected,
        cutoff=get(source,:cutoff,nothing),domain=get(source,:domain,nothing),phase=get(source,:phase,:final),
        binding,geometry)
end

function measured_residual_collisions(collisions,sources,residuals)
    measured=map(collisions) do collision
        positions=sort!([i for group in values(collision.outcomes) for i in group];by=i->sources[i].event)
        rows=[merge(residual_source_reference(sources[i]),(;outcome=residuals[i])) for i in positions]
        scopes=Dict{Tuple,Vector{NamedTuple}}()
        for row in rows
            key=(action_key(row.command),row.domain,row.phase,row.geometry)
            push!(get!(Vector{NamedTuple},scopes,key),row)
        end
        groups=sort!(collect(values(scopes));by=g->first(g).event)
        comparable=[g for g in groups if !isnothing(first(g).domain) && !isnothing(first(g).geometry) &&
            !allequal(r.outcome for r in g)]
        (;collision.input,rows,comparable,uncomparable=length(groups)>1 || any(r->isnothing(r.domain),rows))
    end
    return sort!(measured;by=r->first(r.rows).event)
end

function residual_diagnostic!(diagnostics,baseline,status;attributes=(),collisions=(),separators=())
    isnothing(diagnostics) || push!(diagnostics,(;baseline,status,attributes,collisions,separators))
    return nothing
end

function residual_partition_diagnostic!(diagnostics,baseline,attributes,result)
    status=!isempty(result.collisions) ? :conflict : isempty(result.partitions) ? :no_candidate : :separated
    separators=[get(p,:attributes,()) for p in result.partitions]
    return residual_diagnostic!(diagnostics,baseline,status;attributes=Tuple(a.attribute for a in attributes),
        collisions=result.collisions,separators)
end

function measured_before_relations(front)
    readings=NamedTuple[]
    hasproperty(front,:library) || return readings
    for e in sort!(copy(front.library);by=e->e["stable_id"])
        definition=e["stable_id"]
        program=wire_text(wire_call(definition,[wire_slot(0)]))
        tested=get(front.tested,program,(;))
        get(tested,:attribute_probe,nothing)==definition || continue
        all(s->haskey(tested.forecasts,s.event),front.sources) || continue
        header=before_residual_header(front.signature,e["definition"])
        isnothing(header) || push!(readings,(;definition,header,readings=tested.forecasts))
    end
    return readings
end

function conditioned_residual_outputs(front,base,residuals;forecasts=nothing,required_attribute=nothing,diagnostics=nothing)
    sources=front.sources
    before=measured_before_relations(front)
    attributes=residual_source_attributes(sources,front.output;parent=get(base,:prediction_probe,nothing),forecasts,before)
    result=measured_residual_partitions(sources,attributes,residuals)
    residual_partition_diagnostic!(diagnostics,(get(base,:prediction_probe,base.program),),attributes,result)
    return [residual_output_image(base,front.output,c;catalog=front)
        for c in result.partitions if isnothing(required_attribute) ||
            any(a->get(a,:relation,nothing)==required_attribute,c.attributes)]
end

function base_output_residuals(family,columns,sources)
    base=compile_relation_effect(family)
    registry,definitions=registry_from(base.signature,[])
    body=decode_program(base.program,registry)
    op=registry[body["operator"]]
    head=op["descriptor"]["layout"]["head"]
    residuals=map(sources) do s
        row=only(s.rows)
        baseline=[evaluate_pure_scalar_wire(wire,row,registry,definitions) for wire in head]
        output_row_residual(columns,baseline,s.expected)
    end
    operand=(term=registered_pattern(only(body["args"])),sort=only(op["inputs"]))
    return (;base,operand,head,residuals)
end

"""Propose a typed output whose existing expression has a shared residual within each observed input class."""
function residual_output_seeds(front,family;required_attribute=nothing,diagnostics=nothing)
    # A comparison uses the full original source population. The existing
    # grammar can still evaluate candidates when some sources have open reads.
    if !residual_sources_readable(front.sources)
        residual_diagnostic!(diagnostics,(:base,family),isempty(front.sources) ? :empty : :missing_read)
        return NamedTuple[]
    end
    (;base,operand,head,residuals)=try
        base_output_residuals(family,front.output,front.sources)
    catch ex
        ex isa OverflowError || rethrow()
        residual_diagnostic!(diagnostics,(:base,family),:overflow)
        return NamedTuple[]
    end
    if allequal(residuals)
        isnothing(required_attribute) && quantity_output(family) || return NamedTuple[]
        return constant_residual_seeds(base,operand,front.output,head,first(residuals))
    end
    return conditioned_residual_outputs(front,base,residuals;required_attribute,diagnostics)
end

# A publication can wake thousands of questions about the same read-only
# grammar. Share only its derivations within this publication. The identity
# key includes both frozen directories and the ordered output ports. A new
# catalog, including one rebuilt from disk, gets its own preparation.
function output_catalog_candidates!(batch,front,family)
    key=(family,front.signature,front.library,Tuple(front.output))
    return get!(batch,key) do
        map(output_construction_seeds(front,family)) do image
            if keys(image)==(:signature,:program,:library) && image.library===front.library && !isempty(image.library)
                image=merge(image,(;catalog_template=catalog_image_digest(family,image)))
            end
            pending=hasproperty(image,:prediction_probe) ? pending_prediction(family,image) : nothing
            (;image,pending,used=Ref{Union{Nothing,Vector{String}}}(nothing))
        end
    end
end

function staged_output_seeds!(batch,front,family,fresh)
    candidates=output_catalog_candidates!(batch,front,family)
    new_probe=any(row->output_probe(row.image) in fresh,candidates)
    seeds=NamedTuple[]
    for (;image,pending,used) in candidates
        probe=output_probe(image)
        if new_probe && !isnothing(probe)
            probe in fresh || !hasproperty(get(front.tested,image.program,(;)),:forecasts) || continue
        else
            haskey(front.tested,image.program) && continue
            if isnothing(used[])
                root=decode_program(image.program,first(registry_from(image.signature,image.library)))
                entries=construction_vocabulary(image.signature,image.library,[root]).library
                used[]=String[e["stable_id"] for e in entries]
            end
            any(in(fresh),used[]) || continue
        end
        if !isnothing(pending)
            push!(seeds,pending)
        else
            push!(seeds,hasproperty(image,:catalog_template) ? image : deepcopy(image))
        end
    end
    # Read the definition which reopened this problem before missing peers.
    new_probe && sort!(seeds;by=image->output_probe(image) ∉ fresh)
    return seeds
end

function stage_output_catalog!(knowledge,original,language,introduced;batch=IdDict{Any,Any}())
    registered=Set(e["stable_id"] for e in language.entries)
    methods=get(language,:methods,())
    any(in(introduced),registered) || any(m->m["id"] in introduced,methods) ||
        return (;status=:not_registered,key=nothing,task=nothing)
    front=typed_relation_catalog(original.base_question,language.sig,language.entries,
        output_atoms(original.family),language.output,original.front.sources;methods,share_catalog=true)
    union!(registered,(r.symbol for r in front.rules if r.kind==:method))
    fresh=intersect(registered,introduced)
    isempty(fresh) && return (;status=:inapplicable,key=nothing,task=nothing)
    key=semantic_hash([original.base_question,sort!(collect(registered))])
    bank=knowledge.constructions
    if haskey(bank.tasks,key) && bank.tasks[key].front.catalog!=front.catalog
        key=semantic_hash([key,front.catalog])
    end
    if haskey(bank.tasks,key)
        task=bank.tasks[key]
        task.front.catalog==front.catalog || error("Construction catalog changed under the same key")
        key in bank.queue || push!(bank.queue,key)
        return (;status=:existing,key,task)
    end
    front.introduced=fresh
    front.tested=original.front.tested
    seeds=staged_output_seeds!(batch,front,original.family,fresh)
    task=bank.tasks[key]=merge(original,(;front,seeds,inherited=fresh,prediction_catalog_version=language.version))
    push!(bank.queue,key)
    return (;status=:created,key,task)
end

function stage_output_methods!(knowledge,library,methods)
    isempty(methods) && return
    space="typed-output-construction"
    updates=[(;kind=:interest,space,values=("method",m["header"]),id=m["id"]) for m in methods]
    batch=IdDict{Any,Any}()
    for hit in affected_by(knowledge.dependencies;updates)
        hit.origin.kind==:typed_construction || continue
        original=get(knowledge.constructions.tasks,hit.origin.key,nothing)
        isnothing(original) && continue
        language=output_construction_language(original.family,library;access=knowledge.access)
        stage_output_catalog!(knowledge,original,language,Set(change.id for change in hit.causes);batch)
    end
end

function stage_output_catalogs!(knowledge,library,added)
    space="typed-output-construction"
    outputs=Set(e["stable_id"] for e in get(library,:evidence,()) if haskey(e,"typed_evidence"))
    updates=NamedTuple[]
    for e in library.snapshot.entries
        id=e["stable_id"]
        id in added || continue
        sort=e["definition"]["result_sort"]
        push!(updates,(;kind=:interest,space,values=(sort,),id))
        if id in outputs
            for column in unique(first.(query_columns(library.signature,sort)))
                push!(updates,(;kind=:interest,space,values=(column,),id))
            end
        end
        if !isnothing(before_residual_header(library.signature,e["definition"]))
            for family in (:translation,:pigment,:count,:measurement)
                isnothing(before_residual_vocabulary(library.signature,library.snapshot.entries,id,family)) && continue
                push!(updates,(;kind=:interest,space,values=("before-relation",string(family)),id))
                push!(updates,(;kind=:interest,space=CONSTRUCTION_RESIDUAL_INTERFACE,values=(string(family),nothing),id))
            end
        end
    end
    index=knowledge.dependencies
    # Residual subscriptions are keyed by their actual source domain. A typed publication
    # can wake them only when its pre-action expression is available to that domain.
    linear=filter(u->u.space!=CONSTRUCTION_RESIDUAL_INTERFACE,updates)
    batch=IdDict{Any,Any}()
    for hit in affected_by(index;updates=linear)
        hit.origin.kind==:typed_construction || continue
        original=get(knowledge.constructions.tasks,hit.origin.key,nothing)
        isnothing(original) && continue
        language=output_construction_language(original.family,library;access=knowledge.access)
        stage_output_catalog!(knowledge,original,language,Set(change.id for change in hit.causes);batch)
    end
    domain=knowledge.trial_scope
    isnothing(domain) && return
    scoped=[merge(u,(;values=(first(u.values),domain))) for u in updates if u.space==CONSTRUCTION_RESIDUAL_INTERFACE]
    for hit in affected_by(index;updates=scoped)
        r=hit.origin
        r.kind==:construction_residual || continue
        original=get(knowledge.constructions.tasks,r.key,nothing)
        isnothing(original) && continue
        language=output_construction_language(original.family,library;access=knowledge.access)
        available=Set(e["stable_id"] for e in language.entries)
        introduced=sort!(unique(c.id for c in hit.causes if c.id in available && !haskey(r.reopen,c.id)))
        isempty(introduced) && continue
        staged=stage_output_catalog!(knowledge,original,language,Set(introduced);batch)
        isnothing(staged.task) && continue
        reopen=copy(r.reopen)
        for definition in introduced
            reopen[definition]=(;source_set=r.source_set,library=library.snapshot.version,status=:awaiting_read)
        end
        old=index.owners[hit.id]
        write_construction_owner!(knowledge,hit.id,merge(r,(;reopen));reads=[old.reads;introduced],watches=old.watches)
    end
end

function stage_join_attribute_suggestions!(knowledge,library)
    ledger=COMPRESSION_RUN[]
    (isnothing(ledger) || !isnothing(COMPRESSION_TRIAL[]) || isnothing(library)) && return
    return stage_join_attribute_suggestions!(knowledge,library,ledger)
end

function pending_join_suggestions!(ledger,index)
    lock(ledger.lock) do
        joins=ledger.exact_joins
        isempty(joins.suggestions) && return NamedTuple[]
        if joins.subscriber_index.value !== index || joins.subscriber_generation != index.generation
            # New subscriptions can wake old proposals. A new index may
            # have the same counter as its predecessor after restoration.
            joins.subscriber_index=WeakRef(index)
            joins.subscriber_generation=index.generation
            union!(joins.pending_predecessors,keys(joins.by_predecessor))
        end
        ready=NamedTuple[]
        done=String[]
        for before in joins.pending_predecessors
            offered=get(joins.by_predecessor,before,())
            waiting=false
            for id in offered
                for reader in get(index.readers,before,())
                    record=get(index.owners,reader,nothing)
                    isnothing(record) && continue
                    r=record.origin
                    r.kind==:construction_residual && any(s->s.before==before,r.receipts) || continue
                    # The historical delivery receipt alone cannot establish
                    # that a replacement reader still owns the suggestion.
                    any(f->f.id==id,get(r,:physical_sources,())) && continue
                    push!(ready,joins.suggestions[id])
                    waiting=true
                    break
                end
            end
            # An applicable but unfinished task stays eligible even if only
            # the library or the available computation budget changes.
            waiting || push!(done,before)
        end
        setdiff!(joins.pending_predecessors,done)
        return ready
    end
end

function stage_join_attribute_suggestions!(knowledge,library,ledger)
    suggestions=pending_join_suggestions!(ledger,knowledge.dependencies)
    isempty(suggestions) && return
    index=knowledge.dependencies
    bank=knowledge.constructions
    batch=IdDict{Any,Any}()
    for suggestion in sort!(suggestions;by=s->s.id)
        before=suggestion.before
        isnothing(before) && continue
        c=suggestion.column
        for candidate in affected_by(index;changed=(before,))
            r=candidate.origin
            r.kind==:construction_residual && any(s->s.before==before,r.receipts) || continue
            original=get(bank.tasks,r.key,nothing)
            isnothing(original) && continue
            marker=(suggestion.id,candidate.id)
            any(f->f.id==suggestion.id,get(r,:physical_sources,())) && continue
            vocabulary=before_residual_vocabulary(library.signature,library.snapshot.entries,c.definition,original.family)
            isnothing(vocabulary) && continue
            checkbounds(Bool,vocabulary.header,c.column+1) && vocabulary.header[c.column+1]==(c.sort,c.phase) || continue
            language=output_construction_language(original.family,library;access=knowledge.access)
            staged=stage_output_catalog!(knowledge,original,language,Set([c.definition]);batch)
            task=staged.task
            isnothing(task) && continue
            staged.key in bank.queue && get(bank.tasks,staged.key,nothing)===task || continue
            candidates=output_catalog_candidates!(batch,task.front,task.family)
            probe=findfirst(row->get(row.image,:attribute_probe,nothing)==c.definition,candidates)
            isnothing(probe) && continue
            image=candidates[probe].image
            any(s->s.program==image.program,task.seeds) || pushfirst!(task.seeds,deepcopy(image))
            reopen=copy(r.reopen)
            get!(reopen,c.definition,(;source_set=r.source_set,library=library.snapshot.version,status=:awaiting_read))
            findings=get(r,:physical_sources,NamedTuple[])
            old=index.owners[candidate.id]
            if !any(finding->finding.id==suggestion.id,findings)
                write_construction_owner!(knowledge,candidate.id,merge(r,(;reopen,physical_sources=[findings;suggestion]));
                    reads=[old.reads;c.definition;before],watches=old.watches)
            end
            lock(() -> push!(ledger.exact_joins.routed_suggestions,marker),ledger.lock)
        end
    end
    return nothing
end

function reopen_prediction_catalog!(knowledge,task,library)
    language=output_construction_language(task.family,library;access=knowledge.access)
    old=Set(e["stable_id"] for e in task.front.library)
    registry,_=registry_from(language.sig,language.entries)
    introduced=Set(e["stable_id"] for e in language.entries if
        e["stable_id"] ∉ old && (scene_prediction_definition(e["definition"],registry) ||
            !isnothing(before_residual_vocabulary(language.sig,language.entries,e["stable_id"],task.family))))
    used=Set(r.symbol for r in task.front.rules if r.kind==:method)
    union!(introduced,(m["id"] for m in language.methods if m["id"] ∉ used))
    return stage_output_catalog!(knowledge,task,language,introduced)
end

"""Reopen only source domains which actually contained this parent appearance."""
function admit_partition_roles!(knowledge,roles,directory)
    updates=NamedTuple[]
    for id in sort!(collect(keys(roles)))
        role=roles[id]
        fresh=add_role_occurrences!(knowledge.role_language,id,role;dependencies=knowledge.dependencies)
        isempty(fresh) && continue
        push!(updates,(;kind=:interest,space="typed-output-roles",values=(semantic_hash(role.template),),id))
    end
    isempty(updates) && return
    index_partition_access!(knowledge.access,roles)
    library=nothing
    seed_batch=IdDict{Any,Any}()
    for hit in affected_by(knowledge.dependencies;updates)
        hit.origin.kind==:typed_roles || continue
        problem=knowledge.constructions.role_problems[hit.origin.key]
        isnothing(library) && (library=current_learning_library(directory))
        register_output_construction!(knowledge,problem.schema,problem.examples,problem.model,library;
            seed_batch,new_roles=[c.id for c in hit.causes])
    end
end
