struct RelationScope
    episode::String
    frame_ref::String
    interpretation::String
    view::String
    phase::String
end

scope_identity(scope::RelationScope) =
    [scope.episode,scope.frame_ref,scope.interpretation,scope.view,scope.phase]

struct RelationTable
    columns::Vector{Tuple{String,String}}
    scope::RelationScope
    rows::Dict{Tuple,String}
    enumerated::Bool
    domain_complete::Bool
    witnesses_complete::Bool
    completion_ref::Union{Nothing,String}
    role::Symbol
end
RelationTable(columns,scope,rows,enumerated,domain_complete,witnesses_complete,completion_ref) =
    RelationTable(columns,scope,rows,enumerated,domain_complete,witnesses_complete,completion_ref,:observation)

function relation_result_role(tables)
    any(t->t.role==:prediction,tables) && return :prediction
    return any(t->t.role==:input,tables) ? :input : :observation
end

struct RelationRead
    name::String
    scope::RelationScope
    pattern::Tuple
    digest::Union{Nothing,String}
    completion_ref::Union{Nothing,String}
end
RelationRead(name,scope,pattern,digest) = RelationRead(name,scope,pattern,digest,nothing)

function copy_relation_table(t::RelationTable)
    return RelationTable(copy(t.columns),t.scope,copy(t.rows),t.enumerated,t.domain_complete,t.witnesses_complete,t.completion_ref,t.role)
end

struct RelationPostings
    rows::Vector{Pair{Tuple,String}}
    columns::Dict{Int,Dict{Any,BitSet}}
    ranges::Dict{Tuple,NamedTuple}
end

struct RelationEvaluation
    scope::RelationScope
    sequence_by_event::Dict{String,Int}
    cutoff::Int
    slot::Int
    witnesses::Dict{String,Any}
    atoms::Dict{String,RelationTable}
    reads::Dict{Tuple{String,Tuple},RelationRead}
    postings::IdDict{RelationTable,RelationPostings}
    expressions::Dict{Tuple{String,String},NamedTuple}
    withdrawn::Set{String}
    dependencies::DependencyIndex
end

RelationEvaluation(scope, sequences, cutoff; slot=0,dependencies=DependencyIndex()) =
    RelationEvaluation(scope,sequences,cutoff,slot,Dict(),Dict(),Dict(),IdDict(),Dict(),Set{String}(),dependencies)

function table_postings(evaluation,table)
    scope_identity(table.scope) == scope_identity(evaluation.scope) || error("Relation postings belong to another scope")
    return get!(evaluation.postings,table) do
        RelationPostings(collect(table.rows),Dict(),Dict())
    end
end

function column_postings(index,column)
    return get!(index.columns,column) do
        postings = Dict{Any,BitSet}()
        for (position,(row,_)) in enumerate(index.rows)
            push!(get!(BitSet,postings,row[column]),position)
        end
        postings
    end
end

function relation_matching_rows(evaluation,table,pattern)
    length(pattern) == length(table.columns) || throw(ArgumentError("Relation range arity mismatch"))
    bound = findall(!isnothing,pattern)
    isempty(bound) && return table.rows
    all(i->relation_value(table.columns[i][1],pattern[i]),bound) ||
        throw(ArgumentError("Relation range comparison sort mismatch"))
    index = table_postings(evaluation,table)
    empty = BitSet()
    postings = [get(column_postings(index,i),pattern[i],empty) for i in bound]
    sort!(postings;by=length)
    found = copy(first(postings))
    for candidates in Iterators.drop(postings,1)
        intersect!(found,candidates)
    end
    return (index.rows[position] for position in found)
end

function relation_witness!(evaluation, kind, refs; detail=nothing, events=String[])
    all(haskey(evaluation.witnesses,ref) for ref in refs) || error("Unknown relation witness parent")
    all(haskey(evaluation.sequence_by_event,ref) &&
        evaluation.sequence_by_event[ref] < evaluation.cutoff for ref in events) ||
        error("Relation witness reads evidence past the declared cutoff")
    parents = sort!(unique!(collect(String,refs)))
    record = Dict("kind"=>kind,"parents"=>parents,"detail"=>detail,
        "event_reads"=>sort!(unique!(collect(String,events))),"scope"=>scope_identity(evaluation.scope))
    id = "witness-" * semantic_hash(record)
    get!(evaluation.witnesses,id,record) == record || error("Relation witness digest collision")
    return id
end

"""Check a proof against live premises and count each underlying event once."""
function relation_support(evaluation,id;memo=Dict{String,NamedTuple}())
    return get!(memo,id) do
        node = evaluation.witnesses[id]
        if id in evaluation.withdrawn || !isdisjoint(node["event_reads"],evaluation.withdrawn)
            return (;valid=false,events=Set{String}())
        end
        parents = [relation_support(evaluation,k;memo) for k in node["parents"]]
        alternative = node["kind"] in ("or","distinct_member")
        valid = alternative ? any(p->p.valid,parents) : all(p->p.valid,parents)
        events = Set{String}()
        if valid
            union!(events,node["event_reads"])
            for parent in parents
                parent.valid && union!(events,parent.events)
            end
        end
        return (;valid,events)
    end
end

function register_relation_consumer!(evaluation,id,origin,table,reads)
    proofs=sort!(unique(collect(values(table.rows))))
    work=copy(proofs)
    isnothing(table.completion_ref) || push!(work,table.completion_ref)
    seen=Set{String}()
    refs=Set{String}()
    while !isempty(work)
        ref=pop!(work)
        ref in seen && continue
        push!(seen,ref)
        witness=evaluation.witnesses[ref]
        union!(refs,witness["event_reads"])
        append!(work,witness["parents"])
    end
    union!(refs,seen)
    watches=[(;kind=:range,space=(read.name,scope_identity(read.scope)...),read.pattern) for read in values(reads)]
    return register_consumer!(evaluation.dependencies,id,origin;reads=collect(refs),watches,proofs)
end

function apply_relation_impacts!(evaluation;changed=(),updates=())
    memo=Dict{String,NamedTuple}()
    live=id->haskey(evaluation.witnesses,id) ? relation_support(evaluation,id;memo).valid : nothing
    hits=affected_by(evaluation.dependencies;changed,updates,proof_live=live)
    for h in hits
        h.origin.kind in (:relation_expression,:relation_query) && h.origin.scope==scope_identity(evaluation.scope) || continue
        h.status==:preserved && isempty(updates) && continue
        push!(evaluation.dependencies.invalid,h.id)
        if h.origin.kind==:relation_expression
            delete!(evaluation.expressions,h.origin.key)
        end
    end
    return hits
end

function install_relation_atom!(evaluation,name,table)
    haskey(evaluation.atoms,name) && error("Repeated relation atom in the same evaluation")
    evaluation.atoms[name]=table
    isempty(evaluation.dependencies.watches) || apply_relation_impacts!(evaluation;
        updates=[(;kind=:range,space=(name,scope_identity(table.scope)...),values=nothing)])
    return table
end

function withdraw_relation_premises!(evaluation,refs;cause=nothing)
    all(ref->haskey(evaluation.sequence_by_event,ref) || haskey(evaluation.witnesses,ref),refs) ||
        throw(ArgumentError("Unknown relation premise"))
    previous = isnothing(OPERATION_RECEIPTS[]) ? nothing : copy(evaluation.withdrawn)
    union!(evaluation.withdrawn,refs)
    impacts=apply_relation_impacts!(evaluation;changed=refs)
    empty!(evaluation.postings)
    if !isnothing(previous) && !isempty(setdiff(evaluation.withdrawn,previous))
        record_operation!("relation_contract","withdraw",length(evaluation.witnesses)) do
            memo = Dict{String,NamedTuple}()
            results = Dict(id=>relation_support(evaluation,id;memo) for id in keys(evaluation.witnesses))
            (;cause,impacts,previous=sort!(collect(previous)),withdrawn=sort!(collect(evaluation.withdrawn)),
                nodes=evaluation.witnesses,results=Dict(id=>(;r.valid,events=sort!(collect(r.events))) for (id,r) in results))
        end
    end
    return nothing
end

function live_relation_witness!(evaluation,id,memo)
    return get!(memo,id) do
        node = evaluation.witnesses[id]
        (id in evaluation.withdrawn || !isdisjoint(node["event_reads"],evaluation.withdrawn)) && return nothing
        original = node["parents"]
        parents = [live_relation_witness!(evaluation,ref,memo) for ref in original]
        if node["kind"] in ("or","distinct_member")
            filter!(!isnothing,parents)
            isempty(parents) && return nothing
        elseif any(isnothing,parents)
            return nothing
        end
        parents == original && return id
        current = relation_witness!(evaluation,node["kind"],parents;detail=node["detail"],events=node["event_reads"])
        return current in evaluation.withdrawn ? nothing : current
    end
end

function live_relation_table(evaluation,table)
    isempty(evaluation.withdrawn) && return table
    memo = Dict{String,Union{Nothing,String}}()
    rows = Dict{Tuple,String}()
    for (row,id) in table.rows
        live = live_relation_witness!(evaluation,id,memo)
        isnothing(live) || (rows[row]=live)
    end
    completion = isnothing(table.completion_ref) ? nothing :
        live_relation_witness!(evaluation,table.completion_ref,memo)
    complete = !isnothing(completion) && length(rows)==length(table.rows)
    return RelationTable(table.columns,table.scope,rows,table.enumerated && complete,
        table.domain_complete && complete,table.witnesses_complete,complete ? completion : nothing,table.role)
end

function relation_columns(values)
    columns = Tuple{String,String}[]
    for pair in values
        length(pair) == 2 && valid_id(pair[1]) && pair[2] in ("before","after","timeless") ||
            error("Invalid ordered relation column")
        push!(columns,(pair[1],pair[2]))
    end
    return columns
end

function relation_value(sort, value)
    sort == "Integer" && return strict_integer(value)
    sort == "Color" && return strict_integer(value) && 0 <= value <= 15
    sort == "Boolean" && return value isa Bool
    return valid_id(value)
end

function emit_relation_rows(evaluation, rows)
    result = Dict{Tuple,String}()
    for (tuple,refs) in rows
        unique!(refs)
        result[tuple] = length(refs) == 1 ? only(refs) : relation_witness!(evaluation,"or",refs)
    end
    return result
end

function reject_observed_relation(evaluation,name,header,values,events,reason)
    record_operation!("relation_contract",reason,length(header)+length(events)) do
        (;name,columns=header,values,events,phase=evaluation.scope.phase,scope=scope_identity(evaluation.scope))
    end
    error(reason=="invalid_column_phase" ? "Observed column phase differs from the relation scope" :
        "Relation row violates its column contract")
end

function observe_relation!(evaluation, name, columns, rows; event_reads, domain_complete, enumerated=true)
    header = relation_columns(columns)
    phases = evaluation.scope.phase == "transition" && evaluation.scope.view == "receipt-source" ?
        ("before","after","timeless") : (evaluation.scope.phase,"timeless")
    all(column[2] in phases for column in header) ||
        reject_observed_relation(evaluation,name,header,nothing,event_reads,"invalid_column_phase")
    isempty(event_reads) && error("Observed relation requires public evidence")
    witnessed = Dict{Tuple,Vector{String}}()
    for values in rows
        tuple = Tuple(values)
        length(tuple) == length(header) &&
            all(relation_value(column[1],value) for (column,value) in zip(header,tuple)) ||
            reject_observed_relation(evaluation,name,header,tuple,event_reads,"invalid_column_type")
        id = relation_witness!(evaluation,"atom",(); detail=[name,tuple],events=event_reads)
        push!(get!(Vector{String},witnessed,tuple),id)
    end
    complete = domain_complete && enumerated
    completion = complete ? relation_witness!(evaluation,"finite_domain",();
        detail=[name,header,sort!(collect(keys(witnessed));by=canonical_bytes)],events=event_reads) : nothing
    result = RelationTable(header,evaluation.scope,emit_relation_rows(evaluation,witnessed),
        enumerated,domain_complete,enumerated,completion)
    return install_relation_atom!(evaluation,name,result)
end

function query_sort!(signature, header)
    return semantic_sort!(signature,"rel",Dict("kind"=>"relation","version"=>"relation-columns-v1",
        "columns"=>relation_columns(header)))
end

function relation_operator!(signature, operation, inputs, output; layout=Dict{String,Any}())
    return semantic_operator!(signature,inputs,output,Dict("kind"=>operation,"layout"=>layout))
end

function relation_atom!(signature, name, columns; phase="before", slot=0)
    valid_id(name) || error("Invalid relation atom name")
    context = phase == "before" ? "SceneBefore" : phase == "after" ? "SceneAfter" :
        phase == "transition" ? "ReceiptTransition" : error("Unknown relation phase")
    any(sort->sort["id"] == context,signature["sorts"]) || push!(signature["sorts"],Dict("id"=>context))
    sort = query_sort!(signature,columns)
    head = relation_operator!(signature,"Atom",[context],sort;layout=Dict("name"=>name,"phase"=>phase))
    return (; term=Call(head,Slot(slot)), sort)
end

function joined_columns(left, right, shared, output, distinct)
    for (l,r) in shared
        checkbounds(Bool,left,l+1) && checkbounds(Bool,right,r+1) && left[l+1] == right[r+1] ||
            error("Shared relation columns differ in sort or phase")
    end
    length(shared) == length(unique(shared)) || error("Repeated join column pair")
    columns = [left;right]
    all(i->checkbounds(Bool,columns,i+1),output) && allunique(output) ||
        error("Invalid ordered join output")
    for (a,b) in distinct
        checkbounds(Bool,columns,a+1) && checkbounds(Bool,columns,b+1) && a != b &&
            columns[a+1] == columns[b+1] || error("Invalid join distinction")
    end
    return columns[output .+ 1]
end

function query_columns(signature, sort)
    header = only(s["descriptor"] for s in signature["sorts"] if s["id"] == sort)
    header["kind"] == "relation" || error("Expected an ordered relation header")
    return relation_columns(header["columns"])
end

function relation_join!(signature, left, right; shared, output, distinct=Tuple{Int,Int}[])
    columns = joined_columns(query_columns(signature,left.sort),query_columns(signature,right.sort),
        shared,output,distinct)
    sort = query_sort!(signature,columns)
    head = relation_operator!(signature,"Join",[left.sort,right.sort],sort;
        layout=Dict("shared"=>shared,"output"=>output,"distinct"=>distinct))
    return (; term=Call(head,left.term,right.term),sort)
end

function relation_project!(signature, operand, columns)
    header = query_columns(signature,operand.sort)
    allunique(columns) && all(i->checkbounds(Bool,header,i+1),columns) || error("Invalid ordered projection")
    sort = query_sort!(signature,header[columns .+ 1])
    head = relation_operator!(signature,"Project",[operand.sort],sort;layout=Dict("columns"=>columns))
    return (; term=Call(head,operand.term),sort)
end

function distinct_count_columns(header,domain,groups,distinct)
    for columns in (groups,distinct)
        allunique(columns) && all(i->checkbounds(Bool,header,i+1),columns) ||
            error("Invalid count projection columns")
    end
    header[groups .+ 1] == domain || error("Count grouping domain differs in sort or phase")
    return [domain; [("Integer","timeless")]]
end

function relation_count_distinct!(signature, operand, domain; groups, distinct)
    columns = distinct_count_columns(query_columns(signature,operand.sort),query_columns(signature,domain.sort),
        groups,distinct)
    sort = query_sort!(signature,columns)
    head = relation_operator!(signature,"CountDistinct",[operand.sort,domain.sort],sort;
        layout=Dict("groups"=>groups,"distinct"=>distinct))
    return (;term=Call(head,operand.term,domain.term),sort)
end

function finite_relation_result(evaluation, kind, header, rows, tables; detail=nothing,role=relation_result_role(tables))
    all(table->scope_identity(table.scope) == scope_identity(evaluation.scope),tables) ||
        error("Cannot mix relation evaluation scopes")
    enumerated = all(table->table.enumerated,tables)
    domain_complete = all(table->table.domain_complete,tables)
    complete = enumerated && domain_complete
    completion = complete ? relation_witness!(evaluation,kind * "_complete",
        [table.completion_ref for table in tables];detail) : nothing
    return RelationTable(header,evaluation.scope,emit_relation_rows(evaluation,rows),enumerated,
        domain_complete,all(table->table.witnesses_complete,tables),completion,role)
end

function record_relation_operation!(evaluation,operation,tables,layout,result,backend)
    isnothing(OPERATION_RECEIPTS[]) && return result
    work = sum(t->length(t.rows),tables) + length(result.rows)
    record_operation!("relations",operation,work) do
        sources = Set{String}()
        memo = Dict{String,NamedTuple}()
        function wire(t)
            rows = map(sort!(collect(t.rows);by=x->repr(first(x)))) do (row,ref)
                support = relation_support(evaluation,ref;memo)
                union!(sources,support.events)
                (;values=row,sources=sort!(collect(support.events)),valid=support.valid)
            end
            (;columns=t.columns,closed=t.enumerated && t.domain_complete,rows)
        end
        inputs,output = wire.(tables),wire(result)
        (;backend,scope=scope_identity(evaluation.scope),layout,inputs,output,sources=sort!(collect(sources)))
    end
    return result
end

function exact_relation_join(evaluation, left, right, layout)
    domains=(scope_identity(evaluation.scope),scope_identity(left.scope),scope_identity(right.scope))
    if !(domains[1]==domains[2]==domains[3])
        record_operation!("relation_contract","different_join_domains",length(left.rows)+length(right.rows)) do
            (;domains,events=unique([left.scope.frame_ref,right.scope.frame_ref]),left=left.columns,right=right.columns)
        end
        error("Cannot join different relation scopes")
    end
    shared, output, distinct = (layout[key] for key in ("shared","output","distinct"))
    header = joined_columns(left.columns,right.columns,shared,output,distinct)
    key(row,side) = Tuple(row[pair[side]+1] for pair in shared)
    left_rows, right_rows = collect(left.rows), collect(right.rows)
    row_pairs = exact_join_pairs([key(row,1) for (row,_) in left_rows],
        [key(row,2) for (row,_) in right_rows])
    result = Dict{Tuple,Vector{String}}()
    for (l,r) in row_pairs
        lrow,lref = left_rows[l]
        rrow,rref = right_rows[r]
        row = (lrow...,rrow...)
        all(row[a+1] != row[b+1] for (a,b) in distinct) || continue
        values = Tuple(row[i+1] for i in output)
        witness = relation_witness!(evaluation,"and",[lref,rref];detail=[shared,output,distinct,row])
        push!(get!(Vector{String},result,values),witness)
    end
    table = finite_relation_result(evaluation,"join",header,result,[left,right];detail=layout)
    backend = max(length(left_rows),length(right_rows))>32 && !isempty(left_rows) && !isempty(right_rows) ? "galley" : "index"
    return record_relation_operation!(evaluation,"Join",[left,right],layout,table,backend)
end

function exact_count_distinct(evaluation,input,domain,layout)
    groups, distinct = layout["groups"],layout["distinct"]
    header = distinct_count_columns(input.columns,domain.columns,groups,distinct)
    all(table->scope_identity(table.scope) == scope_identity(evaluation.scope),(input,domain)) ||
        error("Cannot count across different relation scopes")
    if isnothing(input.completion_ref) || isnothing(domain.completion_ref)
        return RelationTable(header,evaluation.scope,Dict(),false,false,false,nothing,relation_result_role((input,domain)))
    end
    grouped = Dict{Tuple,Dict{Tuple,Vector{String}}}()
    for (row,ref) in input.rows
        key = Tuple(row[i+1] for i in groups)
        haskey(domain.rows,key) || error("Count input escaped its declared group domain")
        value = Tuple(row[i+1] for i in distinct)
        classes = get!(Dict{Tuple,Vector{String}},grouped,key)
        push!(get!(Vector{String},classes,value),ref)
    end
    rows = Dict{Tuple,Vector{String}}()
    for (key,ref) in domain.rows
        classes = get(grouped,key,nothing)
        count = isnothing(classes) ? 0 : length(classes)
        parents = String[ref,input.completion_ref]
        if !isnothing(classes)
            for (value,witnesses) in classes
                related = relation_witness!(evaluation,"distinct_member",witnesses;detail=[key,value])
                push!(parents,related)
            end
        end
        proof = relation_witness!(evaluation,"distinct_count",parents;detail=[key,count])
        rows[(key...,count)] = [proof]
    end
    table = finite_relation_result(evaluation,"count_distinct",header,rows,[input,domain];detail=layout)
    return record_relation_operation!(evaluation,"CountDistinct",[input,domain],layout,table,"finite")
end

function pure_scalar_ports(name, sorts)
    integer = "Integer"
    boolean = "Boolean"
    if name in ("add","subtract","multiply","less","less_equal")
        sorts == [integer,integer] || error("Expected two integer scalar inputs")
        return name in ("less","less_equal") ? boolean : integer
    elseif name == "equal"
        length(sorts)==2 && allequal(sorts) || error("Equality requires two inputs of the same sort")
        return boolean
    elseif name == "choose"
        length(sorts)==3 && first(sorts)==boolean && sorts[2]==sorts[3] || error("Invalid scalar choice")
        return sorts[2]
    end
    arity = name in ("true","false") ? 0 : name=="not" ? 1 : name in ("and","or") ? 2 :
        error("Unsupported scalar relation operation")
    length(sorts)==arity && all(==(boolean),sorts) || error("Invalid Boolean scalar inputs")
    return boolean
end

function pure_scalar_operator!(signature,name,inputs)
    output = pure_scalar_ports(name,inputs)
    for sort in union(inputs,[output])
        if sort in ("Integer","Boolean") && !any(s->s["id"]==sort,signature["sorts"])
            push!(signature["sorts"],Dict("id"=>sort))
        end
    end
    return semantic_operator!(signature,inputs,output,Dict("kind"=>"PureScalar","operation"=>name);
        version="relation-scalar-v1")
end

function expected_scalar_dependencies(wires,params,registry,definitions)
    dependencies = Set{String}()
    function validate(node)
        kind = node["kind"]
        if kind == "Const"
            value = node["value"]
            node["sort"]!="Boolean" && relation_value(node["sort"],value) || error("Invalid scalar constant")
            name = wire_text(node)
            !haskey(registry[name],"descriptor") && !haskey(definitions,name) ||
                error("Computed values require a scalar call")
        elseif kind == "Call"
            name = node["operator"]
            if haskey(definitions,name)
                if name ∉ dependencies
                    push!(dependencies,name)
                    validate(definitions[name]["body"])
                end
            else
                op = registry[name]
                descriptor = get(op,"descriptor",nothing)
                !isnothing(descriptor) && descriptor["kind"]=="PureScalar" &&
                    pure_scalar_ports(descriptor["operation"],op["inputs"])==op["output"] ||
                    error("Non-scalar call in a predicted row")
            end
            foreach(validate,node["args"])
        elseif kind != "Param"
            error("Scalar relation expressions may only read row parameters")
        end
    end
    for wire in wires
        wire_sort(wire,registry;params)
        validate(wire)
    end
    return sort!(collect(dependencies))
end

function validate_expected_rows_descriptor!(signature,op,registry,definitions)
    layout = op["descriptor"]["layout"]
    Set(keys(layout)) == Set(("version","result_role","parameter_sorts","head","constraint","scalar_dependencies")) &&
        strict_integer(layout["version"]) && layout["version"]==1 && layout["result_role"]=="prediction" ||
        error("Invalid ExpectedRows descriptor")
    isempty(op["inputs"]) && error("ExpectedRows requires an input binding")
    params = [c[1] for sort in op["inputs"] for c in query_columns(signature,sort)]
    params == layout["parameter_sorts"] || error("ExpectedRows parameter sorts differ from its inputs")
    output = first.(query_columns(signature,op["output"]))
    sorts=Set(s["id"] for s in signature["sorts"])
    all(in(sorts),params) && all(in(sorts),output) || error("Undeclared scalar sort in ExpectedRows")
    heads, constraint = layout["head"], layout["constraint"]
    [wire_sort(w,registry;params) for w in heads] == output &&
        wire_sort(constraint,registry;params)=="Boolean" || error("ExpectedRows result sort differs")
    expected_scalar_dependencies([heads;[constraint]],params,registry,definitions)==layout["scalar_dependencies"] ||
        error("ExpectedRows scalar dependencies differ from the actual calls")
    return nothing
end

function expected_rows_operator!(signature,operands,columns,head,constraint;library=[])
    inputs = [operand.sort for operand in operands]
    params = [c[1] for sort in inputs for c in query_columns(signature,sort)]
    registry,definitions = registry_from(signature,library)
    dependencies = expected_scalar_dependencies([head;[constraint]],params,registry,definitions)
    layout = Dict("version"=>1,"result_role"=>"prediction","parameter_sorts"=>params,"head"=>head,
        "constraint"=>constraint,"scalar_dependencies"=>dependencies)
    output = query_sort!(signature,columns)
    validate_expected_rows_descriptor!(signature,Dict("inputs"=>inputs,"output"=>output,
        "descriptor"=>Dict("layout"=>layout)),registry,definitions)
    name = relation_operator!(signature,"ExpectedRows",inputs,output;layout)
    return (;term=Call(name,(op.term for op in operands)...),sort=output)
end

function evaluate_pure_scalar_wire(node,params,registry,definitions)
    kind = node["kind"]
    kind=="Param" && return params[node["index"]+1]
    kind=="Const" && return node["value"]
    kind=="Call" || error("Invalid scalar wire node")
    name = node["operator"]
    args = Tuple(evaluate_pure_scalar_wire(child,params,registry,definitions) for child in node["args"])
    haskey(definitions,name) && return evaluate_pure_scalar_wire(definitions[name]["body"],args,registry,definitions)
    operation = registry[name]["descriptor"]["operation"]
    operation=="true" && return true
    operation=="false" && return false
    operation=="add" && return Base.Checked.checked_add(args...)
    operation=="subtract" && return Base.Checked.checked_sub(args...)
    operation=="multiply" && return Base.Checked.checked_mul(args...)
    operation=="equal" && return args[1]==args[2]
    operation=="less" && return args[1]<args[2]
    operation=="less_equal" && return args[1]<=args[2]
    operation=="not" && return !only(args)
    operation=="and" && return args[1] && args[2]
    operation=="or" && return args[1] || args[2]
    operation=="choose" && return ifelse(args...)
    error("Unsupported scalar relation operation")
end

function exact_expected_rows(evaluation,tables,op,header,registry,definitions)
    layout = op["descriptor"]["layout"]
    rows = Dict{Tuple,Vector{String}}()
    for bindings in Iterators.product((t.rows for t in tables)...)
        params = Tuple(Iterators.flatten(first.(bindings)))
        evaluate_pure_scalar_wire(layout["constraint"],params,registry,definitions) || continue
        output = Tuple(evaluate_pure_scalar_wire(w,params,registry,definitions) for w in layout["head"])
        all(relation_value(column[1],v) for (column,v) in zip(header,output)) || error("Invalid predicted row")
        ref = relation_witness!(evaluation,"predicted_row",last.(bindings);detail=[op["symbol"],params,output])
        push!(get!(Vector{String},rows,output),ref)
    end
    return finite_relation_result(evaluation,"expected_rows",header,rows,tables;detail=op["symbol"],role=:prediction)
end

function apply_relation_operator(evaluation, operation, args, layout)
    operation == "Join" && return exact_relation_join(evaluation,args...,layout)
    operation == "CountDistinct" && return exact_count_distinct(evaluation,args...,layout)
    input = first(args)
    header = input.columns
    rows = Dict{Tuple,Vector{String}}()
    if operation in ("Project","Rename")
        order = layout["columns"] .+ 1
        allunique(order) && all(i->checkbounds(Bool,header,i),order) || error("Invalid column projection")
        operation == "Rename" && length(order) != length(header) && error("Rename must be bijective")
        header = header[order]
        for (row,ref) in input.rows
            values = Tuple(row[index] for index in order)
            push!(get!(Vector{String},rows,values),ref)
        end
    elseif operation == "SelectEqual"
        column = layout["left"] + 1
        other = get(layout,"right",nothing)
        checkbounds(Bool,header,column) || error("Unknown comparison column")
        if isnothing(other)
            relation_value(header[column][1],layout["value"]) || error("Comparison constant sort mismatch")
        else
            other += 1
            checkbounds(Bool,header,other) && header[other] == header[column] || error("Comparison column sort mismatch")
        end
        if isnothing(other)
            pattern = ntuple(i->i == column ? layout["value"] : nothing,length(header))
            for (row,ref) in relation_matching_rows(evaluation,input,pattern)
                rows[row] = [ref]
            end
        else
            for (row,ref) in input.rows
                row[column] == row[other] && (rows[row] = [ref])
            end
        end
    elseif operation == "Union"
        for table in args
            table.columns == header || error("Union columns differ")
            for (row,ref) in table.rows
                push!(get!(Vector{String},rows,row),ref)
            end
        end
    elseif operation == "SafeNegate"
        domain = last(args)
        domain.columns == header || error("Negation domain columns differ")
        all(table->!isnothing(table.completion_ref),args) ||
            return RelationTable(header,evaluation.scope,Dict(),false,false,false,nothing,relation_result_role((input,domain)))
        issubset(keys(input.rows),keys(domain.rows)) || error("Negation input escaped the declared domain")
        for (row,ref) in domain.rows
            haskey(input.rows,row) && continue
            rows[row] = [relation_witness!(evaluation,"finite_negation",
                [ref,input.completion_ref,domain.completion_ref];detail=row)]
        end
    else
        error("Unsupported relation operation " * operation)
    end
    table = finite_relation_result(evaluation,operation,header,rows,args;detail=layout)
    return record_relation_operation!(evaluation,operation,args,layout,table,"finite")
end

function relation_range_digest(table::RelationTable, pattern::Tuple;matching=nothing)
    length(pattern) == length(table.columns) || throw(ArgumentError("Relation read range arity mismatch"))
    selected = if isnothing(matching)
        [(row,witness) for (row,witness) in table.rows if
            all(isnothing(value) || value == row[position] for (position,value) in enumerate(pattern))]
    else
        [(row,witness) for (row,witness) in matching]
    end
    sort!(selected;by=canonical_bytes)
    return relation_sorted_range_digest(table,selected)
end

relation_sorted_range_digest(table,selected) = semantic_hash([table.columns,table.enumerated,
    table.domain_complete,table.witnesses_complete,selected])

function read_relation_range!(evaluation::RelationEvaluation,name,pattern::Tuple)
    table = live_relation_table(evaluation,evaluation.atoms[name])
    matching = relation_matching_rows(evaluation,table,pattern)
    read = RelationRead(name,table.scope,pattern,relation_range_digest(table,pattern;matching),table.completion_ref)
    evaluation.reads[(name,pattern)] = read
    return table
end

function relation_read_current(read::RelationRead,evaluation::RelationEvaluation;preserve_proof=false)
    scope_identity(read.scope) == scope_identity(evaluation.scope) || return false
    table = get(evaluation.atoms,read.name,nothing)
    isnothing(table) && return isnothing(read.digest)
    isnothing(read.digest) && return false
    live = live_relation_table(evaluation,table)
    return (!preserve_proof || live.completion_ref == read.completion_ref) &&
        read.digest == relation_range_digest(live,read.pattern)
end

function relation_page!(evaluation,name,pattern::Tuple,limit;cursor=nothing)
    positive_integer(limit) || throw(ArgumentError("Invalid relation page size"))
    table = live_relation_table(evaluation,evaluation.atoms[name])
    index = table_postings(evaluation,table)
    range = get!(index.ranges,pattern) do
        rows = Tuple{Tuple,String}[(row,ref) for (row,ref) in relation_matching_rows(evaluation,table,pattern)]
        sort!(rows;by=canonical_bytes)
        digest = relation_sorted_range_digest(table,rows)
        binding = semantic_hash([name,scope_identity(table.scope),pattern,digest])
        (;rows,digest,binding)
    end
    rows,digest,binding = range.rows,range.digest,range.binding
    read = RelationRead(name,table.scope,pattern,digest,table.completion_ref)
    evaluation.reads[(name,pattern)] = read
    offset = isnothing(cursor) ? 0 : cursor isa AbstractDict ? get(cursor,"next",nothing) : nothing
    if !isnothing(cursor) && (!(cursor isa AbstractDict) || get(cursor,"read",nothing) != binding ||
            !strict_integer(offset) || !(0 <= offset <= length(rows)))
        return (;execution="invalidated",coverage="unknown",rows=[],cursor=nothing)
    end
    stop = offset + min(limit,length(rows)-offset)
    next = stop < length(rows) ? Dict("read"=>binding,"next"=>stop) : nothing
    coverage = !isnothing(next) ? "partial" : table.enumerated && table.domain_complete ? "complete" : "unknown"
    return (;execution="completed",coverage,rows=rows[offset+1:stop],cursor=next)
end

function evaluate_relation(term, evaluation, signature; slots, library=[],read_set=nothing,purpose=:observation,consumer=nothing)
    purpose in (:observation,:prediction) || error("Invalid relation evaluation purpose")
    purpose == :prediction && evaluation.scope.phase != "before" && error("Prediction requires a before scene")
    registry, definitions = registry_from(signature,library)
    wire = decode_program(term isa AbstractString ? term : render_term(term),registry)
    wire_sort(wire,registry;slots)
    memo = isnothing(COMPRESSION_RUN[]) ? nothing : evaluation.expressions
    # Type checking verifies each operator and library ID against its meaning.
    # The term already supplies the identities of every definition it can call.
    identity = isnothing(memo) ? "" : semantic_hash([evaluation.slot,slots,String(purpose)])
    same(a,b) = a.role == b.role && a.columns == b.columns && a.rows == b.rows &&
        a.enumerated == b.enumerated && a.domain_complete == b.domain_complete &&
        a.witnesses_complete == b.witnesses_complete && a.completion_ref == b.completion_ref
    function record!(reads,parent)
        merge!(evaluation.reads,reads)
        isnothing(parent) || merge!(parent,reads)
    end
    function evaluate(node,parent=nothing)
        isnothing(memo) && return apply(node,parent)
        get(node,"kind",nothing) == "Call" || error("Expected relation operator")
        name = node["operator"]
        if !haskey(definitions,name) && registry[name]["descriptor"]["kind"] == "Atom"
            return apply(node,parent)
        end
        key = (identity,wire_text(node))
        previous = get(memo,key,nothing)
        check = isnothing(previous) ? nothing : @timed begin
            all(read->relation_read_current(read,evaluation;preserve_proof=true),values(previous.reads)) &&
                (isempty(evaluation.withdrawn) || same(live_relation_table(evaluation,previous.table),previous.table))
        end
        if !isnothing(check) && check.value
            deps = String[identity,semantic_hash(scope_identity(evaluation.scope))]
            append!(deps,[semantic_hash([read.name,read.pattern,read.digest,read.completion_ref]) for read in values(previous.reads)])
            # The materialized table points into this very evaluation's proof
            # DAG. Reads include witnessed absences and incomplete domains.
            chosen = compression_choice(:relation,content_hash(last(key)),deps,()->apply(node,parent),
                ()->copy_relation_table(previous.table),same;consumer="finite-relation-query",
                setup_ns=previous.setup_ns,setup_allocated=previous.setup_allocated,
                lookup_ns=compression_ns(check),lookup_allocated=check.bytes)
            record!(previous.reads,parent)
            return chosen.value
        end
        reads = empty(evaluation.reads)
        table = apply(node,reads)
        staged = @timed (;table=copy_relation_table(table),reads)
        scope=scope_identity(evaluation.scope)
        register_relation_consumer!(evaluation,semantic_hash(["relation-expression",scope,key]),
            (;kind=:relation_expression,key,scope),table,reads)
        memo[key] = merge(staged.value,(;setup_ns=compression_ns(staged),setup_allocated=staged.bytes))
        isnothing(parent) || merge!(parent,reads)
        return table
    end
    function apply(node,reads)
        node["kind"] == "Call" || error("Expected relation operator")
        name = node["operator"]
        if haskey(definitions,name)
            return evaluate(instantiate_wire(definitions[name]["body"],node["args"]),reads)
        end
        op = registry[name]
        operation = op["descriptor"]["kind"]
        layout = op["descriptor"]["layout"]
        header = query_columns(signature,op["output"])
        result = if operation == "Atom"
            slot = only(node["args"])
            slot["kind"] == "Slot" && slot["index"] == evaluation.slot ||
                error("Atom context must read from the declared scene binding")
            layout["phase"] == evaluation.scope.phase || error("Atom would read from another phase")
            layout["phase"] == "transition" && evaluation.scope.view != "receipt-source" &&
                error("A receipt transition requires a confirmed source binding")
            name = layout["name"]
            pattern = ntuple(_ -> nothing,length(header))
            table = if haskey(evaluation.atoms,name)
                read_relation_range!(evaluation,name,pattern)
            else
                evaluation.reads[(name,pattern)] = RelationRead(name,evaluation.scope,pattern,nothing)
                RelationTable(header,evaluation.scope,Dict(),false,false,false,nothing)
            end
            (table.role==:observation || purpose==:prediction && table.role==:input) ||
                error("An observed atom requires public evidence")
            key = (name,pattern)
            isnothing(reads) || (reads[key] = evaluation.reads[key])
            table
        else
            operation=="ExpectedRows" && purpose!=:prediction && error("ExpectedRows requires a prediction consumer")
            args = [evaluate(child,reads) for child in node["args"]]
            table = if operation == "ExpectedRows"
                exact_expected_rows(evaluation,args,op,header,registry,definitions)
            else
                apply_relation_operator(evaluation,operation,args,layout)
            end
            live_relation_table(evaluation,table)
        end
        result.columns == header || error("Relation evaluator returned a different header")
        return result
    end
    isnothing(consumer) && return evaluate(wire,read_set)
    reads=Dict{Tuple{String,Tuple},RelationRead}()
    table=evaluate(wire,reads)
    register_relation_consumer!(evaluation,consumer,(kind=:relation_query,scope=scope_identity(evaluation.scope)),table,reads)
    isnothing(read_set) || merge!(read_set,reads)
    return table
end

function relation_member(table, values)
    haskey(table.rows,Tuple(values)) && return proven
    return table.enumerated && table.domain_complete ? disproven : unknown_truth
end

function screen_color(frame, (x,y))
    return checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : nothing
end

function support_relation_truth(before, outputs, operation)
    unread = false
    for (point,observed) in outputs
        expected=support_output_color(before,operation,point)
        if isnothing(expected) || isnothing(observed)
            unread=true
        elseif expected!=observed
            return disproven
        end
    end
    return unread ? unknown_truth : proven
end

"""Compare a compact observed relation with the entire read domain.

Each edit stores x, y, old, new in column-major coordinate order. The read
rectangle outside the edits is an identity relation over the before frame.
"""
function verify_receipt_window(window::ReceiptWindow,before,after)
    window.before_size == (isnothing(before) ? nothing : size(before)) &&
        window.after_size == size(after) || error("Receipt window changed its read extent")
    edits = window.edits
    if window.alignment != :aligned
        isempty(edits) || error("Unaligned receipt has a cross-phase edit")
        return nothing
    end
    size(before) == size(after) && length(edits) % 4 == 0 || error("Malformed screen transition")
    i = 1
    for x in axes(after,2), y in axes(after,1)
        old,new = before[y,x],after[y,x]
        old == new && continue
        i+3 <= length(edits) && (x-1,y-1,old,new) == (edits[i],edits[i+1],edits[i+2],edits[i+3]) ||
            error("Receipt pattern does not reconstruct an observed edit")
        i += 4
    end
    i == length(edits)+1 || error("Receipt pattern contains an unobserved edit")
    return (changed=length(edits) ÷ 4,held=length(after)-length(edits) ÷ 4)
end

"""Read a finite set of screen addresses in one original receipt window.

A transition uses either the previous frame or the pre-action frame. When
continuity breaks the after colors are still observations, while the requested
transition has an open domain. The finite-domain witness is local to the
requested addresses and phase.
"""
function receipt_relation_material(pattern::ReceiptPattern,index,prior,entry,points;from_before=false,signature=nothing)
    frames = entry.observation.frames
    entry.event["event_id"]==pattern.event && entry.event["before_ref"]==pattern.before &&
        (isnothing(prior) || prior.event["event_id"]==pattern.before) &&
        length(frames)==length(pattern.windows) || error("Receipt query requires its original sources")
    checkbounds(frames,index+1)
    right = frames[index+1]
    # In-memory adjacent observations may only carry their predecessor link.
    # The ordinal gates reads inside this evaluation and is never published as a receipt sequence.
    numbered=haskey(entry.event,"sequence")
    isnothing(prior) || haskey(prior.event,"sequence")==numbered ||
        error("Receipt pair mixes numbered and unnumbered sources")
    position=numbered ? entry.event["sequence"] : 1
    sequence=Dict(pattern.event=>position)
    read_prior = from_before || index==0
    left = if read_prior
        isnothing(prior) ? nothing : last(prior.observation.frames)
    else
        frames[index]
    end
    first_window = from_before ? 1 : index+1
    prior_obs=isnothing(prior) ? nothing : prior.observation
    boundary=receipt_source_boundary(prior_obs,entry.observation)
    pattern.boundary==boundary && pattern.before_phase==(isnothing(prior_obs) ? nothing : length(prior_obs.frames)-1) ||
        error("Receipt query changed its original boundary")
    reason=:aligned
    for i in first_window:index+1
        previous_size=i>1 ? size(frames[i-1]) : isnothing(prior_obs) ? nothing : size(last(prior_obs.frames))
        w=pattern.windows[i]
        alignment=i==1 && boundary!=:continuous ? boundary : previous_size==size(frames[i]) ? :aligned : :changed_global_extent
        (w.before_size,w.after_size,w.alignment)==(previous_size,size(frames[i]),alignment) ||
            error("Receipt query changed its window domain")
        reason==:aligned && (reason=alignment)
    end
    aligned = reason==:aligned
    aligned && (isnothing(left) || size(left)!=size(right)) && error("Aligned screen read lost its input")
    reads = copy(sequence)
    if aligned && read_prior
        predecessor=numbered ? prior.event["sequence"] : 0
        predecessor<position || error("Pre-action relation source is out of order")
        reads[pattern.before]=predecessor
    end
    addresses = sort!(unique!(collect(Pixel,points)))
    isempty(addresses) && throw(ArgumentError("Receipt query needs a declared pixel domain"))
    for (x,y) in addresses
        checkbounds(right,y+1,x+1)
    end
    # Stable legacy names for ordinary single-address reads. A larger requested
    # range and a net read have distinct identities even on identical frames.
    suffix = length(addresses)==1 ? join(only(addresses),"-") : semantic_hash(addresses)
    scope_key = from_before ? "pre-action-to-$index" : string(index)
    isnothing(signature) || (scope_key *= "-"*suffix)
    scope(phase) = RelationScope(entry.observation.guid,pattern.event,scope_key,"receipt-source",phase)
    columns = [("Integer","timeless"),("Integer","timeless"),("Color","before"),("Color","after")]
    name = isnothing(signature) ? "screen_transition-"*suffix : "screen_transition"
    transition = RelationEvaluation(scope("transition"),reads,position+1)
    rows = aligned ? [(x,y,Int(left[y+1,x+1]),Int(right[y+1,x+1])) for (x,y) in addresses] : Tuple[]
    observe_relation!(transition,name,columns,rows;event_reads=keys(reads),domain_complete=aligned,enumerated=aligned)
    table = read_relation_range!(transition,name,(nothing,nothing,nothing,nothing))
    expression = isnothing(signature) ? nothing : relation_atom!(signature,name,columns;phase="transition")
    binding=(;evaluation=transition,expression,transition=table)
    if aligned
        return (;binding...,observed=table,read=only(values(transition.reads)),sources=sort!(collect(keys(reads))),reason)
    end
    after = RelationEvaluation(scope("after"),sequence,position+1)
    name = "screen_read-"*suffix
    observe_relation!(after,name,columns[[1,2,4]],[(x,y,Int(right[y+1,x+1])) for (x,y) in addresses];
        event_reads=keys(sequence),domain_complete=true)
    observed = read_relation_range!(after,name,(nothing,nothing,nothing))
    return (;binding...,observed,read=only(values(after.reads)),sources=[pattern.event],reason)
end

function receipt_pixel_query(pattern::ReceiptPattern,index,prior,entry,x,y)
    material=receipt_relation_material(pattern,index,prior,entry,[(x,y)])
    return (;row=only(keys(material.observed.rows)),material.read,material.sources)
end

function consume_receipt_pattern(pattern::ReceiptPattern,prior,entry)
    before = isnothing(prior) ? nothing : last(prior.observation.frames)
    boundary = receipt_source_boundary(isnothing(prior) ? nothing : prior.observation,entry.observation)
    before_phase = isnothing(prior) ? nothing : length(prior.observation.frames)-1
    length(pattern.windows)==length(entry.observation.frames) &&
        pattern.boundary==boundary && pattern.before_phase==before_phase &&
        pattern.public_after==receipt_public_reads(entry.observation) &&
        isequal(pattern.public_before,isnothing(prior) ? nothing : receipt_public_reads(prior.observation)) ||
        error("Receipt pattern is missing real observations")
    windows = map(enumerate(entry.observation.frames)) do (i,after)
        window = pattern.windows[i]
        alignment = i==1 && boundary!=:continuous ? boundary :
            size(before)==size(after) ? :aligned : :changed_global_extent
        window.alignment==alignment || error("Receipt pattern changed the public alignment boundary")
        coverage = verify_receipt_window(window,before,after)
        x,y = isempty(window.edits) ? (0,0) : (Int(window.edits[1]),Int(window.edits[2]))
        query = receipt_pixel_query(pattern,i-1,prior,entry,x,y)
        last(query.row) == after[y+1,x+1] || error("Source relation does not return the observed pixel")
        before = after
        (;phase=i-1,before_size=window.before_size,after_size=window.after_size,
            window.alignment,edits=bytes2hex(window.edits),coverage,query)
    end
    return (;schema_version=1,pattern.event,pattern.before,pattern.before_phase,pattern.boundary,
        pattern.public_before,pattern.public_after,windows)
end

function relation_member(tables::AbstractVector, values; interpretation_complete)
    isempty(tables) && return unknown_truth
    interpretation_complete || return unknown_truth
    results = [relation_member(table,values) for table in tables]
    return all(==(first(results)),results) ? first(results) : unknown_truth
end
