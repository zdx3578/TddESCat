"""A frozen typed grammar and the exact next derivation of one scientific problem."""
mutable struct RelationConstructionFrontier
    question::String
    catalog::String
    signature::Dict{String,Any}
    library::Vector{Dict{String,Any}}
    rules::Vector{NamedTuple}
    output::Vector{Tuple{String,String}}
    terms::Vector{NamedTuple}
    buckets::Dict{Tuple{String,Int},Vector{Int}}
    size::Int
    operator::Int
    partition::Vector{Int}
    arguments::Vector{Int}
    tested::Dict{String,NamedTuple}
    seed_next::Bool
    introduced::Set{String}
    sources::Vector{NamedTuple}
end

function scene_prediction_definition(def,registry)
    def["parameter_sorts"]==["SceneBefore"] || return false
    op=get(registry,get(def["body"],"operator",""),nothing)
    return !isnothing(op) && get(get(op,"descriptor",Dict()),"kind",nothing)=="ExpectedRows"
end

const RELATION_CATALOG_CACHE = (lock=ReentrantLock(), catalog=Dict{String,NamedTuple}())
const RELATION_CATALOG_CACHE_LIMIT = 32

function typed_relation_catalog(question,signature,entries,atoms,output,sources;methods=(),share_catalog=false)
    independent=filter(method->startswith(method["header"],"rel_") &&
        construction_method_independent(method,question,sources),collect(methods))
    catalog=share_catalog ? shared_relation_catalog(signature,entries,atoms,output,independent) :
        build_relation_catalog(signature,entries,atoms,output,independent)
    sig=catalog.signature
    (;library,rules)=catalog
    identity=semantic_hash(parse_json(JSON.json([question,rules,output,sort!([e["stable_id"] for e in library])])))
    return RelationConstructionFrontier(question,identity,sig,library,rules,output,NamedTuple[],Dict(),
        1,1,Int[],Int[],Dict(),true,Set{String}(),copy(sources))
end

function shared_relation_catalog(signature,entries,atoms,output,methods)
    key=semantic_hash(parse_json(JSON.json([signature,entries,collect(atoms),output,methods])))
    return lock(RELATION_CATALOG_CACHE.lock) do
        cached=RELATION_CATALOG_CACHE.catalog
        haskey(cached,key) && return cached[key]
        # The grammar is read-only. Construction images own a fresh signature,
        # and each frontier owns its sources, cursor and tested candidates.
        catalog=build_relation_catalog(signature,entries,atoms,output,deepcopy(methods))
        length(cached)>=RELATION_CATALOG_CACHE_LIMIT && delete!(cached,first(keys(cached)))
        return cached[key]=catalog
    end
end

function build_relation_catalog(signature,entries,atoms,output,independent)
    sig=deepcopy(signature)
    library=deepcopy(Dict{String,Any}[entries...])
    predicted=query_sort!(sig,output)
    registry,definitions=registry_from(sig,library)
    rules=NamedTuple[]
    rule(kind,symbol,inputs,result;p=nothing)=push!(rules,(;kind,symbol,inputs=String[inputs...],result,p))
    rel(sort)="relation/"*sort
    scalar(header,sort)="scalar/"*header*"/"*sort
    allowed_atoms=Set(atoms)
    headers=Set{String}()
    for s in sig["sorts"]
        # query_columns is defined only on typed relation headers.
        get(get(s,"descriptor",Dict()),"kind",nothing)=="relation" || continue
        all(col->last(col) in ("before","timeless"),query_columns(sig,s["id"])) && push!(headers,s["id"])
    end
    for op in sig["operators"]
        desc=get(op,"descriptor",nothing)
        isnothing(desc) && continue
        kind=desc["kind"]
        if kind=="Atom"
            layout=desc["layout"]
            layout["name"] in allowed_atoms && layout["phase"]=="before" || continue
            push!(headers,op["output"])
            rule(:binding,op["symbol"],[],rel(op["output"]);p=0)
        elseif kind in ("Join","Project","CountDistinct","Union","SelectEqual")
            # Sorts include the column phases. A future relation has no seed.
            op["output"] in headers && all(in(headers),op["inputs"]) || continue
            rule(:relation,op["symbol"],rel.(op["inputs"]),rel(op["output"]))
        end
    end
    # Predicted rows feed another output image. Only the before headers are
    # eligible for the observation-side relation algebra above.
    predictions=Dict{String,Int}()
    for (symbol,def) in definitions
        out=def["result_sort"]
        ins=def["parameter_sorts"]
        if scene_prediction_definition(def,registry)
            predictions[out]=get(predictions,out,0)+1
        elseif !(out in headers && all(t->t=="SceneBefore" || t in headers,ins))
            continue
        end
        rule(:defined_relation,symbol,[t=="SceneBefore" ? "scene" : rel(t) for t in ins],rel(out))
    end
    rule(:scene,"before",[],"scene";p=0)
    haskey(predictions,predicted) && push!(headers,predicted)
    scalar_headers=Set{String}()
    callable_sorts=Set{String}()
    callable(ports)="callable/"*semantic_hash([ports["inputs"],ports["output"]])
    function scalar_rules(header,params)
        header in scalar_headers && return
        push!(scalar_headers,header)
        for (i,t) in enumerate(params)
            rule(:parameter,string(i-1),[],scalar(header,t);p=i-1)
        end
        callables=Dict{String,Vector{String}}()
        for (name,op) in registry
            desc=get(op,"descriptor",nothing)
            if construction_scalar_operator(name,registry,definitions)
                rule(:scalar,name,[scalar(header,t) for t in op["inputs"]],scalar(header,op["output"]))
                isempty(independent) || push!(get!(Vector{String},callables,callable(op)),name)
            elseif !haskey(op,"descriptor") && isempty(op["inputs"]) && op["output"] in ("Integer","Color")
                haskey(definitions,name) && continue
                rule(:literal,name,[],scalar(header,op["output"]);p=decode_program(name,registry))
            end
        end
        available=Set{String}()
        for method in independent
            method["header"]==header || continue
            all(in(available),construction_method_calls(method["body"])) || continue
            construction_method_vocabulary(method["body"],registry,definitions) || continue
            inputs=callable.(method["parameters"])
            all(s->haskey(callables,s),inputs) || continue
            for sort in inputs
                sort in callable_sorts && continue
                push!(callable_sorts,sort)
                foreach(name->rule(:callable,name,[],sort),callables[sort])
            end
            rule(:method,method["id"],inputs,scalar(header,method["result"]);p=method)
            push!(available,method["id"])
        end
    end
    for header in sort!(collect(headers))
        scalar_rules(header,first.(query_columns(sig,header)))
        rule(:image,header,[rel(header);[scalar(header,t) for (t,_) in output];scalar(header,"Boolean")],"prediction")
    end
    result_sorts=sort!(collect(keys(predictions)))
    for (i,left) in enumerate(result_sorts), right in @view(result_sorts[i:end])
        left==right && predictions[left]<2 && continue
        columns=[query_columns(sig,left);query_columns(sig,right)]
        pair=query_sort!(sig,columns)
        scalar_rules(pair,first.(columns))
        rule(:joint_image,pair,[rel(left),rel(right),[scalar(pair,t) for (t,_) in output]...,
            scalar(pair,"Boolean")],"prediction")
    end
    sort!(rules;by=r->(r.result,string(r.kind),r.symbol,Tuple(r.inputs)))
    return (;signature=sig,library,rules)
end

function construction_scalar_operator(name,registry,definitions)
    op=get(registry,name,nothing)
    isnothing(op) && return false
    get(get(op,"descriptor",Dict()),"kind",nothing)=="PureScalar" && return true
    return haskey(definitions,name) &&
        all(t->t in ("Integer","Color","Boolean"),[op["output"];op["inputs"]]) &&
        is_scalar_definition(name,registry,definitions)
end

function construction_method_vocabulary(term,registry,definitions)
    known(ref)=ref isa Int || construction_scalar_operator(ref,registry,definitions)
    kind=term["kind"]
    kind=="Call" && return known(term["operator"]) &&
        all(arg->construction_method_vocabulary(arg,registry,definitions),term["args"])
    kind=="ApplyMethod" && return all(known,term["operators"])
    return kind=="Param" || kind=="Const" && haskey(registry,wire_text(term))
end

function construction_method_independent(method,question,sources)
    for path in construction_paths(method)
        question in path["questions"] && return false
        reads=Set(path["reads"])
        all(s->s.event ∉ reads && s.before ∉ reads,sources) || return false
    end
    return true
end

function is_scalar_definition(name,registry,definitions)
    function legal(w)
        w["kind"] in ("Param","Const") && return true
        w["kind"]=="Call" || return false
        op=w["operator"]
        body_ok=haskey(definitions,op) ? legal(definitions[op]["body"]) :
            get(get(registry[op],"descriptor",Dict()),"kind","")=="PureScalar"
        return body_ok && all(legal,w["args"])
    end
    return legal(definitions[name]["body"])
end

function next_rule!(f)
    empty!(f.partition)
    empty!(f.arguments)
    f.operator+=1
    if f.operator>length(f.rules)
        f.size+=1
        f.operator=1
    end
end

function next_partition!(f)
    empty!(f.arguments)
    p=f.partition
    for i in length(p)-1:-1:1
        spare=sum(@view(p[i+1:end]))-(length(p)-i)
        spare>0 || continue
        p[i]+=1
        p[i+1:end].=1
        p[end]+=spare-1
        return
    end
    next_rule!(f)
end

function next_derivation!(f)
    rule=f.rules[f.operator]
    arity=length(rule.inputs)
    if arity==0
        available=f.size==1
        next_rule!(f)
        return available ? (rule,Int[]) : nothing
    end
    if f.size<=arity
        next_rule!(f)
        return nothing
    end
    if isempty(f.partition)
        f.partition=ones(Int,arity)
        f.partition[end]=f.size-arity
    end
    choices=[get(f.buckets,(t,d),Int[]) for (t,d) in zip(rule.inputs,f.partition)]
    if any(isempty,choices)
        next_partition!(f)
        return nothing
    end
    isempty(f.arguments) && (f.arguments=ones(Int,arity))
    children=[c[i] for (c,i) in zip(choices,f.arguments)]
    for i in arity:-1:1
        if f.arguments[i]<length(choices[i])
            f.arguments[i]+=1
            return rule,children
        end
        f.arguments[i]=1
    end
    next_partition!(f)
    return rule,children
end

function constructed_wire(f,index)
    node=f.terms[index]
    rule=f.rules[node.operator]
    rule.kind==:parameter && return wire_parameter(rule.p)
    rule.kind==:literal && return rule.p
    rule.kind==:scene && return wire_slot(rule.p)
    rule.kind==:binding && return wire_call(rule.symbol,[wire_slot(rule.p)])
    rule.kind==:method && return construction_method_call(rule.symbol,
        [f.rules[f.terms[child].operator].symbol for child in node.children])
    return wire_call(rule.symbol,[constructed_wire(f,i) for i in node.children])
end

function construction_image(f,rule,children)
    sig=deepcopy(f.signature)
    joint=rule.kind==:joint_image
    n=joint ? 2 : 1
    wires=[constructed_wire(f,i) for i in children[1:n]]
    joint && wires[1]==wires[2] && return nothing
    inputs=[(term=registered_pattern(w),sort=chopprefix(rule.inputs[i],"relation/")) for (i,w) in enumerate(wires)]
    expressions=[constructed_wire(f,i) for i in children[n+1:end]]
    uses=[(;root=i,term) for (i,term) in enumerate(expressions) if !isempty(construction_method_calls(term))]
    if !isempty(uses)
        methods=Dict(r.symbol=>r.p for r in f.rules if r.kind==:method)
        registry,_=registry_from(sig,f.library)
        for use in uses
            expressions[use.root]=expand_construction_calls(use.term,methods,registry,rule.symbol)
        end
    end
    head,constraint=expressions[1:end-1],last(expressions)
    image=expected_rows_operator!(sig,inputs,f.output,head,constraint;library=f.library,joint)
    result=(;signature=sig,program=render_term(image.term),library=f.library)
    return isempty(uses) ? result : merge(result,(;method_applications=uses))
end

function generation_path(f,image,route)
    applications=get(image,:method_applications,())
    methods=sort!(unique(String[id for use in applications for id in construction_method_calls(use.term)]))
    sources=sort!(unique(String[ref for s in f.sources for ref in (get(s,:before,nothing),get(s,:event,nothing))
                               if ref isa AbstractString]))
    material=(;f.question,f.catalog,program=image.program,route,applications,methods,sources)
    return (;definition=response_digest(material),material...)
end

function remember_generation!(f,image)
    haskey(f.tested,image.program) || return false
    row=f.tested[image.program]
    paths=get(row,:generation_paths,NamedTuple[])
    for path in get(image,:generation_paths,())
        any(p->p.definition==path.definition,paths) && continue
        paths=[paths;path]
        f.tested[image.program]=merge(row,(generation_paths=paths,))
    end
    return true
end

function store_generation_result!(f,image,observation)
    prior=get(f.tested,image.program,(;))
    paths=get(prior,:generation_paths,NamedTuple[])
    f.tested[image.program]=isempty(paths) ? observation : merge(observation,(generation_paths=paths,))
    remember_generation!(f,image)
    return observation
end

function live_generation_paths(row,withdrawn)
    return [p for p in get(row,:generation_paths,()) if p.definition ∉ withdrawn &&
        p.question ∉ withdrawn && p.catalog ∉ withdrawn &&
        isdisjoint(p.methods,withdrawn) && isdisjoint(p.sources,withdrawn)]
end

# The executable result is shared, its proofs are alternatives. Do not
# withdraw a separately supported result or keep a derived forecast after
# the last supporting derivation disappears.
function revalidate_generation(row,withdrawn,changes,stage)
    paths=get(row,:generation_paths,())
    (isempty(paths) || isempty(withdrawn)) && return row
    live=live_generation_paths(row,withdrawn)
    length(live)==length(paths) && return row
    kept=[p.definition for p in live]
    for p in paths
        p.definition in kept && continue
        causes=sort!(unique(intersect([p.definition;p.question;p.catalog;p.methods;p.sources],withdrawn)))
        push!(changes,(;stage,path=p,causes,kept))
    end
    isempty(live) && return nothing
    result=merge(row,(;generation_paths=live))
    if hasproperty(row,:program)
        all(p->p.program==row.program,live) || error("Alternative path changed its executable")
        result=merge(result,(method_applications=first(live).applications,))
    end
    return result
end

function revalidate_generation_cache!(front,withdrawn,changes)
    isempty(withdrawn) && return
    for program in collect(keys(front.tested))
        old=front.tested[program]
        result=revalidate_generation(old,withdrawn,changes,:cached)
        result===old && continue
        if isnothing(result)
            delete!(front.tested,program)
        else
            front.tested[program]=result
        end
    end
end

"""Visit exactly one grammar position. Return a new executable image when its derivation is complete."""
function next_construction_image!(f)
    operator,size=f.operator,f.size
    derivation=next_derivation!(f)
    isnothing(derivation) && return nothing
    rule,children=derivation
    novel=rule.symbol in f.introduced || any(i->f.terms[i].novel,children)
    if rule.kind in (:image,:joint_image)
        isempty(f.introduced) || novel || return nothing
        image=construction_image(f,rule,children)
        isnothing(image) && return nothing
        # Expansion can erase the method. Provenance is necessary for
        # withdrawal even in sessions that do not record diagnostics.
        route=(;operator,arguments=[constructed_wire(f,i) for i in children])
        image=merge(image,(generation_paths=NamedTuple[generation_path(f,image,route)],))
        return remember_generation!(f,image) ? nothing : image
    end
    push!(f.terms,(;operator,children,novel))
    push!(get!(Vector{Int},f.buckets,(rule.result,size)),length(f.terms))
    return nothing
end

function advance_relation_construction!(judge,f::RelationConstructionFrontier,work)
    work>=0 || throw(ArgumentError("Negative construction budget"))
    found=NamedTuple[]
    for _ in 1:work
        image=next_construction_image!(f)
        isnothing(image) && continue
        observation=judge(image,f.sources)
        store_generation_result!(f,image,observation)
        push!(found,(;image,observation))
    end
    return found
end

mutable struct RelationConstructionBank
    tasks::Dict{String,NamedTuple}
    queue::Vector{String}
    role_problems::Dict{String,NamedTuple}
    evaluations::Dict{String,NamedTuple}
    scenes::Dict{String,RelationEvaluation}
    joint_problems::Dict{String,NamedTuple}
    output_observations::Dict{String,Vector{NamedTuple}}
    residual_omission_observations::Dict{String,String}
    # Keyed by the complete command, phase, old and proposed values.
    effect_images::Dict{Tuple,NamedTuple}
    effect_seeds::Dict{Tuple,NamedTuple}
    # Full binding, surface and failed receipt. No lookup scans other commands.
    effect_failures::Dict{Tuple,Vector{NamedTuple}}
    # Requirements have a different lifetime from a search frontier. One
    # witnessed call is already a fact, even with no generalization yet.
    demands::Dict{String,NamedTuple}
    capabilities::Dict{String,NamedTuple}
    capability_uses::Dict{String,NamedTuple}
    capability_history::Dict{String,NamedTuple}
    # Proven generators and their pending applications have no enumeration cursor.
    method_tasks::Dict{String,NamedTuple}
    # Never mix an open use or a continuation with the enumerator queue.
    search_events::Dict{String,NamedTuple}
    search_frontiers::Dict{String,NamedTuple}
end
RelationConstructionBank()=RelationConstructionBank(ntuple(
    i->fieldtype(RelationConstructionBank,i)(),Val(fieldcount(RelationConstructionBank)))...)


"""Freeze just the operators and definitions actually read by the given typed expressions."""
function construction_vocabulary(signature,entries,roots)
    ops=Dict(o["symbol"]=>o for o in signature["operators"])
    defs=Dict(e["stable_id"]=>e for e in entries)
    names=Set{String}()
    used=Set{String}()
    function visit(node)
        kind=node["kind"]
        kind in ("Slot","Param") && return
        name=kind=="Call" ? node["operator"] : wire_text(node)
        if haskey(defs,name)
            if name ∉ used
                push!(used,name)
                visit(defs[name]["definition"]["body"])
            end
        elseif name ∉ names
            push!(names,name)
            desc=get(ops[name],"descriptor",nothing)
            if !isnothing(desc) && desc["kind"]=="ExpectedRows"
                foreach(visit,desc["layout"]["head"])
                visit(desc["layout"]["constraint"])
            end
        end
        kind=="Call" && foreach(visit,node["args"])
    end
    foreach(visit,roots)
    operators=[op for op in signature["operators"] if op["symbol"] in names]
    needed=Set{String}()
    for op in operators
        push!(needed,op["output"]); union!(needed,op["inputs"])
    end
    selected=[e for e in entries if e["stable_id"] in used]
    for e in selected
        d=e["definition"]
        push!(needed,d["result_sort"]); union!(needed,d["parameter_sorts"])
    end
    # Scalar column sorts also belong to the row operator's declared domain.
    for sort in signature["sorts"]
        sort["id"] in needed && get(get(sort,"descriptor",Dict()),"kind","")=="relation" || continue
        union!(needed,first.(query_columns(signature,sort["id"])))
    end
    return (;signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>signature["signature_id"],
        "sorts"=>[s for s in signature["sorts"] if s["id"] in needed],"operators"=>operators),library=selected)
end

"""Identify pending scientific work without confusing open enumeration with action debt."""
function construction_release(bank)
    cursors=map(bank.queue) do id
        task=bank.tasks[id]
        f=task.front
        pending=get(bank.evaluations,id,nothing)
        execution=isnothing(pending) ? nothing : (;program=pending.image.program,source=pending.source,
            position=isnothing(pending.run) ? nothing : relation_execution_position(pending.run))
        (;id,execution,root=task.root,question=f.question,catalog=f.catalog,size=f.size,operator=f.operator,
            partition=copy(f.partition),arguments=copy(f.arguments),seed_next=f.seed_next,seeds=length(task.seeds),
            derived=length(f.terms),tested=length(f.tested),accepted=sort!(collect(task.accepted)))
    end
    release=(;cursors,role_problems=sort!(collect(keys(bank.role_problems))))
    if !isempty(bank.search_events) || !isempty(bank.search_frontiers)
        search=(;version=UNIFIED_SEARCH_VERSION,observed=length(bank.search_events),
            pending=sort!([(id,row.seal) for (id,row) in bank.search_frontiers]))
        release=merge(release,(;search,))
    end
    if !isempty(bank.effect_images) || !isempty(bank.effect_seeds)
        effects=sort!([(;id=r.image.definition,r.admission) for r in values(bank.effect_images)];by=r->r.id)
        queued=sort!([r.definition for r in values(bank.effect_seeds)])
        release=merge(release,(;effects,queued))
    end
    if !isempty(bank.effect_failures)
        failures=sort!([semantic_hash((k,v)) for (k,v) in bank.effect_failures])
        release=merge(release,(;failures))
    end
    return isempty(bank.joint_problems) ? release :
        merge(release,(;joint_problems=sort!(collect(keys(bank.joint_problems)))))
end

function construction_scalar_head(wire,columns)
    wire["kind"]=="Param" && return wire_parameter(findfirst(==(wire["index"]),columns)-1)
    wire["kind"]=="Call" || return wire
    return wire_call(wire["operator"],[construction_scalar_head(x,columns) for x in wire["args"]])
end
