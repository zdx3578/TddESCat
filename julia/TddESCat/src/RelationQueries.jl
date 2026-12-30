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

same_relation(a,b) = a.role == b.role && a.scope == b.scope && a.columns == b.columns && a.rows == b.rows &&
        a.enumerated == b.enumerated && a.domain_complete == b.domain_complete &&
        a.witnesses_complete == b.witnesses_complete && a.completion_ref == b.completion_ref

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
    role_slots::Int
    count_workspace::IdDict{Symbol,NamedTuple}
end

RelationEvaluation(scope, sequences, cutoff; slot=0,dependencies=DependencyIndex(),role_slots=0) =
    RelationEvaluation(scope,sequences,cutoff,slot,Dict(),Dict(),Dict(),IdDict(),Dict(),Set{String}(),dependencies,role_slots,IdDict())

role_atom_name(slot,name) = string("role-slot:",slot,":",name)
relation_slot_identity(evaluation) = evaluation.role_slots==0 ? evaluation.slot : ("before-roles",evaluation.role_slots)

function relation_request(evaluation,slots,purpose,program,range)
    scope,cutoff=scope_identity(evaluation.scope),evaluation.cutoff
    binding=relation_slot_identity(evaluation)
    purpose=String(purpose)
    ref=semantic_hash([scope,cutoff,binding,slots,purpose,program,range])
    return (;ref,scope,cutoff,binding,slots,purpose,program,range)
end

function relation_count_node(request,node,range,operator)
    term=wire_text(node)
    inputs,output=operator["inputs"],operator["output"]
    ref=semantic_hash([request.ref,term,range,inputs,output])
    return (;ref,request,term,operator=node["operator"],range,inputs,output)
end

function bound_relation_atom(evaluation,layout,binding)
    binding["kind"]=="Slot" && layout["phase"]==evaluation.scope.phase ||
        error("Atom has a different scene or phase")
    layout["phase"]=="transition" && evaluation.scope.view!="receipt-source" &&
        error("A receipt transition requires a confirmed source binding")
    slot=binding["index"]
    name=layout["name"]
    if evaluation.role_slots==0
        slot==evaluation.slot || error("Atom context must read from the declared scene binding")
        return name
    end
    layout["phase"]=="before" && 0<=slot<evaluation.role_slots ||
        error("Atom context must read from a declared before role")
    return role_atom_name(slot,name)
end

function table_postings(evaluation,table)
    scope_identity(table.scope) == scope_identity(evaluation.scope) || error("Relation postings belong to another scope")
    return get!(evaluation.postings,table) do
        RelationPostings(Pair{Tuple,String}[],Dict(),Dict())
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

function relation_matching_rows(evaluation,table,pattern;indexed=true)
    length(pattern) == length(table.columns) || throw(ArgumentError("Relation range arity mismatch"))
    bound = findall(!isnothing,pattern)
    isempty(bound) && return table.rows
    all(i->relation_value(table.columns[i][1],pattern[i]),bound) ||
        throw(ArgumentError("Relation range comparison sort mismatch"))
    indexed || return ((row,ref) for (row,ref) in table.rows if all(i->row[i]==pattern[i],bound))
    index = table_postings(evaluation,table)
    isempty(index.rows) && append!(index.rows,table.rows)
    empty = BitSet()
    postings = [get(column_postings(index,i),pattern[i],empty) for i in bound]
    sort!(postings;by=length)
    found = copy(first(postings))
    for candidates in Iterators.drop(postings,1)
        intersect!(found,candidates)
    end
    return (index.rows[position] for position in found)
end

# A qualification is scoped to the actual ingestion call. Diagnostic trials and
# ordinary repeats of the same Julia layout are not regression opportunities.
const INGESTION_JOIN_REUSE = Base.ScopedValues.ScopedValue{Union{Nothing,Base.RefValue{Any}}}(nothing)

function record_join_reuse!(evaluation,id,prior,current,operands)
    capture=INGESTION_JOIN_REUSE[]
    (isnothing(capture) || !isnothing(capture[]) || !isnothing(COMPRESSION_TRIAL[])) && return
    layout(record)=[p isa Tuple ? "tuple" : "array" for p in first(record["detail"])]
    prior_layout,current_layout=layout(prior),layout(current)
    prior_layout==current_layout && return
    capture[]=(;version=1,id,operands,prior=deepcopy(prior),current=deepcopy(current),prior_layout,current_layout,
        evaluation.cutoff)
end

function relation_witness!(evaluation, kind, refs; detail=nothing, events=String[], exact_join=nothing)
    all(haskey(evaluation.witnesses,ref) for ref in refs) || error("Unknown relation witness parent")
    all(haskey(evaluation.sequence_by_event,ref) &&
        evaluation.sequence_by_event[ref] < evaluation.cutoff for ref in events) ||
        error("Relation witness reads evidence past the declared cutoff")
    parents = sort!(unique!(collect(String,refs)))
    record = Dict("kind"=>kind,"parents"=>parents,"detail"=>detail,
        "event_reads"=>sort!(unique!(collect(String,events))),"scope"=>scope_identity(evaluation.scope))
    material=canonical_bytes(record)
    id = "witness-" * content_hash(material)
    prior=get!(evaluation.witnesses,id,record)
    # Typed join layouts may be freshly built or decoded from a publication.
    # Compare the same canonical evidence used to address the witness.
    (prior===record || canonical_bytes(prior)==material) || error("Relation witness digest collision")
    !isnothing(exact_join) && prior!==record && record_join_reuse!(evaluation,id,prior,record,exact_join)
    return id
end

"""Check a proof against live premises and count each underlying event once."""
function relation_support(evaluation,id;memo=Dict{String,NamedTuple}(),dependents=nothing)
    return get!(memo,id) do
        node = evaluation.witnesses[id]
        if !isnothing(dependents)
            for ref in Iterators.flatten((node["event_reads"],node["parents"]))
                push!(get!(Set{String},dependents,ref),id)
            end
        end
        if id in evaluation.withdrawn || !isdisjoint(node["event_reads"],evaluation.withdrawn)
            return (;valid=false,events=Set{String}())
        end
        parents = [relation_support(evaluation,k;memo,dependents) for k in node["parents"]]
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

"""Support states for one append-only proof graph and evidence cutoff."""
struct RelationSupportCache
    evaluation::RelationEvaluation
    memo::Dict{String,NamedTuple}
    dependents::Dict{String,Set{String}}
    withdrawn::Set{String}
end

RelationSupportCache(evaluation) = RelationSupportCache(evaluation,Dict(),Dict(),copy(evaluation.withdrawn))

function relation_support_inputs(evaluation,cache)
    isnothing(cache) && return (memo=Dict{String,NamedTuple}(),dependents=nothing)
    cache.evaluation === evaluation || throw(ArgumentError("Relation support belongs to another evaluation"))
    withdrawn=evaluation.withdrawn
    cache.withdrawn==withdrawn && return (;cache.memo,cache.dependents)
    if !issubset(cache.withdrawn,withdrawn)
        empty!(cache.memo)
        empty!(cache.dependents)
    else
        changed=setdiff(withdrawn,cache.withdrawn)
        pending=collect(changed)
        while !isempty(pending)
            ref=pop!(pending)
            delete!(cache.memo,ref)
            for dependent in get(cache.dependents,ref,())
                dependent in changed && continue
                push!(changed,dependent)
                push!(pending,dependent)
            end
        end
    end
    empty!(cache.withdrawn)
    union!(cache.withdrawn,withdrawn)
    return (;cache.memo,cache.dependents)
end

# A closed empty answer can depend on a nonempty intermediate whose row
# proofs never appear in the answer. Keep its producer alongside the normal
# witness and range postings, so an invalidation reaches the actual readers.
function register_relation_consumer!(evaluation,id,origin,table,reads;inputs=())
    proofs=sort!(unique(collect(values(table.rows))))
    isnothing(table.completion_ref) || push!(proofs,table.completion_ref)
    work=copy(proofs)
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
    union!(refs,seen,inputs)
    watches=[(;kind=:range,space=(read.name,scope_identity(read.scope)...),read.pattern) for read in values(reads)]
    return register_consumer!(evaluation.dependencies,id,origin;reads=collect(refs),watches,proofs)
end

# A checkpoint from before input tracking cannot certify an absence. Retain
# a separate immutable list of the observed ranges and active cuts. Additions
# use the proof graph and range checks. Lifting a cut requires a fresh result
# even when the old intermediate was empty and left no surviving witness.
function relation_cache_receipt(evaluation,reads,owner)
    cuts=isempty(evaluation.withdrawn) ? () : Tuple(sort!(collect(evaluation.withdrawn)))
    return (;owner,cuts,ranges=Tuple(values(reads)))
end

function relation_cache_current(evaluation,entry)
    receipt=get(entry,:receipt,nothing)
    isnothing(receipt) && return false
    length(entry.reads)==length(receipt.ranges) || return false
    all(r->get(entry.reads,(r.name,r.pattern),nothing)==r,receipt.ranges) || return false
    return all(ref->ref in evaluation.withdrawn,receipt.cuts)
end

function apply_relation_impacts!(evaluation;changed=(),updates=(),support=nothing)
    inputs=relation_support_inputs(evaluation,support)
    live=id->haskey(evaluation.witnesses,id) ? relation_support(evaluation,id;inputs...).valid : nothing
    hits=affected_by(evaluation.dependencies;changed,updates,proof_live=live)
    revoked=String[]
    for h in hits
        get(h.origin,:kind,nothing) in (:relation_expression,:relation_query) && h.origin.scope==scope_identity(evaluation.scope) || continue
        h.status==:preserved && all(cause->cause.kind==:read,h.causes) && continue
        push!(revoked,h.id)
    end
    # The witness DAG has already interpreted OR/distinct and completion.
    # Propagate only failed conclusions, never all their raw premises.
    isempty(revoked) && return hits
    for id in invalidate_dependents!(evaluation.dependencies,revoked)
        h=get(evaluation.dependencies.owners,id,nothing)
        isnothing(h) && continue
        if get(h.origin,:kind,nothing)==:relation_expression && h.origin.scope==scope_identity(evaluation.scope)
            ledger=COMPRESSION_RUN[]
            if !isnothing(ledger) && haskey(evaluation.expressions,h.origin.key)
                sample=@timed delete!(evaluation.expressions,h.origin.key)
                physical=(:relation,content_hash(last(h.origin.key)))
                lock(ledger.lock) do
                    ledger.maintenance[physical]=get(ledger.maintenance,physical,0)+compression_ns(sample)
                end
            else
                delete!(evaluation.expressions,h.origin.key)
            end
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

function withdraw_relation_premises!(evaluation,refs;cause=nothing,support_ref=nothing)
    all(ref->haskey(evaluation.sequence_by_event,ref) || haskey(evaluation.witnesses,ref),refs) ||
        throw(ArgumentError("Unknown relation premise"))
    previous = isnothing(OPERATION_RECEIPTS[]) ? nothing : copy(evaluation.withdrawn)
    support=isnothing(support_ref) ? nothing : support_ref[]
    !isnothing(support) && support.evaluation !== evaluation &&
        throw(ArgumentError("Relation support belongs to another evaluation"))
    before=length(evaluation.withdrawn)
    union!(evaluation.withdrawn,refs)
    # Completion of a restricted producer also depends on rows that
    # contributed no positive output. Its version watch costs no full scan.
    updates=before!=length(evaluation.withdrawn) && haskey(evaluation.count_workspace,:demand_versions) ?
        retire_demand_inputs!(evaluation,refs) : ()
    impacts=apply_relation_impacts!(evaluation;changed=refs,updates,support)
    empty!(evaluation.postings)
    if !isnothing(previous) && !isempty(setdiff(evaluation.withdrawn,previous))
        record_operation!("relation_contract","withdraw",length(evaluation.witnesses)) do
            if !isnothing(support_ref) && isnothing(support)
                support_ref[]=RelationSupportCache(evaluation)
            end
            inputs=relation_support_inputs(evaluation,isnothing(support_ref) ? nothing : support_ref[])
            results = Dict(id=>relation_support(evaluation,id;inputs...) for id in keys(evaluation.witnesses))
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
    unchanged=true
    for (row,id) in table.rows
        live = live_relation_witness!(evaluation,id,memo)
        isnothing(live) || (rows[row]=live)
        unchanged &= live==id
    end
    completion = isnothing(table.completion_ref) ? nothing :
        live_relation_witness!(evaluation,table.completion_ref,memo)
    unchanged && completion==table.completion_ref && return table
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
    position(i,header)=strict_integer(i) && 0<=i<length(header)
    function typed_pair(pair,a,b)
        return pair isa Union{Tuple,AbstractVector} && length(pair)==2 &&
            position(pair[1],a) && position(pair[2],b) && a[pair[1]+1]==b[pair[2]+1]
    end
    all(p->typed_pair(p,left,right),shared) || error("Shared relation columns differ in sort or phase")
    allunique(Tuple,shared) || error("Repeated join column pair")
    columns = [left;right]
    all(i->position(i,columns),output) && allunique(output) || error("Invalid ordered join output")
    all(p->typed_pair(p,columns,columns) && p[1]!=p[2],distinct) || error("Invalid join distinction")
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

function finite_relation_result(evaluation, kind, header, rows, tables;
                                detail=nothing,role=relation_result_role(tables),witnessed=false)
    all(table->scope_identity(table.scope) == scope_identity(evaluation.scope),tables) ||
        error("Cannot mix relation evaluation scopes")
    enumerated = all(table->table.enumerated,tables)
    domain_complete = all(table->table.domain_complete,tables)
    complete = enumerated && domain_complete
    completion = complete ? relation_witness!(evaluation,kind * "_complete",
        [table.completion_ref for table in tables];detail) : nothing
    return RelationTable(header,evaluation.scope,witnessed ? rows : emit_relation_rows(evaluation,rows),enumerated,
        domain_complete,all(table->table.witnesses_complete,tables),completion,role)
end

function count_capture_key()
    capture=OPERATION_RECEIPTS[]
    isnothing(capture) && return nothing
    return (content_hash(capture.recorder.store.public_dir),capture.recorder.before_ref)
end

# Only cross this boundary when a reader needs the operation on the wire.
# A change in the length of a distinction or in the kind of a witness must
# not compile another JSON writer for the entire operation. Keep field order
# (the exact bytes are addressed), and leave the operands and row arrays
# shared with the snapshot. Never feed this view back to the evaluator.
Base.@nospecializeinfer function relation_receipt_fields(@nospecialize(x))
    if x isa NamedTuple
        fields=JSON.Object{String,Any}()
        for i in 1:fieldcount(typeof(x))
            fields[String(fieldname(typeof(x),i))]=relation_receipt_fields(getfield(x,i))
        end
        return fields
    elseif x isa Tuple
        items=Vector{Any}(undef,length(x))
        for i in eachindex(items)
            items[i]=relation_receipt_fields(getfield(x,i))
        end
        return items
    end
    return x
end

function record_relation_operation!(evaluation,operation,tables,layout,result,backend;
                                    join=nothing,join_ref=nothing,guard_join=false,fragment=nothing,fragment_ref=nothing,execution=nothing,
                                    count_update=nothing,count_receipt=nothing,
                                    count_method=nothing,count_state=nothing,count_query=nothing,count_reads=nothing,
                                    count_output=nothing,count_delta=nothing)
    isnothing(OPERATION_RECEIPTS[]) && return result
    operation=="Join" && !guard_join && !isnothing(COMPRESSION_TRIAL[]) && return result
    work = sum(t->length(t.rows),tables) + length(result.rows)
    isnothing(join) || (work+=length(join.pairs))
    window_review=isnothing(join) ? nothing : get(join,:window_review,nothing)
    requested=operation=="CountDistinct" && !isnothing(count_query) && !isnothing(count_update) && !isnothing(count_reads)
    unread=!isnothing(count_method) && count_method.status==:unresolved && !isnothing(count_query) && !isnothing(count_reads)
    reference=if !isnothing(count_output)
        count_output.operation
    elseif !isnothing(join_ref)
        join_ref
    elseif !isnothing(fragment)
        fragment_ref
    elseif requested || unread || !isnothing(count_delta)
        Ref{Union{Nothing,String}}(nothing)
    else
        nothing
    end
    sample_scope=(requested || unread || guard_join) && evaluation.scope.frame_ref==OPERATION_RECEIPTS[].recorder.before_ref ?
        :ordinary : nothing
    record_operation!("relations",operation,work;identified=!isnothing(window_review),reference,sample_scope,
            required=sample_scope==:ordinary || !isnothing(fragment) || !isnothing(count_delta)) do
        cutoff=OPERATION_RECEIPTS[].recorder.before_ref
        if !isnothing(join)
            sample_join_delivery!(join.request,backend,cutoff,length(join.pairs),"exact-relation-join";window_review)
        elseif !isnothing(execution)
            sample_join_delivery!(execution,backend,cutoff,nothing,"relation-execution")
        end
        sources = Set{String}()
        memo = Dict{String,NamedTuple}()
        count_evidence=!isnothing(count_update) || !isnothing(count_method) || !isnothing(count_delta)
        with_proofs=!isnothing(join) || count_evidence || !isnothing(fragment)
        function wire(t)
            rows = map(sort!(collect(t.rows);by=x->repr(first(x)))) do (row,ref)
                support = relation_support(evaluation,ref;memo)
                union!(sources,support.events)
                base=(;values=row,sources=sort!(collect(support.events)),valid=support.valid)
                with_proofs ? merge(base,(;witness=ref)) : base
            end
            base=(;columns=t.columns,closed=t.enumerated && t.domain_complete,rows)
            with_proofs || return base
            body=merge(base,(;scope=scope_identity(t.scope),t.enumerated,t.domain_complete,
                t.witnesses_complete,t.completion_ref,role=string(t.role)))
            if (count_evidence || !isnothing(fragment)) && !isnothing(t.completion_ref)
                support=relation_support(evaluation,t.completion_ref;memo)
                union!(sources,support.events)
                return merge(body,(;completion_sources=sort!(collect(support.events)),completion_valid=support.valid))
            end
            return body
        end
        inputs,output = wire.(tables),wire(result)
        info=(;backend,scope=scope_identity(evaluation.scope),layout,inputs,output,sources=sort!(collect(sources)))
        isnothing(fragment) || (info=merge(info,(;fragment)))
        isnothing(execution) || (info=merge(info,(;execution)))
        isnothing(count_method) || (info=merge(info,(;count_method)))
        isnothing(count_delta) || (info=merge(info,(;count_delta)))
        isnothing(count_query) || (info=merge(info,(;count_query)))
        if !isnothing(count_update)
            instance=isnothing(count_query) ? nothing : count_query.ref
            snapshot=semantic_hash(["count-distinct-input-v2",instance,info.scope,count_update.cutoff,count_update.purpose,layout,inputs])
            source_sequence=[[ref,evaluation.sequence_by_event[ref]] for ref in info.sources]
            count_receipt[]=snapshot
            state_digest=count_support_digest(count_state)
            update=merge(count_update,(;evidence_version=3,count_dependency_version=2,instance,snapshot,source_sequence,state_digest))
            if !isnothing(count_output) && all(isnothing,count_query.range) && output.closed && output.witnesses_complete &&
                    output.completion_valid && all(row->row.valid,output.rows) && count_update.delivery.available
                output_snapshot=semantic_hash(["count-distinct-output-v1",count_query.ref,output])
                count_output.snapshot[]=output_snapshot
                if hasproperty(count_output,:public_input)
                    count_output.public_input[]=info.sources==[cutoff]
                end
                previous=count_output.previous
                output_transition=if !isnothing(previous) && previous.capture_cutoff==cutoff && previous.snapshot!=output_snapshot
                    (;operation=previous.operation,before=previous.snapshot,edits=count_output_edits(previous,result))
                else
                    nothing
                end
                update=merge(update,(;evidence_version=4,output_snapshot,output_transition))
            end
            info=merge(info,(;count_update=update))
        end
        if !isnothing(join)
            proof=Dict{String,Any}()
            for ref in values(result.rows)
                node=proof[ref]=evaluation.witnesses[ref]
                if node["kind"]=="or"
                    for parent in node["parents"]
                        proof[parent]=evaluation.witnesses[parent]
                    end
                end
            end
            isnothing(result.completion_ref) || (proof[result.completion_ref]=evaluation.witnesses[result.completion_ref])
            info=merge(info,(;join,proof))
        end
        relation_receipt_fields(info)
    end
    if requested && count_update.delivery.available && !isnothing(reference[])
        request=count_query.request
        push!(count_reads,(;operation=reference[],request=request.ref,node=count_query.ref,
            before=evaluation.scope.frame_ref,program=content_hash(request.program)))
    end
    return result
end

# Wire arrays and tuples have the same identity. Compare a retained
# proof to the exact current pair, including the unprojected values.
function join_field_matches(a,b)
    a===b && return true
    if b isa Union{Tuple,AbstractVector}
        return a isa Union{Tuple,AbstractVector} && length(a)==length(b) &&
            all(join_field_matches(x,y) for (x,y) in zip(a,b))
    end
    return typeof(a)===typeof(b) && isequal(a,b)
end

function check_join_node(node,scope,parents,detail)
    kind=isnothing(detail) ? "or" : "and"
    node isa AbstractDict && length(node)==5 && get(node,"kind",nothing)==kind &&
        get(node,"scope",nothing)==scope && get(node,"parents",nothing)==parents &&
        node["event_reads"] isa AbstractVector && isempty(node["event_reads"]) &&
        join_field_matches(node["detail"],detail) || error("Relation witness digest collision")
end

# Only the exact backend decides which rows match. Reuse the proof DAG by
# full row pair, never by its (possibly many-to-one) projected output.
function maintain_join_proofs(evaluation,left,right,layout,header,left_rows,right_rows,pairs,previous)
    shared,output,distinct=(layout[k] for k in ("shared","output","distinct"))
    current=Dict{Tuple,NamedTuple}()
    groups=Dict{Tuple,Vector{String}}()
    affected=Set{Tuple}()
    inserted=removed=replaced=carried=retained_outputs=0
    old=isnothing(previous) ? nothing : previous.pairs
    reuse=INGESTION_JOIN_REUSE[]
    scope=isnothing(previous) ? nothing : scope_identity(evaluation.scope)
    for (l,r) in pairs
        lrow,lref=left_rows[l]
        rrow,rref=right_rows[r]
        row=(lrow...,rrow...)
        all(row[a+1]!=row[b+1] for (a,b) in distinct) || continue
        key=(lrow,rrow)
        haskey(current,key) && error("Repeated exact join pair")
        group=Tuple(row[i+1] for i in output)
        prior=isnothing(old) ? nothing : get(old,key,nothing)
        same=!isnothing(prior) && (prior.lref,prior.rref)==(lref,rref)
        if same
            carried+=1
            id=prior.id
            parents=lref==rref ? [lref] : lref<rref ? [lref,rref] : [rref,lref]
            check_join_node(evaluation.witnesses[id],scope,parents,(shared,output,distinct,row))
            # A restored array and a freshly constructed tuple have the same
            # content identity. Keep the ingestion comparison observable.
            if !isnothing(reuse) && isnothing(reuse[])
                original=first(evaluation.witnesses[id]["detail"])
                if any((a isa Tuple)!=(b isa Tuple) for (a,b) in zip(original,shared))
                    id==relation_witness!(evaluation,"and",[lref,rref];detail=[shared,output,distinct,row],
                        exact_join=(;left=lrow,right=rrow,lref,rref)) || error("Changed exact join witness")
                end
            end
        else
            inserted+=isnothing(prior)
            replaced+=!isnothing(prior)
            push!(affected,group)
            id=relation_witness!(evaluation,"and",[lref,rref];detail=[shared,output,distinct,row],
                exact_join=(;left=lrow,right=rrow,lref,rref))
        end
        current[key]=(;lref,rref,group,id)
        push!(get!(Vector{String},groups,group),id)
    end
    if !isnothing(old)
        for (key,path) in old
            haskey(current,key) && continue
            removed+=1
            push!(affected,path.group)
        end
    end
    rows=Dict{Tuple,String}()
    for (group,parents) in groups
        if group in affected
            unique!(parents)
            rows[group]=length(parents)==1 ? only(parents) : relation_witness!(evaluation,"or",parents)
        else
            id=previous.rows[group]
            if length(parents)==1
                id==only(parents) || error("Relation witness digest collision")
            else
                check_join_node(evaluation.witnesses[id],scope,sort!(unique!(parents)),nothing)
            end
            rows[group]=id
            retained_outputs+=1
        end
    end
    table=finite_relation_result(evaluation,"join",header,rows,[left,right];detail=layout,witnessed=true)
    completion=(left.completion_ref,right.completion_ref)
    state=(;pairs=current,rows=copy(rows),completion)
    delta=(;inserted,removed,replaced,carried,retained_outputs,rebuilt_outputs=length(rows)-retained_outputs,
        completion_changed=!isnothing(previous) && previous.completion!=completion)
    return (;table,state,delta)
end

# A cut may name the conjunction itself or the projection certificate.
# Never attach a physical receipt claiming all pairs to a smaller answer.
function current_join_result(evaluation,table,query,capture)
    live=live_relation_table(evaluation,table)
    live!==table && !isnothing(capture) && !isnothing(query) && hasproperty(query,:delivery) &&
        error("Cannot publish a guard with a withdrawn join proof")
    return live
end

function tracked_join_result(evaluation,left,right,layout,header,left_rows,right_rows,joined,context,query,work)
    (;request,term)=query
    headers=[Any[t.columns,string(t.role)] for t in (left,right)]
    instance=semantic_hash(["joined-pairs/v1",request.ref,term,context.definitions,layout,headers])
    # An enclosing comparison may return a direct recomputation. Give it
    # a proof of its own without advancing the accepted predecessor.
    detached=get(query,:detached,false)
    workspace=detached ? IdDict{Symbol,NamedTuple}() : evaluation.count_workspace
    last=get(workspace,:join_proofs,nothing)
    capture=count_capture_key()
    prior=count_predecessor(last,instance)
    if !isnothing(prior)
        if prior.capture!=capture || prior.owner!==evaluation.witnesses ||
                (!isnothing(capture) && isnothing(prior.operation)) ||
                !all(path->haskey(evaluation.witnesses,path.id),values(prior.state.pairs)) ||
                !all(id->haskey(evaluation.witnesses,id),values(prior.state.rows))
            prior=nothing
        end
    end
    step=maintain_join_proofs(evaluation,left,right,layout,header,left_rows,right_rows,joined.pairs,
        isnothing(prior) ? nothing : prior.state)
    live=current_join_result(evaluation,step.table,query,capture)
    live===step.table || return live
    previous=isnothing(prior) ? nothing : prior.operation
    maintenance=(;version=1,instance,previous,request,term,step.delta...)
    join_ref=Ref{Union{Nothing,String}}(nothing)
    join=(;joined.request,joined.pairs,left=first.(left_rows),right=first.(right_rows),context,maintenance)
    hasproperty(joined,:window_review) && (join=merge(join,(;joined.window_review)))
    guard_join=hasproperty(query,:delivery)
    record_relation_operation!(evaluation,"Join",[left,right],layout,step.table,joined.backend;join,join_ref,guard_join)
    if guard_join
        !isnothing(OPERATION_RECEIPTS[]) && isnothing(join_ref[]) && error("Guard join lost its original operation")
        query.delivery[]=join_ref[]
    end
    detached && return step.table
    history=count_instance_history(last,instance,capture)
    workspace[:join_proofs]=(;instance,capture,history,row_count=work,operation=join_ref[],
        owner=evaluation.witnesses,step.state)
    return step.table
end

include("JoinOperands.jl")

function exact_relation_join(evaluation,left,right,layout;reads=(),attribute_columns=(),route=nothing,
                             maintenance_request=nothing)
    if !isnothing(maintenance_request) && hasproperty(maintenance_request,:delivery)
        maintenance_request.delivery[]=nothing
    end
    domains=(scope_identity(evaluation.scope),scope_identity(left.scope),scope_identity(right.scope))
    if !(domains[1]==domains[2]==domains[3])
        record_operation!("relation_contract","different_join_domains",length(left.rows)+length(right.rows)) do
            (;domains,events=unique([left.scope.frame_ref,right.scope.frame_ref]),left=left.columns,right=right.columns)
        end
        error("Cannot join different relation scopes")
    end
    shared, output, distinct = (layout[key] for key in ("shared","output","distinct"))
    header = joined_columns(left.columns,right.columns,shared,output,distinct)
    isnothing(INGESTION_JOIN_REUSE[]) || restore_before_layout_change!(evaluation,layout)
    # Direct and nested calls can hold unfiltered inputs from an earlier read.
    # Rebind before estimating work or admitting a cached pair.
    if !isempty(evaluation.withdrawn)
        same=left===right
        left=live_relation_table(evaluation,left)
        right=same ? left : live_relation_table(evaluation,right)
    end
    key(row,side) = Tuple(row[pair[side]+1] for pair in shared)
    left_rows, right_rows = collect(left.rows), collect(right.rows)
    types=(;left=Tuple(left.columns[a+1][1] for (a,_) in shared),right=Tuple(right.columns[b+1][1] for (_,b) in shared))
    # A varying read pattern, empty input, or tuple width must not specialize
    # the entire physical planner. Keep all values and column order intact.
    inputs=sort!(unique(NamedTuple[(name=r.name,pattern=r.pattern,digest=r.digest,completion=r.completion_ref) for r in reads]);
        by=canonical_bytes)
    chain=JOIN_DEFINITION_CONTEXT[]
    definitions=isempty(chain) && !isempty(attribute_columns) ? Tuple(unique(c.definition for c in attribute_columns)) : chain
    context=(;types,layout,definitions,attribute_columns,before=evaluation.scope.frame_ref,cutoff=evaluation.cutoff,reads=inputs)
    JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION && (context=(;context...,pair_version=exact_join_version()))
    joined=execute_exact_join(Tuple[key(row,1) for (row,_) in left_rows],Tuple[key(row,2) for (row,_) in right_rows];
        consumer="exact-relation-join",request_context=context)
    isnothing(route) || push!(route,joined.backend)
    capture=OPERATION_RECEIPTS[]
    work=length(left_rows)+length(right_rows)+2length(joined.pairs)
    if !isnothing(maintenance_request) && work<=4096 &&
            (isnothing(COMPRESSION_TRIAL[]) || get(maintenance_request,:detached,false)) &&
            (isnothing(capture) || capture.recorder.before_ref==evaluation.scope.frame_ref)
        return tracked_join_result(evaluation,left,right,layout,header,left_rows,right_rows,joined,context,
            maintenance_request,work)
    end
    result = Dict{Tuple,Vector{String}}()
    dense=length(joined.pairs)>64 && length(left_rows)+length(right_rows)<=2length(joined.pairs)
    encoder=dense && isnothing(INGESTION_JOIN_REUSE[]) ?
        JoinOperands(evaluation,shared,output,distinct,length(left_rows),length(right_rows)) : nothing
    for (l,r) in joined.pairs
        lrow,lref = left_rows[l]
        rrow,rref = right_rows[r]
        row = (lrow...,rrow...)
        all(row[a+1] != row[b+1] for (a,b) in distinct) || continue
        values = Tuple(row[i+1] for i in output)
        detail=[shared,output,distinct,row]
        witness = if isnothing(encoder)
            relation_witness!(evaluation,"and",[lref,rref];detail,exact_join=(;left=lrow,right=rrow,lref,rref))
        else
            join_conjunction!(evaluation,encoder,l,r,left_rows[l],right_rows[r],detail)
        end
        push!(get!(Vector{String},result,values),witness)
    end
    finished = isnothing(encoder) ? emit_relation_rows(evaluation,result) : emit_join_outputs!(evaluation,result,encoder.scope)
    table = finite_relation_result(evaluation,"join",header,finished,[left,right];detail=layout,witnessed=true)
    live=current_join_result(evaluation,table,maintenance_request,capture)
    (live!==table || isnothing(capture)) && return live
    join=(;joined.request,joined.pairs,left=first.(left_rows),right=first.(right_rows),context)
    hasproperty(joined,:window_review) && (join=merge(join,(;joined.window_review)))
    return record_relation_operation!(evaluation,"Join",[left,right],layout,table,joined.backend;join)
end

function three_join_shape(node,registry,definitions)
    function descriptor(term)
        term["kind"]=="Call" && !haskey(definitions,term["operator"]) || return nothing
        return registry[term["operator"]]["descriptor"]
    end
    kind(term)=isnothing(descriptor(term)) ? nothing : descriptor(term)["kind"]
    first_join,c=node["args"]
    kind(first_join)=="Join" || return nothing
    a,b=first_join["args"]
    kind(a)==kind(b)=="Atom" || return nothing
    # An atom or a positive filter is safe. Never move the contraction
    # through a count, negation, definition, unresolved range or recursion.
    (kind(c)=="Atom" || kind(c)=="SelectEqual" && kind(only(c["args"]))=="Atom") || return nothing
    selection=kind(c)=="Atom" ? nothing : descriptor(c)["layout"]
    !isnothing(selection) && !isnothing(get(selection,"right",nothing)) && return nothing
    atoms=(a,b,isnothing(selection) ? c : only(c["args"]))
    all(t->t["args"]==[wire_slot(0)],atoms) || return nothing
    names=map(t->descriptor(t)["layout"]["name"],atoms)
    inner,outer=descriptor(first_join)["layout"],descriptor(node)["layout"]
    (isempty(inner["shared"]) || isempty(outer["shared"])) && return nothing
    return (;a,b,c,first_join,inner,outer,names,selection)
end

function join_triple_rows(rows,inner,outer,triples)
    # Several derivations can project to one intermediate row. Retain
    # every contributor to it, but join that row with C only once.
    contributors=Dict{Tuple,Set{Tuple{Int,Int}}}()
    matches=Set{Tuple{Tuple,Int}}()
    valid(row,layout)=all(row[i+1]!=row[j+1] for (i,j) in layout["distinct"])
    for (a,b,c) in triples
        row=(rows[1][a]...,rows[2][b]...)
        valid(row,inner) || continue
        projected=Tuple(row[i+1] for i in inner["output"])
        valid((projected...,rows[3][c]...),outer) || continue
        push!(get!(Set{Tuple{Int,Int}},contributors,projected),(a,b))
        push!(matches,(projected,c))
    end
    return (;contributors,matches)
end

function materialize_three_join(evaluation,tables,rows,layout,triples,header)
    inner,outer=layout.inner,layout.outer
    paths=join_triple_rows(rows,inner,outer,triples)
    function conjunction(left,right,row,join)
        detail=[join["shared"],join["output"],join["distinct"],row]
        return relation_witness!(evaluation,"and",[left,right];detail)
    end
    grouped=Dict{Tuple,Vector{String}}()
    for (projected,origins) in paths.contributors
        grouped[projected]=[conjunction(tables[1].rows[rows[1][a]],tables[2].rows[rows[2][b]],
            (rows[1][a]...,rows[2][b]...),inner) for (a,b) in origins]
    end
    intermediate=emit_relation_rows(evaluation,grouped)
    results=Dict{Tuple,Vector{String}}()
    for (value,c) in paths.matches
        row=(value...,rows[3][c]...)
        proof=conjunction(intermediate[value],tables[3].rows[rows[3][c]],row,outer)
        push!(get!(Vector{String},results,Tuple(row[i+1] for i in outer["output"])),proof)
    end
    # The inner rows above cover only the required paths. Never publish or
    # cache that subset as a complete intermediate relation.
    first_complete=relation_witness!(evaluation,"join_complete",
        [tables[1].completion_ref,tables[2].completion_ref];detail=inner)
    complete=relation_witness!(evaluation,"join_complete",[first_complete,tables[3].completion_ref];detail=outer)
    return RelationTable(header,evaluation.scope,emit_relation_rows(evaluation,results),true,true,true,complete,
        relation_result_role(tables))
end

include("GuardJoinSettlement.jl")

function prepare_three_join(ledger,evaluation,tables,layout)
    all(t->t.enumerated && t.domain_complete && t.witnesses_complete && !isnothing(t.completion_ref) &&
        scope_identity(t.scope)==scope_identity(evaluation.scope) && t.role==:observation,tables) || return nothing
    sizes=map(t->length(t.rows),tables)
    (minimum(sizes)>0 && max(sizes[1],sizes[2])>32 && sum(sizes)<=4096 && prod(sizes)<=2^22) || return nothing
    inner,outer=layout.inner,layout.outer
    a,b,c=map(t->t.columns,tables)
    first_header=joined_columns(a,b,inner["shared"],inner["output"],inner["distinct"])
    header=joined_columns(first_header,c,outer["shared"],outer["output"],outer["distinct"])
    rows=map(t->collect(keys(t.rows)),tables)
    path=three_join_keys(rows,inner,outer)
    (isnothing(path) || !bounded_three_join(path)) && return nothing
    selection=selective_join_plan(path)
    sizes_join=selection.sizes
    # Only try a sparse plan when pruning whole paths can reduce the first
    # intermediate and every possible trial result remains bounded.
    0<sizes_join.triples<sizes_join.inner && sum(sizes)+sizes_join.triples+sizes_join.inner<=4096 || return nothing
    galley=join_backend_version()
    types=(;left=Tuple(a[i+1][1] for (i,_) in inner["shared"]),
        right=Tuple(b[j+1][1] for (_,j) in inner["shared"]))
    previous=semantic_hash(exact_join_digests("exact-relation-join",galley,"default",types,inner,path.first_key...))
    repeats=lock(() -> get(ledger.exact_joins.census,previous,0),ledger.lock)
    repeats>0 || return nothing
    contract=Any[THREE_JOIN_VERSION,galley,"supported_paths",layout,[a,b,c]]
    JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION && push!(contract,exact_join_version())
    scope=semantic_hash(contract)
    dependencies=sort!([semantic_hash([i,rows[i]]) for i in 1:3])
    return (;scope,dependencies,galley,previous,repeats,header,rows,path,sizes_join,selection)
end

struct RejectedThreeJoin <: Exception
    reason::String
end

function three_join_output_digest(value)
    # Same canonical material as compression_operand(:relation). No proof
    # object is reused when a subsequent frame has the same physical keys.
    return semantic_hash(compression_wire((;value.columns,value.rows,value.enumerated,value.domain_complete,
        value.witnesses_complete,value.completion_ref)))
end

function execute_three_join(evaluation,tables,layout,prepared,request,term,shape,meter,delivery_ref)
    ledger=COMPRESSION_RUN[]
    plan=prepared.value
    key=(:relation,plan.scope,semantic_hash(plan.dependencies))
    # compression_choice uses this reentrant lock. Keep the delivery and its
    # paired operands together even if another reader asks for the same plan.
    owner=lock(ledger.lock) do
        get!(ReentrantLock,ledger.owners,key)
    end
    return lock(owner) do
        query_mark!(meter,:acquire)
        deliver_three_join!(ledger,key,evaluation,tables,layout,prepared,request,term,shape,meter,delivery_ref)
    end
end

# The previous compression decision belongs to the physical plan, not to a
# proof digest. Keep its baseline separate from all imported witnesses.
function accept_three_join!(evaluation,env,prior,decision)
    if env!==evaluation
        for (ref,proof) in env.witnesses
            existing=get!(evaluation.witnesses,ref,proof)
            (existing===proof || canonical_bytes(existing)==canonical_bytes(proof)) || error("Join witness collision")
        end
    end
    before=isnothing(prior) ? EMPTY_COMPRESSION_COSTS : prior.total
    return (;(k=>v-before[k] for (k,v) in pairs(decision.total))...)
end

function deliver_three_join!(ledger,key,evaluation,tables,layout,prepared,request,term,shape,meter,delivery_ref)
    plan=prepared.value
    inner,outer=layout.inner,layout.outer
    generation=ledger.exact_joins.generation
    prior=lock(() -> get(ledger.choices,key,nothing),ledger.lock)
    previous=isnothing(prior) ? semantic_hash([THREE_JOIN_VERSION,generation,plan.scope,last(key)]) : prior.delivery_root
    # Price each trial from its own proof dictionary. The live evaluator
    # receives only the selected proof DAG and its already recorded reads.
    function scratch()
        local_evaluation=RelationEvaluation(evaluation.scope,evaluation.sequence_by_event,evaluation.cutoff;
            slot=evaluation.slot,role_slots=evaluation.role_slots)
        for t in tables, ref in Iterators.flatten((values(t.rows),(t.completion_ref,)))
            local_evaluation.witnesses[ref]=evaluation.witnesses[ref]
        end
        return local_evaluation
    end
    source=Ref{Any}(nothing)
    alternate=Ref{Any}(nothing)
    contracted=Ref{Any}(nothing)
    route=String[]
    function binary()
        env=isnothing(COMPRESSION_TRIAL[]) ? evaluation : scratch()
        source[]=env
        first=exact_relation_join(env,tables[1],tables[2],inner;route)
        return exact_relation_join(env,first,tables[3],outer;route)
    end
    function fused()
        env=alternate[]=scratch()
        result=try
            indexed_join_triples(plan.path,plan.selection)
        catch err
            err isa Union{InterruptException,OutOfMemoryError,StackOverflowError} && rethrow()
            throw(RejectedThreeJoin(string(typeof(err))))
        end
        isnothing(result) && throw(RejectedThreeJoin("row_identity_or_cardinality"))
        contracted[]=result
        return materialize_three_join(env,tables,plan.rows,layout,result.triples,plan.header)
    end
    choice=try
        compression_choice(:relation,plan.scope,plan.dependencies,binary,fused,same_relation;
            consumer="three-relation-join/v3",default_alternative=false,lookup_ns=compression_ns(prepared),
            lookup_allocated=prepared.bytes)
    catch err
        err isa RejectedThreeJoin || rethrow()
        record_operation!("join_planning","rejected",1) do
            (;version=THREE_JOIN_VERSION,plan.scope,plan.dependencies,err.reason)
        end
        return nothing
    end
    query_mark!(meter,:choice)
    env=choice.alternate ? alternate[] : source[]
    full_third=isnothing(shape.selection) ? nothing : sort!(collect(keys(evaluation.atoms[shape.names[3]].rows));by=canonical_bytes)
    decision=lock(() -> ledger.choices[key],ledger.lock)
    charges=accept_three_join!(evaluation,env,prior,decision)
    paired=!isnothing(source[]) && !isnothing(alternate[])
    output=three_join_output_digest(choice.value)
    if paired
        selected=choice.alternate ? decision.operands.alternative : decision.operands.direct
        selected.sha256==output || error("Three-input delivery changed its selected operand")
    end
    delivery=(;ordinal=decision.uses,paired,binary=route,output,operands=paired ? decision.operands : nothing)
    fragment=(;version=THREE_JOIN_VERSION,pair_version=exact_join_version(),generation,request,term,delivery,shape.names,shape.selection,full_third,plan.galley,scheduler="supported_paths",plan.previous,
        plan.repeats,plan.scope,plan.dependencies,plan.path.middle,plan.sizes_join,plan.rows,plan.selection.support,
        index=isnothing(contracted[]) ? nothing : contracted[].index,
        triples=isnothing(contracted[]) ? nothing : contracted[].triples)
    fragment_ref=Ref{Union{Nothing,String}}(nothing)
    backend=choice.alternate ? "indexed_paths" : "binary"
    result=record_relation_operation!(evaluation,"JoinFragment",tables,layout,choice.value,backend;fragment,fragment_ref)
    isnothing(fragment_ref[]) && error("Three-input delivery lost its original query")
    # Fixed-size commitment survives remeasurement, which replaces the
    # ledger's most recent paired operands. Operations carry the older ones.
    delivery_root=semantic_hash([previous,fragment_ref[]])
    lock(ledger.lock) do
        ledger.choices[key]=merge(decision,(;delivery_root))
    end
    query_mark!(meter,:publication)
    publish_query_cost!(meter,"three_join",(;operation=fragment_ref[],charges))
    isnothing(delivery_ref) || (delivery_ref[]=fragment_ref[])
    return result
end

function named_before_join_attribute(signature,registry,definitions,node,column,side)
    input_column=column
    path=NamedTuple[]
    while node["kind"]=="Call"
        name=node["operator"]
        if haskey(definitions,name)
            node["args"]==[wire_slot(0)] || return nothing
            header=before_residual_header(signature,definitions[name])
            isnothing(header) && return nothing
            checkbounds(Bool,header,column+1) || return nothing
            sort,phase=header[column+1]
            sort in ("Integer","Color") || return nothing
            return (;definition=name,column,sort,phase,side,input_column,path)
        end
        operation_ref=get(registry,name,nothing)
        isnothing(operation_ref) && return nothing
        descriptor=operation_ref["descriptor"]
        operation=descriptor["kind"]
        operation in ("Project","Rename","SelectEqual") && length(node["args"])==1 || return nothing
        layout=descriptor["layout"]
        source_column=operation=="SelectEqual" ? column : layout["columns"][column+1]
        push!(path,(;operator=name,operation,layout,output_column=column,source_column))
        column=source_column
        node=only(node["args"])
    end
    return nothing
end

count_projection(row,columns) = Tuple(row[i+1] for i in columns)

function count_support_group!(grouped,key,value,ref)
    classes = get!(Dict{Tuple,Vector{String}},grouped,key)
    proofs=push!(get!(Vector{String},classes,value),ref)
    return length(proofs)==1
end

function complete_count_support(input,domain,groups,distinct)
    grouped = Dict{Tuple,Dict{Tuple,Vector{String}}}()
    for (row,ref) in input.rows
        key=count_projection(row,groups)
        haskey(domain.rows,key) || error("Count input escaped its declared group domain")
        count_support_group!(grouped,key,count_projection(row,distinct),ref)
    end
    return grouped
end

# These local mathematical models use symbolic row positions and proof IDs.
# The cache holds no input rows or evidence from any relation evaluation.
const COUNT_SUPPORT_CERTIFICATES = (lock=ReentrantLock(),bounds=Dict{Int,NamedTuple}())
const COUNT_SUPPORT_PLANS = (lock=ReentrantLock(),plans=Dict{Tuple,NamedTuple}())
const COUNT_SUPPORT_PLAN_LIMIT = 32

function count_deletion_distinction(bound)
    bound==1 && return nothing
    present(n) = n > 0
    function delete_one(n,_)
        n == 0 && return (;legal=false)
        next=n-1
        return (;legal=true,next,output=Int(present(next))-Int(present(n)))
    end
    refined=dynamic_state_partition(0:bound,(:delete_one,),present,delete_one;complete_domain=true)
    index=findfirst(r->r.left==bound-1 && r.right==bound && r.round>0,refined.splits)
    return isnothing(index) ? nothing : refined.splits[index]
end

function learn_count_support(bound)
    states=vec(collect(Iterators.product(ntuple(_->0:2,bound)...)))
    labels=[(kind,i,proof) for i in 1:bound for (kind,proof) in
        ((:delete,0),(:insert,1),(:insert,2),(:replace,1),(:replace,2))]
    present(state)=any(!iszero,state)
    proof_query(state)=(;present=present(state),proofs=Tuple(sort!(unique([ref for ref in state if ref!=0]))))
    function change(state,label)
        kind,i,proof=label
        old=state[i]
        legal=kind==:delete ? old!=0 : kind==:insert ? old==0 : old!=0 && old!=proof
        legal || return (;legal=false)
        next=Base.setindex(state,proof,i)
        summary=proof_query(next)
        return (;legal,next,output=(;count_delta=Int(summary.present)-Int(present(state)),proofs=summary.proofs))
    end
    stable=dynamic_state_partition(states,labels,proof_query,change;complete_domain=true)
    reads=Dict(state=>proof_query(state) for state in states)
    candidates=((:projection_exists,present),(:group_support_count,s->count(!iszero,s)),
                (:projected_witnesses,proof_query),(:row_witnesses,identity))
    reviews=map(candidates) do (candidate,summary)
        factor=factor_query(Dict(s=>summary(s) for s in states),stable.partition;max_work=length(states))
        if !isempty(factor.disagreements)
            conflict=first(sort!(collect(values(factor.disagreements));by=r->(r.left,r.right)))
            formula=dynamic_formula(conflict.left,conflict.right,reads,labels,change,length(states))
            if !isnothing(formula)
                return (;candidate,status=:refuted,
                    distinction=(;conflict.left,conflict.right,summary=summary(conflict.left),formula))
            end
        end
        return (;candidate,status=stable.complete && factor.sufficient ? :sufficient : :unresolved,distinction=nothing)
    end
    # Every pair separated by the stable future partition is an obligation.
    # Only a single sufficient summary can use this compiler's one-state ABI.
    pairs_to_split=Tuple[]
    clauses=BitSet[]
    ordered=sort(states)
    for (i,a) in pairs(ordered), b in @view ordered[i+1:end]
        stable.partition[a]==stable.partition[b] && continue
        push!(pairs_to_split,(a,b))
        push!(clauses,BitSet(j for (j,(_,summary)) in pairs(candidates) if summary(a)!=summary(b)))
    end
    cover=minimal_distinction_cover(clauses;sources=pairs_to_split)
    selected=cover.status==:covered && length(cover.selected)==1 ? only(cover.selected) : nothing
    !isnothing(selected) && reviews[selected].status!=:sufficient && (selected=nothing)
    # Rebuild the finite family from bound instead of writing all pairs in
    # every operation receipt. Keep the original private witness for each term.
    necessity=(;cover.status,cover.selected,cover.deletion,requirements=length(cover.requirements),
        digest=semantic_hash(cover.requirements))
    return (;bound,states=length(states),labels=length(labels),complete=stable.complete,
        distinction=count_deletion_distinction(bound),candidates=reviews,necessity,
        selected=isnothing(selected) ? nothing : reviews[selected].candidate)
end

function count_support_certificate(bound)
    return lock(COUNT_SUPPORT_CERTIFICATES.lock) do
        get!(() -> learn_count_support(bound),COUNT_SUPPORT_CERTIFICATES.bounds,bound)
    end
end

# The projection always uses the current physical columns, including
# fixed context and the complete target. Only the logical distinction
# calculation is reusable across layouts or scalar sorts.
function count_key_collision(rows,key,target)
    seen=Dict{Tuple,Int}()
    for (i,row) in pairs(rows)
        j=get!(seen,map(k->row[k+1],key),i)
        i==j && continue
        all(k->rows[j][k+1]==row[k+1],target) && continue
        return (j,i)
    end
    return nothing
end

# A two-port decoder can use the same incremental key search as a
# receipt when its complete requested answer is exactly those two ports.
# The remaining physical columns must exactly equal its fixed context.
function count_pair_binding(rows,ports,memory)
    physical=(ports[1]+1,ports[2]+1)
    proof=sparse_count_cover(rows,(;op=:different),memory,physical).proof
    capture_cover_trace!(:count_decoder,proof) do
        [[(rows[a][c],rows[b][c]) for c in physical]
            for r in proof.requirements for (a,b) in (r.source,)]
    end
    return (;selected=Tuple(ports[i] for i in proof.selected),proof)
end

"""Separate colliding rows of a concrete relation using only readable columns.
For a decoder, pairs need separation only when the omitted values disagree.
Each new clause is an actual failed lookup under the previous cover."""
function count_key_cover(rows,fixed,available,target)
    memory=role_memory()
    if !isnothing(memory) && available isa NTuple{2,Int} && target===available &&
            fixed isa Tuple{Vararg{Int}} && rows isa Vector && !isempty(rows) &&
            isconcretetype(eltype(rows)) && eltype(rows)<:Tuple{Vararg{Union{Bool,Int,UInt8,String}}}
        width=fieldcount(eltype(rows))
        if width==length(fixed)+2 && all(k->k in available || k in fixed,0:width-1)
            return count_pair_binding(rows,available,memory)
        end
    end
    clauses=BitSet[]
    sources=Tuple{Int,Int}[]
    while true
        choice=solve_distinction_cover(memory,clauses,sources)
        choice.status==:unseparated && return nothing
        selected=Tuple(available[i] for i in choice.selected)
        key=(fixed...,selected...)
        collision=count_key_collision(rows,key,target)
        if isnothing(collision)
            proof=bind_role_template(choice,sources)
            capture_cover_trace!(:count_decoder,proof) do
                length(available)>64 ? nothing :
                    [[(rows[a][c+1],rows[b][c+1]) for c in available] for (a,b) in sources]
            end
            return (;selected,proof)
        end
        length(clauses)<64 || return nothing
        a,b=collision
        push!(sources,collision)
        cut=BitSet()
        for (i,c) in pairs(available)
            x,y=rows[a][c+1],rows[b][c+1]
            # Permit rebinding only after the current logical ports have
            # concrete, identical equality sorts at the separating pair.
            if !(x isa Union{Bool,Int,UInt8,String} && typeof(x)===typeof(y))
                memory=nothing
            end
            x!=y && push!(cut,i)
        end
        push!(clauses,cut)
    end
end

"""Derive a lossless encoding for this exact operand, not a permanent
functional dependency of its schema. A new input must pass the same search."""
function count_key_derivation(input,groups,distinct,omitted)
    n=length(input.rows)
    width=length(input.columns)
    (isempty(omitted) || n<2) && return (;status=:no_reduction)
    (width<=16 && n<=4096 && n*width<=32768) || return (;status=:work_limit)
    rows=sort!(collect(keys(input.rows));by=canonical_bytes)
    return derive_ordered_count_keys(rows,width,groups,distinct,omitted)
end

# The two collision searches inspect equality *within each column* of
# the canonically ordered operand. Under a column-wise bijection every
# first collision, competing clause, decoder class and size cost is equal.
# Store no prior row values, event evidence, dictionaries or output facts.
function count_equality_pattern(rows,width)
    columns=[Dict{Any,Int}() for _ in 1:width]
    return [[get!(columns[i],row[i],length(columns[i])+1) for i in 1:width] for row in rows]
end

function count_key_search(rows,width,groups,distinct,omitted,previous)
    pattern=semantic_hash(count_equality_pattern(rows,width))
    if !isnothing(previous) && previous.pattern==pattern && previous.derivation.status==:lossless
        return (;pattern,status=:reused,previous.derivation)
    end
    derivation=derive_ordered_count_keys(rows,width,groups,distinct,omitted)
    return (;pattern,status=isnothing(previous) ? :cold : :changed,derivation)
end

function count_key_family(query,layout,input,domain)
    request=query.request
    scope=request.scope
    scope[1]=="visible-frame" && scope[3]=="components-exact" && scope[5]=="before" &&
        request.binding==0 && request.slots==["SceneBefore"] && all(isnothing,request.range) &&
        all(isnothing,query.range) && input.role==domain.role==:observation || return nothing
    headers=[Any[t.columns,string(t.role)] for t in (input,domain)]
    return semantic_hash(["count-key-template/v1",scope[1],scope[3],scope[4],scope[5],
        request.binding,request.slots,request.purpose,request.program,request.range,
        query.term,query.range,layout,headers])
end

function count_key_lookup(costs,family)
    # A concurrent search may finish and publish before this one. Record the
    # prefix observed under the publication lock, not the eventual call order.
    return lock(costs.lock) do
        (;previous=get(costs.key_plans,family,nothing),issued_after=costs.calls,lookup_ns=time_ns())
    end
end

# Unlike the evaluation's state, this template contains no cell, group name,
# event or witness. Positions refer to canonical input order, starting at one.
struct CountKeyTopology
    program::String
    supports::Vector{Vector{Int}}
    entries::Vector{Vector{Int}}
    digest::String
end

function count_position_classes(key,ordered)
    index=Dict{Tuple,Int}()
    classes=Vector{Int}[]
    for (position,row) in pairs(ordered)
        bucket=get!(index,key(row)) do
            push!(classes,Int[])
            length(classes)
        end
        push!(classes[bucket],position)
    end
    return classes
end

count_topology_digest(program,supports,entries)=semantic_hash(Any["count-topology/v1",program,supports,entries])

function count_key_topology(ordered,contract,program)
    groups,distinct=contract.key[4:5]
    determinant=contract.method.encoding.determinant
    supports=count_position_classes(row->(count_projection(row,groups),count_projection(row,distinct)),ordered)
    entries=count_position_classes(row->count_projection(row,determinant),ordered)
    return CountKeyTopology(program,supports,entries,count_topology_digest(program,supports,entries))
end

function count_position_cover(classes,n)
    seen=falses(n)
    head=0
    for positions in classes
        (isempty(positions) || first(positions)<=head) && return false
        head=first(positions)
        previous=0
        for i in positions
            (previous<i<=n && !seen[i]) || return false
            seen[i]=true
            previous=i
        end
    end
    return all(seen)
end

# The typed initialization wire still runs. Its group and dictionary operators
# can now visit a previously checked partition instead of discovering it again.
# All values and proofs, including repeated proof IDs, come from this operand.
struct CountRebindInput
    rows::Dict{Tuple,String}
    ordered::Vector{Tuple}
    topology::CountKeyTopology
end

function complete_count_support(input::CountRebindInput,domain,groups,distinct)
    grouped=Dict{Tuple,Dict{Tuple,Vector{String}}}()
    for positions in input.topology.supports
        row=input.ordered[first(positions)]
        key,value=count_projection(row,groups),count_projection(row,distinct)
        haskey(domain.rows,key) || return nothing
        classes=get!(Dict{Tuple,Vector{String}},grouped,key)
        haskey(classes,value) && return nothing
        proofs=String[]
        for i in positions
            current=input.ordered[i]
            count_projection(current,groups)==key && count_projection(current,distinct)==value || return nothing
            push!(proofs,input.rows[current])
        end
        classes[value]=proofs
    end
    return grouped
end

function count_decoder(input::CountRebindInput,encoding)
    decoder=Dict{Tuple,Tuple{Tuple,Int}}()
    for positions in input.topology.entries
        row=input.ordered[first(positions)]
        key=count_projection(row,encoding.determinant)
        haskey(decoder,key) && return nothing
        residual=count_projection(row,encoding.residual)
        for i in positions
            current=input.ordered[i]
            count_projection(current,encoding.determinant)==key &&
                count_projection(current,encoding.residual)==residual || return nothing
        end
        decoder[key]=(residual,length(positions))
    end
    return decoder
end

function count_rebind_ready(evaluation,input,domain)
    isempty(evaluation.withdrawn) || return false
    frame=evaluation.scope.frame_ref
    memo=Dict{String,NamedTuple}()
    for table in (input,domain)
        whole_count_projection(table) && table.role==:observation &&
            scope_identity(table.scope)==scope_identity(evaluation.scope) || return false
        for ref in Iterators.flatten((values(table.rows),(table.completion_ref,)))
            haskey(evaluation.witnesses,ref) || return false
            support=relation_support(evaluation,ref;memo)
            support.valid && length(support.events)==1 && frame in support.events || return false
        end
    end
    return true
end

count_key_bounded(n,width)=2<=n<=4096 && width<=16 && n*width<=32768
count_rebind_bounded(input,domain)=length(input.rows)+length(domain.rows)<=4096

function frame_count_search(input,domain,layout,query,costs,evaluation)
    groups,distinct=layout["groups"],layout["distinct"]
    width,n=length(input.columns),length(input.rows)
    count_key_bounded(n,width) || return nothing
    omitted=Tuple(i for i in 0:width-1 if i ∉ groups && i ∉ distinct)
    isempty(omitted) && return nothing
    family=count_key_family(query,layout,input,domain)
    isnothing(family) && return nothing
    point=count_key_lookup(costs,family)
    old=point.previous
    frame=input.scope.frame_ref
    # Repeated reads on the same frame are handled by the exact instance.
    !isnothing(old) && old.frame==frame && return nothing
    rows=sort!(collect(keys(input.rows));by=canonical_bytes)
    result=count_key_search(rows,width,groups,distinct,omitted,old)
    if result.status==:reused && count_rebind_bounded(input,domain)
        count_rebind_ready(evaluation,input,domain) || return nothing
    end
    previous=isnothing(old) ? nothing : old.operation
    previous_ordinal=isnothing(old) ? nothing : old.ordinal
    metadata=(;version=3,family,result.pattern,previous,previous_ordinal,result.status,
        point.issued_after,point.lookup_ns)
    topology=result.status==:reused ? get(old,:topology,nothing) : nothing
    return (;metadata,frame,result.derivation,ordered=rows,topology)
end

function seal_count_search(search,contract,program,status)
    topology=rebind=nothing
    if search.derivation.status==:lossless
        topology=status==:rebound ? search.topology : count_key_topology(search.ordered,contract,program)
        rebind=(;version=1,status,topology=topology.digest,supports=length(topology.supports),
            entries=length(topology.entries),rows=length(search.ordered))
    end
    return (;metadata=merge(search.metadata,(;rebind)),search.frame,search.derivation,topology)
end

function remember_count_search!(costs,search,operation)
    search.derivation.status==:lossless || return
    (;family,pattern)=search.metadata
    lock(costs.lock) do
        if !haskey(costs.key_plans,family) && length(costs.key_plans)>=COUNT_SUPPORT_PLAN_LIMIT
            oldest=argmin(k->(costs.key_plans[k].ordinal,k),keys(costs.key_plans))
            delete!(costs.key_plans,oldest)
        end
        costs.key_plans[family]=(;search.frame,pattern,operation,ordinal=costs.calls,search.derivation,
            topology=get(search,:topology,nothing))
    end
end

function count_decoder_trial(rows,columns,residual)
    first=Dict{Tuple,Int}()
    for (i,row) in pairs(rows)
        j=get!(first,count_projection(row,columns),i)
        i==j && continue
        count_projection(rows[j],residual)==count_projection(row,residual) && continue
        return (;columns,collision=(j,i),entries=nothing)
    end
    return (;columns,collision=nothing,entries=length(first))
end

"""Search other inclusion-minimal decoders for this retained row identity.

Each failed candidate supplies one more required distinction. Rebuild the
frontier on a new clause: a set pruned as a superset of a former solution
may be necessary now. A candidate already validated on all rows stays valid.
"""
function count_decoder_family(rows,retained,residual,decoder)
    winner=decoder.selected
    cells(key,entries)=entries*(length(key)+length(residual)+1)
    entries=length(Set(count_projection(row,winner) for row in rows))
    seed=(;columns=winner,entries,cells=cells(winner,entries))
    best=seed.cells
    trials=NamedTuple[]
    limited=length(retained)>6 || length(rows)*(1<<length(retained))>32768
    if !limited
        clauses=BitSet[BitSet(r.columns) for r in decoder.proof.requirements]
        tested=Set{Tuple}([Tuple(decoder.proof.selected)])
        while true
            frontier=GuardFrontier("",1,[BitSet()],Set{Tuple}([()]),BitSet[],BitSet[])
            advance_guard_subsets!(frontier,minimal_guard_clauses(clauses),clauses,eachindex(clauses))
            refined=false
            for group in sort!(frontier.solutions;lt=guard_clause_less)
                Tuple(group) in tested && continue
                push!(tested,Tuple(group))
                columns=Tuple(retained[i] for i in group)
                trial=count_decoder_trial(rows,columns,residual)
                push!(trials,trial)
                if !isnothing(trial.collision)
                    a,b=trial.collision
                    clause=BitSet(i for (i,c) in pairs(retained) if rows[a][c+1]!=rows[b][c+1])
                    isempty(clause) && error("Retained row identity does not determine its residual")
                    push!(clauses,clause)
                    refined=true
                    break
                end
                cost=cells(columns,trial.entries)
                if cost<best
                    winner,best=columns,cost
                end
            end
            refined || break
        end
    end
    # Replay the same source-preserving cover with the winning columns first.
    # Its one-based deletion witnesses refer to this explicitly recorded order.
    order=winner==seed.columns ? retained : (winner...,(i for i in retained if i ∉ winner)...)
    chosen=order==retained ? decoder : count_key_cover(rows,(),order,residual)
    !isnothing(chosen) && chosen.selected==winner || error("Decoder lost a private collision")
    family=(;status=limited ? :work_limit : :complete,order,seed,trials)
    return (;chosen,family)
end

function derive_ordered_count_keys(rows,width,groups,distinct,omitted)
    n=length(rows)
    base=Tuple(unique((groups...,distinct...)))
    extra=count_key_cover(rows,base,omitted,omitted)
    isnothing(extra) && return (;status=:work_limit)
    retained=(base...,extra.selected...)
    residual=Tuple(i for i in omitted if i ∉ extra.selected)
    isempty(residual) && return (;status=:all_columns,identity=extra.proof)
    decoder=count_key_cover(rows,(),retained,residual)
    isnothing(decoder) && return (;status=:work_limit)
    search=count_decoder_family(rows,retained,residual,decoder)
    decoder=search.chosen
    entries=length(Set(count_projection(row,decoder.selected) for row in rows))
    # The grouped relation already contains all base keys and proofs when
    # there is exactly one source per value. Charge the extra integer count
    # in each dictionary entry and every separately retained row reference.
    original=n*(width+1)
    encoded=(isempty(extra.selected) ? 0 : n*(length(retained)+1))+
        entries*(length(decoder.selected)+length(residual)+1)
    layout=(;retained,residual,determinant=decoder.selected,indexed=!isempty(extra.selected))
    return (;status=encoded<original ? :lossless : :not_smaller,layout,identity=extra.proof,
        decoder=decoder.proof,decoder_family=search.family,entries,original,encoded)
end

function count_support_contract(input,domain,groups,distinct,purpose;search=nothing)
    isnothing(purpose) && return nothing
    omitted=Tuple(i for i in eachindex(input.columns) if (i-1) ∉ groups && (i-1) ∉ distinct)
    bound=isempty(omitted) ? 1 : length(omitted)==1 && input.columns[only(omitted)][1]=="Boolean" ? 2 : 3
    certificate=count_support_certificate(bound)
    selected=certificate.selected
    selected in (:projected_witnesses,:row_witnesses) || return nothing
    # The finite model supplies distinctions. The executable method also
    # needs exact row identity for every admissible input, either retained
    # directly or reconstructed through an inverse of the ordered projection.
    inverse=if selected==:projected_witnesses
        covered=(groups...,distinct...)
        Tuple(findfirst(==(i-1),covered) for i in eachindex(input.columns))
    else
        nothing
    end
    !isnothing(inverse) && any(isnothing,inverse) && return nothing
    omitted=Tuple(i-1 for i in omitted)
    derivation=isnothing(search) ? count_key_derivation(input,groups,distinct,omitted) : search.derivation
    key=(purpose,Tuple(input.columns),Tuple(domain.columns),Tuple(groups),Tuple(distinct),input.role,domain.role)
    method=(;state=selected,initialize=:group_live_rows,update=:change_effective_rows,
        changes=(:insert,:delete,:replace_proof),required=(:proofs,:input_completion,:domain_completion),
        side_inputs=(:current_operand_rows,:current_group_rows,:current_completion_proofs),inverse)
    if derivation.status==:lossless
        method=merge(method,(;state=:keyed_witnesses,encodes=selected,initialize=:encode_live_rows,
            update=:change_encoded_rows,encoding=derivation.layout))
    end
    return (;key,omitted,certificate,derivation,method)
end

function count_unproject(group,value,inverse)
    values=(group...,value...)
    return Tuple(values[i] for i in inverse)
end

function count_source_rows(prior)
    if prior.contract.method.state==:keyed_witnesses
        method=prior.contract.method
        return count_decoded_view(prior,method.encoding,prior.contract.key[4],prior.contract.key[5]).rows
    end
    isnothing(prior.rows) || return prior.rows
    return count_projected_rows(prior.grouped,prior.contract.method.inverse)
end

function count_decoder_edit!(decoder,row,encoding,delta)
    key=count_projection(row,encoding.determinant)
    value=count_projection(row,encoding.residual)
    previous,n=get(decoder,key,(value,0))
    previous==value && n+delta>=0 || return false
    if n+delta==0
        delete!(decoder,key)
    else
        decoder[key]=(value,n+delta)
    end
    return true
end

function count_decoder(input,encoding)
    decoder=Dict{Tuple,Tuple{Tuple,Int}}()
    for row in keys(input.rows)
        count_decoder_edit!(decoder,row,encoding,1) || error("Conflicting functional dependency in count operand")
    end
    return decoder
end

function count_decoded_view(prior,encoding,groups,distinct)
    (;retained,residual,determinant,indexed)=encoding
    inverse=Tuple(findfirst(==(i),(retained...,residual...)) for i in 0:length(retained)+length(residual)-1)
    positions=Tuple(findfirst(==(i),retained)-1 for i in determinant)
    function decoded(key)
        lost,_=prior.decoder[count_projection(key,positions)]
        return count_unproject(key,lost,inverse)
    end
    function contains(row)
        entry=get(prior.decoder,count_projection(row,determinant),nothing)
        (isnothing(entry) || first(entry)!=count_projection(row,residual)) && return false
        indexed && return haskey(prior.rows,count_projection(row,retained))
        bucket=get(prior.grouped,count_projection(row,groups),nothing)
        return !isnothing(bucket) && haskey(bucket,count_projection(row,distinct))
    end
    base=Tuple(findfirst(==(i),(groups...,distinct...)) for i in retained)
    keys=indexed ? prior.rows : count_projected_rows(prior.grouped,base)
    return (;rows=(decoded(key)=>ref for (key,ref) in keys),contains)
end

function update_count_decoder!(state,edits,encoding)
    # Retire old keys first. A replacement row can reuse the same key
    # with a different dependent value, even in a single atomic batch.
    for (row,old,current) in edits.changes
        if encoding.indexed
            key=count_projection(row,encoding.retained)
            get(state.rows,key,nothing)==old || return nothing
            isnothing(current) ? delete!(state.rows,key) : (state.rows[key]=current)
        end
        isnothing(current) && !count_decoder_edit!(state.decoder,row,encoding,-1) && return nothing
    end
    for (row,ref) in edits.inserted
        count_decoder_edit!(state.decoder,row,encoding,1) || return nothing
        if encoding.indexed
            key=count_projection(row,encoding.retained)
            haskey(state.rows,key) && return nothing
            state.rows[key]=ref
        end
    end
    return edits
end

function count_projected_rows(grouped,inverse)
    return (count_unproject(group,value,inverse)=>only(refs) for (group,classes) in grouped for (value,refs) in classes)
end

const COUNT_EDIT_METER=Base.ScopedValues.ScopedValue{Union{Nothing,QueryMeter}}(nothing)

function count_input_edits(previous,input)
    changes=Tuple{Tuple,String,Union{Nothing,String}}[]
    inserted=Pair{Tuple,String}[]
    inspected=length(input.rows)
    for (row,ref) in previous.rows
        inspected+=1
        current=get(input.rows,row,nothing)
        current==ref && continue
        push!(changes,(row,ref,current))
    end
    for (row,ref) in input.rows
        previous.contains(row) || push!(inserted,row=>ref)
    end
    query_mark!(COUNT_EDIT_METER[],:acquire_delta)
    return (;changes,inserted,inspected)
end

function apply_count_support_edits!(state,edits,domain,groups,distinct)
    rows,grouped=state.rows,state.grouped
    changes,inserted,inspected=edits.changes,edits.inserted,edits.inspected
    appeared=0
    disappeared=0
    removed=0
    replacements=0
    # Copy only affected buckets. Other proof vectors are immutable in this
    # batch and can stay shared with the last successfully published state.
    touched=Set{Tuple}()
    for edit in Iterators.flatten((inserted,changes))
        key=count_projection(first(edit),groups)
        key in touched && continue
        push!(touched,key)
        if haskey(grouped,key)
            grouped[key]=Dict(value=>copy(proofs) for (value,proofs) in grouped[key])
        end
    end
    # One batch exposes only its net change. Installing new rows first leaves
    # the same projected value present when its last source row is replaced.
    for (row,ref) in inserted
        appeared+=count_support_group!(grouped,count_projection(row,groups),count_projection(row,distinct),ref)
        isnothing(rows) || (rows[row]=ref)
    end
    for (row,ref,current) in changes
        key,value=count_projection(row,groups),count_projection(row,distinct)
        classes=grouped[key]
        proofs=classes[value]
        index=findfirst(==(ref),proofs)
        isnothing(index) && return nothing
        if isnothing(current)
            removed+=1
            deleteat!(proofs,index)
            if isempty(proofs)
                delete!(classes,value)
                disappeared+=1
            end
            isempty(classes) && delete!(grouped,key)
            isnothing(rows) || delete!(rows,row)
        else
            proofs[index]=current
            replacements+=1
            isnothing(rows) || (rows[row]=current)
        end
    end
    all(key->haskey(domain.rows,key),keys(grouped)) || error("Count input escaped its declared group domain")
    return (;inserted=length(inserted),removed,replacements,appeared,disappeared,inspected)
end

function compile_count_body(body,operators,registry,params,result)
    wire_sort(body,registry;params)==result || error("Count method result sort differs")
    function lower(term)
        if term["kind"]=="Param"
            index=term["index"]+1
            return args->args[index]
        end
        operator=operators[term["operator"]].execute
        arguments=Tuple(lower(arg) for arg in term["args"])
        return args->operator(map(argument->argument(args),arguments)...)
    end
    return lower(body)
end

function count_body_evidence(term)
    kind=term["kind"]
    kind=="Param" && return (;kind,index=term["index"])
    return (;kind,operator=term["operator"],args=Tuple(count_body_evidence(arg) for arg in term["args"]))
end

function compile_count_support(key)
    columns,domain,groups,distinct,selected,inverse,encoding=key
    layout=(;columns,domain,groups,distinct,state=string(selected),inverse)
    version=isnothing(encoding) ? "count-support-v1" : "count-support-v2"
    isnothing(encoding) || (layout=merge(layout,(;encoding)))
    relation_sort(cols)="rel_"*semantic_hash((;kind="relation",version="relation-columns-v1",columns=cols))
    nominal_sort(name)="prog_"*semantic_hash([version,name,layout])
    operand,group_domain=relation_sort(columns),relation_sort(domain)
    grouped,state,row_stream,edits,change=nominal_sort.(("groups","state","rows","edits","change"))
    port(inputs,output,execute)=(;inputs,output,execute)
    operators=Dict{String,NamedTuple}(
        "group_live_rows"=>port([operand,group_domain],grouped,
            (input,keys)->complete_count_support(input,keys,groups,distinct)),
        "compare_live_rows"=>port([row_stream,operand],edits,count_input_edits),
        "apply_live_row_edits"=>port([state,edits,group_domain],change,
            (prior,edits,keys)->apply_count_support_edits!(prior,edits,keys,groups,distinct)))
    param=wire_parameter
    call(name,args...)=wire_call(name,collect(args))
    groups_body=call("group_live_rows",param(0),param(1))
    if !isnothing(encoding)
        decoder=nominal_sort("decoder")
        validated=nominal_sort("decoded-edits")
        operators["build_decoder"]=port([operand],decoder,input->count_decoder(input,encoding))
        dictionary=call("build_decoder",param(0))
        if encoding.indexed
            index=nominal_sort("index")
            operators["index_keys"]=port([operand],index,
                input->Dict{Tuple,String}(count_projection(row,encoding.retained)=>ref for (row,ref) in input.rows))
            operators["bind_index"]=port([grouped,decoder,index],state,
                (grouped,decoder,rows)->(;rows,grouped,decoder))
            initialize=call("bind_index",groups_body,dictionary,call("index_keys",param(0)))
        else
            operators["bind_groups"]=port([grouped,decoder],state,
                (grouped,decoder)->(;rows=nothing,grouped,decoder))
            initialize=call("bind_groups",groups_body,dictionary)
        end
        operators["decode_keys"]=port([state],row_stream,prior->count_decoded_view(prior,encoding,groups,distinct))
        previous=call("decode_keys",param(0))
        edit=encoding.indexed ? "edit_index_and_decoder" : "edit_decoder"
        operators[edit]=port([state,edits],validated,(prior,changes)->update_count_decoder!(prior,changes,encoding))
        operators["apply_live_row_edits"]=port([state,validated,group_domain],change,
            (prior,changes,keys)->isnothing(changes) ? nothing :
                apply_count_support_edits!((;rows=nothing,prior.grouped),changes,keys,groups,distinct))
    elseif selected==:projected_witnesses
        operators["keep_projected_witnesses"]=port([grouped],state,groups->(;rows=nothing,grouped=groups))
        function projected(prior)
            function contains(row)
                classes=get(prior.grouped,count_projection(row,groups),nothing)
                return !isnothing(classes) && haskey(classes,count_projection(row,distinct))
            end
            return (;rows=count_projected_rows(prior.grouped,inverse),contains)
        end
        operators["read_projected_witnesses"]=port([state],row_stream,projected)
        initialize=call("keep_projected_witnesses",groups_body)
        previous=call("read_projected_witnesses",param(0))
    else
        operators["retain_row_witnesses"]=port([grouped,operand],state,
            (groups,input)->(;rows=copy(input.rows),grouped=groups))
        operators["read_row_witnesses"]=port([state],row_stream,
            prior->(;prior.rows,contains=row->haskey(prior.rows,row)))
        initialize=call("retain_row_witnesses",groups_body,param(0))
        previous=call("read_row_witnesses",param(0))
    end
    delta=call("compare_live_rows",previous,param(1))
    isnothing(encoding) || (delta=call(edit,param(0),delta))
    update=call("apply_live_row_edits",param(0),delta,param(2))
    ports=Dict(name=>Dict("inputs"=>port.inputs,"output"=>port.output) for (name,port) in operators)
    initial=(;parameters=(operand,group_domain),result=state,body=count_body_evidence(initialize))
    step=(;parameters=(state,operand,group_domain),result=change,body=count_body_evidence(update))
    sealed_ports=(; (Symbol(name)=>(;inputs=Tuple(port["inputs"]),output=port["output"])
        for (name,port) in sort!(collect(ports);by=first))...)
    material=(;version,initial,step,ports=sealed_ports)
    isnothing(encoding) || (material=merge(material,(;encoding)))
    program=merge(material,(;ref=semantic_hash(material)))
    init=compile_count_body(initialize,operators,ports,initial.parameters,initial.result)
    advance=compile_count_body(update,operators,ports,step.parameters,step.result)
    return (;program,init,advance)
end

function count_support_plan(contract;compiled=nothing)
    _,columns,domain,groups,distinct,_,_=contract.key
    key=(columns,domain,groups,distinct,contract.method.state,contract.method.inverse,get(contract.method,:encoding,nothing))
    # Only the checked wire and its code are shared here. Rows and witnesses
    # stay in the evaluation that owns their cutoff and scope.
    return lock(COUNT_SUPPORT_PLANS.lock) do
        plans=COUNT_SUPPORT_PLANS.plans
        previous=get(plans,key,nothing)
        isnothing(previous) || return previous
        plan=compile_count_support(key)
        isnothing(compiled) || (compiled[]=true)
        length(plans)>=COUNT_SUPPORT_PLAN_LIMIT && delete!(plans,first(keys(plans)))
        plans[key]=plan
        return plan
    end
end

function count_support_digest(state)
    classes=sort!([[group,sort!([[value,sort(proofs)] for (value,proofs) in values];by=canonical_bytes)]
        for (group,values) in state.grouped];by=canonical_bytes)
    rows=isnothing(state.rows) ? nothing : sort!([[row,ref] for (row,ref) in state.rows];by=canonical_bytes)
    if hasproperty(state,:decoder)
        entries=sort!([[key,value,n] for (key,(value,n)) in state.decoder];by=canonical_bytes)
        return semantic_hash(["count-support-state-v2",classes,rows,entries])
    end
    return semantic_hash(["count-support-state-v1",classes,rows])
end

function count_state_valid(state,input,contract)
    encoding=get(contract.method,:encoding,nothing)
    isnothing(encoding) && return true
    groups,distinct=contract.key[4:5]
    length(state.decoder)==contract.derivation.entries || return false
    state.decoder==count_decoder(input,encoding) || return false
    return count_support_rows_valid(state,input,encoding,groups,distinct)
end

function count_support_rows_valid(state,input,encoding,groups,distinct)
    if !encoding.indexed
        all(length(refs)==1 for bucket in values(state.grouped) for refs in values(bucket)) || return false
    end
    reconstructed=count_decoded_view(state,encoding,groups,distinct)
    covered=0
    for (row,ref) in reconstructed.rows
        get(input.rows,row,nothing)==ref || return false
        covered+=1
    end
    covered==length(input.rows) || return false
    # The separate index must agree with the effective multiset, including
    # multiple rows which carry an identical witness.
    encoding.indexed || return true
    supports=Dict{Tuple,Int}()
    for (row,ref) in input.rows
        key=(count_projection(row,groups),count_projection(row,distinct),ref)
        supports[key]=get(supports,key,0)+1
    end
    for (group,classes) in state.grouped, (value,proofs) in classes, ref in proofs
        key=(group,value,ref)
        n=get(supports,key,0)
        n>0 || return false
        n==1 ? delete!(supports,key) : (supports[key]=n-1)
    end
    return isempty(supports)
end

function rebind_count_support(search,plan,input,domain,contract)
    (;topology,ordered)=search
    search.metadata.status==:reused && contract.derivation.status==:lossless &&
        topology isa CountKeyTopology && topology.program==plan.program.ref || return nothing
    n,width=length(input.rows),length(input.columns)
    whole_count_projection(input) && whole_count_projection(domain) &&
        n==length(ordered) && count_key_bounded(n,width) && count_rebind_bounded(input,domain) ||
        return nothing
    length(topology.entries)==contract.derivation.entries &&
        count_position_cover(topology.supports,n) && count_position_cover(topology.entries,n) &&
        topology.digest==count_topology_digest(topology.program,topology.supports,topology.entries) &&
        all(row->haskey(input.rows,row),ordered) || return nothing
    current=CountRebindInput(input.rows,ordered,topology)
    state=plan.init((current,domain))
    # The two physical operators checked the full covers, including every
    # determinant and residual. Recheck the inverse against the current rows
    # without constructing a second decoder or retaining any old proof.
    (isnothing(state.grouped) || isnothing(state.decoder)) && return nothing
    groups,distinct=contract.key[4:5]
    count_support_rows_valid(state,input,contract.method.encoding,groups,distinct) || return nothing
    return state
end

function count_output_edits(before,after;ordered=true)
    removed=[(row,ref) for (row,ref) in before.rows if !haskey(after.rows,row)]
    inserted=[(row,ref) for (row,ref) in after.rows if !haskey(before.rows,row)]
    replaced=[(row,before.rows[row],ref) for (row,ref) in after.rows if
        haskey(before.rows,row) && before.rows[row]!=ref]
    if ordered
        sort!(removed;by=canonical_bytes)
        sort!(inserted;by=canonical_bytes)
        sort!(replaced;by=canonical_bytes)
    end
    return (;removed,inserted,replaced,completion=(;before=before.completion_ref,after=after.completion_ref))
end

function count_predecessor(last,instance)
    (isnothing(last) || isnothing(instance)) && return nothing
    last.instance==instance && return last
    for candidate in last.history
        candidate.instance==instance && return candidate
    end
    return nothing
end

# Retain a small set of interleaved consumers within this evaluation only.
# No nested history and no retention proportional to the number of queries.
function count_instance_history(last,instance,capture)
    history=NamedTuple[]
    (isnothing(last) || isnothing(instance) || isnothing(capture)) && return history
    budget=4096
    for candidate in Iterators.flatten(((last,),last.history))
        (candidate.instance==instance || candidate.capture!=capture || isnothing(candidate.operation)) && continue
        cost=candidate.row_count
        cost>budget && continue
        budget-=cost
        push!(history,merge(candidate,(history=(),)))
        length(history)==3 && break
    end
    return history
end

function surviving_count_instances(last,instance,capture)
    (isnothing(last) || isnothing(instance) || isnothing(capture)) && return nothing
    if last.instance!=instance && last.capture==capture && !isnothing(last.operation)
        # A missing operand is not a new publication. The current query is
        # outside the three-entry history budget and must not evict a sibling.
        keep=filter(r->r.instance!=instance && r.capture==capture,last.history)
        return merge(last,(history=keep,))
    end
    keep=count_instance_history(last,instance,capture)
    isempty(keep) && return nothing
    head=popfirst!(keep)
    return merge(head,(history=keep,))
end

function discard_count_instance!(workspace,instance)
    last=pop!(workspace,:count_distinct,nothing)
    surviving=surviving_count_instances(last,instance,count_capture_key())
    isnothing(surviving) || (workspace[:count_distinct]=surviving)
    return
end

function count_delivery_live(evaluation,previous)
    state=previous.delivery_state
    state.owner === evaluation.witnesses || return false
    refs=Iterators.flatten((values(state.rows),(state.completion_ref,)))
    all(ref->haskey(evaluation.witnesses,ref),refs) || return false
    isempty(evaluation.withdrawn) && return true
    # Direct revocation can target a result or a distinct_member, leaving
    # both operand tables unchanged. An alternative is still a live proof.
    memo=Dict{String,NamedTuple}()
    return all(ref->relation_support(evaluation,ref;memo).valid,refs)
end

function materialize_count(evaluation,input,domain,layout,header,grouped;previous=nothing,delivery=nothing)
    rows = Dict{Tuple,String}()
    inserted=replaced=carried=0
    input_changed=!isnothing(previous) && previous.completion.input!=input.completion_ref
    domain_changed=!isnothing(previous) && previous.completion.domain!=domain.completion_ref
    for (key,ref) in domain.rows
        classes = get(grouped,key,nothing)
        count = isnothing(classes) ? 0 : length(classes)
        row=(key...,count)
        # The generated updater copies every touched bucket. An untouched
        # bucket (including an empty one) and identical proof parents permit
        # carrying the previous row. Domain completion belongs to the outer
        # result only, whereas input completion is a parent of every count.
        old=isnothing(previous) ? nothing : get(previous.delivery_state.domain,key,nothing)
        if isnothing(old)
            inserted+=1
        elseif old!=ref
            replaced+=1
        elseif !input_changed && get(previous.grouped,key,nothing) === classes
            rows[row]=previous.delivery_state.rows[row]
            carried+=1
            continue
        end
        parents = String[ref,input.completion_ref]
        if !isnothing(classes)
            for (value,witnesses) in classes
                related = relation_witness!(evaluation,"distinct_member",witnesses;detail=[key,value])
                push!(parents,related)
            end
        end
        rows[row]=relation_witness!(evaluation,"distinct_count",parents;detail=[key,count])
    end
    if !isnothing(delivery)
        removed=isnothing(previous) ? 0 : length(previous.delivery_state.domain)+inserted-length(domain.rows)
        delivery[]=(;domain_inserted=inserted,domain_removed=removed,domain_replaced=replaced,
            input_completion_changed=input_changed,domain_completion_changed=domain_changed,
            rebuilt=length(rows)-carried,carried)
    end
    return finite_relation_result(evaluation,"count_distinct",header,rows,[input,domain];detail=layout,witnessed=true)
end

"""The full reference builds the same proof rows and completion from the
same operands. Isolate its proof writes from the selected evaluation."""
function count_reference(evaluation,input,domain,layout,header,meter)
    env=RelationEvaluation(evaluation.scope,evaluation.sequence_by_event,evaluation.cutoff;
        slot=evaluation.slot,role_slots=evaluation.role_slots)
    for t in (input,domain),ref in Iterators.flatten((values(t.rows),(t.completion_ref,)))
        env.witnesses[ref]=evaluation.witnesses[ref]
    end
    query_mark!(meter,:isolation)
    grouped=complete_count_support(input,domain,layout["groups"],layout["distinct"])
    result=materialize_count(env,input,domain,layout,header,grouped)
    query_mark!(meter,:reference)
    return result
end

function exact_count_distinct(evaluation,input,domain,layout;
                              purpose=nothing,count_query=nothing,count_reads=nothing,count_step=nothing)
    meter=isnothing(purpose) || isnothing(count_query) || isnothing(count_reads) ? nothing :
        ordinary_query_meter(evaluation.scope.frame_ref)
    groups, distinct = layout["groups"],layout["distinct"]
    header = distinct_count_columns(input.columns,domain.columns,groups,distinct)
    all(table->scope_identity(table.scope) == scope_identity(evaluation.scope),(input,domain)) ||
        error("Cannot count across different relation scopes")
    if !isempty(evaluation.withdrawn)
        input=live_relation_table(evaluation,input)
        domain=live_relation_table(evaluation,domain)
    end
    workspace=isnothing(COMPRESSION_TRIAL[]) ? evaluation.count_workspace : copy(evaluation.count_workspace)
    instance=isnothing(count_query) ? nothing : count_query.ref
    last_state=isnothing(purpose) ? nothing : get(workspace,:count_distinct,nothing)
    prior=isnothing(count_reads) ? last_state : count_predecessor(last_state,instance)
    if !whole_count_projection(input) || !whole_count_projection(domain)
        incomplete=RelationTable(header,evaluation.scope,Dict(),false,false,false,nothing,relation_result_role((input,domain)))
        isnothing(purpose) && return incomplete
        discard_count_instance!(workspace,instance)
        missing=Tuple(name for (name,t) in (("input",input),("domain",domain)) if !whole_count_projection(t))
        count_method=(;status=:unresolved,reason=:missing_completion,missing,cutoff=evaluation.cutoff,purpose=String(purpose),
            count_synthesis_version=1)
        count_output=isnothing(meter) ? nothing : (operation=Ref{Union{Nothing,String}}(nothing),)
        query_mark!(meter,:read)
        result=record_relation_operation!(evaluation,"CountDistinctUnresolved",[input,domain],layout,incomplete,"finite";
            count_method,count_query,count_reads,count_output)
        if !isnothing(meter)
            query_mark!(meter,:publication)
            publish_query_cost!(meter,"count_distinct",(;operation=count_output.operation[],compiled=false,
                reusable=false,trial=nothing,reference=nothing))
        end
        return result
    end
    query_mark!(meter,:read)
    search=isnothing(meter) || !isempty(evaluation.withdrawn) ? nothing :
        frame_count_search(input,domain,layout,count_query,COMPRESSION_RUN[].query_costs,evaluation)
    contract=count_support_contract(input,domain,groups,distinct,purpose;search)
    query_mark!(meter,:generate)
    # The last slot is a bounded accelerator, never the identity of a query.
    # Switching logical requests cold-starts facts, while code stays shared.
    reusable=!isnothing(prior) && !isnothing(contract) && !isnothing(instance) &&
        prior.instance==instance && prior.contract.key==contract.key && prior.contract.method==contract.method &&
        (isnothing(count_reads) || (prior.capture==count_capture_key() &&
            !isnothing(prior.operation) && !isnothing(prior.receipt) && !isnothing(prior.receipt[]))) &&
        count_delivery_live(evaluation,prior)
    compiled=isnothing(meter) ? nothing : Ref(false)
    plan=reusable ? prior.plan : isnothing(contract) ? nothing : count_support_plan(contract;compiled)
    query_mark!(meter,:plan)
    # A failed update must leave the old, sealed state intact.
    staged=reusable ? (;rows=isnothing(prior.rows) ? nothing : copy(prior.rows),grouped=copy(prior.grouped)) : nothing
    reusable && hasproperty(prior,:decoder) && (staged=merge(staged,(;decoder=copy(prior.decoder))))
    query_mark!(meter,:stage)
    change=if !reusable
        nothing
    elseif isnothing(meter)
        plan.advance((staged,input,domain))
    else
        Base.ScopedValues.with(()->plan.advance((staged,input,domain)),COUNT_EDIT_METER=>meter)
    end
    query_mark!(meter,:update)
    if !isnothing(change) && !count_state_valid(staged,input,contract)
        change=nothing
    end
    query_mark!(meter,:verify_update)
    # This is a physical implementation of initial, never an update to a
    # prior frame's facts. Preserve the ordinary current-frame delta path.
    binding=:built
    count_state=isnothing(change) ? nothing : staged
    if !reusable && !isnothing(plan) && !isnothing(search) && search.metadata.status==:reused &&
            count_rebind_bounded(input,domain)
        count_state=rebind_count_support(search,plan,input,domain,contract)
        binding=isnothing(count_state) ? :fallback : :rebound
        query_mark!(meter,:rebind)
    end
    if !isnothing(plan) && isnothing(count_state)
        count_state=plan.init((input,domain))
    end
    if !isnothing(plan) && isnothing(change) && binding!=:rebound && !count_state_valid(count_state,input,contract)
        # The complete relation is still authoritative. Never issue a
        # generated-state certificate for a failed reconstruction.
        contract=count_state=nothing
    end
    grouped=isnothing(count_state) ? complete_count_support(input,domain,groups,distinct) : count_state.grouped
    query_mark!(meter,:initialize)
    delivery=isnothing(contract) ? nothing : Ref{Any}()
    table=materialize_count(evaluation,input,domain,layout,header,grouped;
        previous=isnothing(change) ? nothing : prior,delivery)
    delivered=isnothing(contract) ? table : live_relation_table(evaluation,table)
    available=delivered===table || same_relation(delivered,table)
    isnothing(contract) || (delivery[]=merge(delivery[],(;available)))
    query_mark!(meter,:materialize)
    reference=nothing
    trial=if !isnothing(meter) && !isnothing(contract) && length(input.rows)+length(domain.rows)<=4096
        lane=binding==:rebound ? :count_rebind : isnothing(change) ? :count_initial : :count_update
        next_query_trial!(COMPRESSION_RUN[].query_costs,lane)
    end
    if !isnothing(trial) && ispow2(trial)
        full=count_reference(evaluation,input,domain,layout,header,meter)
        same_relation(full,table) && scope_identity(full.scope)==scope_identity(table.scope) ||
            error("Count support changed the original result or a required proof")
        reference=three_join_output_digest(full)
        query_mark!(meter,:compare)
    end
    count_update=nothing
    count_receipt=nothing
    count_method=nothing
    count_output=nothing
    if !isnothing(contract)
        before_completion=isnothing(change) ? nothing : prior.completion
        before_snapshot=isnothing(change) || isnothing(prior.receipt) ? nothing : prior.receipt[]
        before_operation=isnothing(change) || prior.capture!=count_capture_key() ? nothing : prior.operation
        completion=(;input=input.completion_ref,domain=domain.completion_ref)
        count_receipt=isnothing(OPERATION_RECEIPTS[]) ? nothing : Ref{Union{Nothing,String}}(nothing)
        count_update=(;contract.omitted,contract.certificate,change,before_completion,before_snapshot,before_operation,completion,
            count_synthesis_version=2,delivery=delivery[],contract.derivation,
            predecessor_program=isnothing(change) ? nothing : prior.plan.program.ref,
            cutoff=evaluation.cutoff,purpose=String(purpose))
        count_method=(;status=:selected,contract.method...,plan.program,executed=isnothing(change) ? "initial" : "step")
        if !isnothing(count_receipt) && !isnothing(count_query)
            previous=isnothing(change) ? nothing : prior.origin
            if !isnothing(previous) && previous.node!=count_query.ref
                previous=nothing
            end
            count_output=(;previous,operation=Ref{Union{Nothing,String}}(nothing),
                snapshot=Ref{Union{Nothing,String}}(nothing),public_input=Ref(false))
        end
    elseif !isnothing(purpose)
        discard_count_instance!(workspace,instance)
        count_method=(;status=:unresolved,reason=:state_certificate,cutoff=evaluation.cutoff,purpose=String(purpose))
        isnothing(meter) || (count_output=(operation=Ref{Union{Nothing,String}}(nothing),))
    end
    backend=isnothing(change) ? "finite" : "grouped_row_support"
    result=record_relation_operation!(evaluation,"CountDistinct",[input,domain],layout,table,backend;
        count_update,count_receipt,count_method,count_state,count_query,count_reads,count_output)
    query_mark!(meter,:publication)
    if !available
        discard_count_instance!(workspace,instance)
        result=delivered
    elseif !isnothing(contract)
        # Returned tables are mutable and may also be consumed by a projection.
        # Keep sealed proof maps, shared with the predecessor record only.
        delivery_state=(;domain=copy(domain.rows),rows=copy(table.rows),owner=evaluation.witnesses,table.completion_ref)
        origin=if !isnothing(count_output) && !isnothing(count_output.operation[]) && !isnothing(count_output.snapshot[])
            (;node=count_query.ref,operation=count_output.operation[],snapshot=count_output.snapshot[],
                capture_cutoff=OPERATION_RECEIPTS[].recorder.before_ref,delivery_state.rows,table.completion_ref)
        else
            nothing
        end
        token=isnothing(count_step) ? nothing : Ref(nothing)
        if !isnothing(count_step)
            before=isnothing(change) ? nothing : prior.token
            parent=isnothing(origin) || isnothing(before_operation) || isnothing(count_output.previous) ||
                count_output.previous.operation!=before_operation ? nothing :
                (;before=before_operation,current=origin.operation,origin.node)
            count_step[]=(;before,token,table=result,method=plan.program.ref,parent)
        end
        capture=count_capture_key()
        operation=isnothing(count_output) ? nothing : count_output.operation[]
        # A repeated scan of the identical state must not build a chain of
        # ever-larger verification dependencies.
        if !isnothing(operation) && !isnothing(before_operation) && before_snapshot==count_receipt[]
            operation=before_operation
            !isnothing(origin) && !isnothing(prior.origin) && origin.snapshot==prior.origin.snapshot &&
                (origin=prior.origin)
        end
        history=count_instance_history(last_state,instance,capture)
        workspace[:count_distinct]=(;instance,capture,contract,plan,count_state...,history,operation,
            delivery_state,delivery=delivery[],
            row_count=length(input.rows)+length(domain.rows),completion,receipt=count_receipt,origin,token)
    end
    if !isnothing(meter)
        detail=(;operation=count_output.operation[],compiled=compiled[],reusable,trial,reference)
        tracked=!isnothing(search) && !isnothing(contract) && count_output.public_input[]
        if tracked
            search=seal_count_search(search,contract,plan.program.ref,binding)
            detail=merge(detail,(;key_search=search.metadata))
        end
        query_mark!(meter,:maintenance)
        publish_query_cost!(meter,"count_distinct",detail;count_search=tracked ? search : nothing)
    end
    return result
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
    version=get(layout,"version",nothing)
    Set(keys(layout)) == Set(("version","result_role","parameter_sorts","head","constraint","scalar_dependencies")) &&
        strict_integer(version) && version in (1,2,3) && layout["result_role"]=="prediction" ||
        error("Invalid ExpectedRows descriptor")
    length(op["inputs"])>=(version==1 ? 1 : 2) || error("ExpectedRows is missing required input bindings")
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

function expected_rows_operator!(signature,operands,columns,head,constraint;library=[],joint=false,unique_before=false)
    inputs = [operand.sort for operand in operands]
    params = [c[1] for sort in inputs for c in query_columns(signature,sort)]
    registry,definitions = registry_from(signature,library)
    dependencies = expected_scalar_dependencies([head;[constraint]],params,registry,definitions)
    joint && unique_before && error("ExpectedRows can use only one binding contract")
    version=joint ? 2 : unique_before ? 3 : 1
    layout = Dict("version"=>version,"result_role"=>"prediction","parameter_sorts"=>params,"head"=>head,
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
    return evaluate_pure_scalar_operation(operation,args)
end

function evaluate_pure_scalar_operation(operation,args)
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

function joint_prediction_unresolved(evaluation,tables,header,layout)
    version=layout["version"]
    version in (2,3) || return nothing
    scope=scope_identity(evaluation.scope)
    all(t->scope_identity(t.scope)==scope,tables) || error("Cannot mix joint prediction bindings")
    row_count=version==2 ? <=(1) : ==(1)
    all(t->t.enumerated && t.domain_complete && t.witnesses_complete &&
        !isnothing(t.completion_ref) && row_count(length(t.rows)),tables) && return nothing
    return RelationTable(header,evaluation.scope,Dict(),false,false,false,nothing,:prediction)
end

function exact_expected_rows(evaluation,tables,op,header,registry,definitions)
    layout = op["descriptor"]["layout"]
    unresolved=joint_prediction_unresolved(evaluation,tables,header,layout)
    isnothing(unresolved) || return unresolved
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

function apply_relation_operator(evaluation, operation, args, layout;
                                 purpose=nothing,count_query=nothing,count_reads=nothing,count_step=nothing)
    operation == "Join" && return exact_relation_join(evaluation,args...,layout)
    operation == "CountDistinct" && return exact_count_distinct(evaluation,args...,layout;
        purpose,count_query,count_reads,count_step)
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

# The comparison key for a full row (including its proof) is exactly its
# contribution to the canonical range. Form that byte string once, then move
# either the keys alone or a permutation of the public rows. No continuation
# or cache receives the transient encoded strings. The independent reference
# above still serializes the structured range from scratch.
function encode_relation_range(table::RelationTable,matches,materialize::Bool)
    keys=String[]
    rows=materialize ? Tuple{Tuple,String}[] : nothing
    size=0
    for (row,ref) in matches
        item=(row,ref)
        key=canonical_bytes(item)
        size+=ncodeunits(key)
        push!(keys,key)
        isnothing(rows) || push!(rows,item)
    end
    order=if isnothing(rows)
        sort!(keys)
        eachindex(keys)
    else
        sortperm(keys)
    end
    io=IOBuffer(sizehint=size+length(keys)+96)
    write(io,'[')
    for field in (table.columns,table.enumerated,table.domain_complete,table.witnesses_complete)
        canonical_write(io,field)
        write(io,',')
    end
    write(io,'[')
    for (i,k) in enumerate(order)
        i==1 || write(io,',')
        write(io,keys[k])
    end
    write(io,"]]")
    bytes=take!(io)
    result=(;digest=content_hash(bytes),rows=isnothing(rows) ? nothing : rows[order])
    return (;result,encodings=length(keys),bytes=length(bytes))
end

# Count physical materializations separately from logical read occurrences.
# A nested query owns its own sample. No per-row diagnostic log is allocated.
mutable struct RelationRangeCost
    owner::Task
    first::Union{Nothing,NamedTuple}
    probes::Int
    hits::Int
    sorted::Int
    columns::Int
    encoded_bytes::Int
    materialized::Int
end
const RELATION_RANGE_COST=Base.ScopedValues.ScopedValue{Union{Nothing,RelationRangeCost}}(nothing)

function count_range_work!(source,pattern,role,encoding;columns=0)
    t=RELATION_RANGE_COST[]
    (isnothing(t) || t.owner!==current_task()) && return
    isnothing(t.first) && (t.first=(;source,pattern,role))
    t.probes+=1
    t.columns+=columns
    if isnothing(encoding)
        t.hits+=1
    else
        t.sorted+=encoding.encodings
        t.encoded_bytes+=encoding.bytes
        isnothing(encoding.result.rows) || (t.materialized+=length(encoding.result.rows))
    end
    return nothing
end

function indexed_relation_range(evaluation,table,pattern;materialize=false,source=nothing,role=:consume)
    # A witness view produced after withdrawal is transient.
    index = isempty(evaluation.withdrawn) ? table_postings(evaluation,table) : nothing
    previous=isnothing(index) ? nothing : get(index.ranges,pattern,nothing)
    if !isnothing(previous) && (!materialize || !isnothing(previous.rows))
        count_range_work!(source,pattern,role,nothing)
        return previous
    end
    columns=isnothing(index) || isnothing(RELATION_RANGE_COST[]) ? 0 :
        count(i->!isnothing(pattern[i]) && !haskey(index.columns,i),eachindex(pattern))*length(table.rows)
    matches=relation_matching_rows(evaluation,table,pattern;indexed=!isnothing(index))
    encoding=encode_relation_range(table,matches,materialize)
    count_range_work!(source,pattern,role,encoding;columns)
    result=encoding.result
    isnothing(index) || (index.ranges[pattern]=result)
    return result
end

function read_relation_range!(evaluation::RelationEvaluation,name,pattern::Tuple)
    table = live_relation_table(evaluation,evaluation.atoms[name])
    range=indexed_relation_range(evaluation,table,pattern;source=name)
    read = RelationRead(name,table.scope,pattern,range.digest,table.completion_ref)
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
        read.digest == indexed_relation_range(evaluation,live,read.pattern;source=read.name,role=:validate).digest
end

function relation_page!(evaluation,name,pattern::Tuple,limit;cursor=nothing)
    positive_integer(limit) || throw(ArgumentError("Invalid relation page size"))
    table = live_relation_table(evaluation,evaluation.atoms[name])
    range=indexed_relation_range(evaluation,table,pattern;materialize=true,source=name,role=:page)
    rows,digest = range.rows,range.digest
    binding=semantic_hash([name,scope_identity(table.scope),pattern,digest])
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

function prepare_relation_query(term,signature;slots,library=[])
    registry, definitions = registry_from(signature,library)
    wire = decode_program(term isa AbstractString ? term : render_term(term),registry)
    sort=wire_sort(wire,registry;slots)
    return (;signature,slots,registry,definitions,wire,sort)
end

function prepared_count_projection(compiled)
    (;wire,registry,definitions,signature)=compiled
    function operation(node,kind,arity)
        node["kind"]=="Call" && length(node["args"])==arity || return nothing
        name=node["operator"]
        haskey(definitions,name) && return nothing
        op=registry[name]
        descriptor=get(op,"descriptor",nothing)
        descriptor isa AbstractDict && get(descriptor,"kind",nothing)==kind || return nothing
        return op
    end
    project=operation(wire,"Project",1)
    isnothing(project) && return nothing
    select_node=only(wire["args"])
    select=operation(select_node,"SelectEqual",1)
    isnothing(select) && return nothing
    count_node=only(select_node["args"])
    count=operation(count_node,"CountDistinct",2)
    isnothing(count) && return nothing
    columns=query_columns(signature,count["output"])
    select_layout,project_layout=select["descriptor"]["layout"],project["descriptor"]["layout"]
    count_column=length(columns)-1
    !isempty(columns) && last(columns)==("Integer","timeless") &&
        select_layout["left"]==count_column && isnothing(get(select_layout,"right",nothing)) &&
        strict_integer(select_layout["value"]) && allunique(project_layout["columns"]) &&
        all(i->0<=i<count_column,project_layout["columns"]) || return nothing
    return (;select_node,count_node,count_sort=count["output"],select_sort=select["output"],project_sort=project["output"],
        select_layout,project_layout,lossy=length(project_layout["columns"])<count_column)
end

whole_count_projection(table)=table.enumerated && table.domain_complete && table.witnesses_complete &&
    !isnothing(table.completion_ref)

function transform_count_edits(edits,keep,project)
    removed=[(project(row),ref) for (row,ref) in edits.removed if keep(row)]
    inserted=[(project(row),ref) for (row,ref) in edits.inserted if keep(row)]
    replaced=[(project(row),old,ref) for (row,old,ref) in edits.replaced if keep(row)]
    return (;removed,inserted,replaced,edits.completion)
end

function count_projection_support(source,order)
    width=length(source.columns)
    width<=16 && length(source.rows)<=4096 && length(source.rows)*width<=32768 || return nothing
    lost=Tuple(i for i in 0:width-2 if i ∉ order)
    key=count_key_cover(sort!(collect(keys(source.rows));by=canonical_bytes),Tuple(order),lost,lost)
    isnothing(key) && return nothing
    buckets=Dict{Tuple,Dict{Tuple,String}}()
    for (row,ref) in source.rows
        bucket=get!(Dict{Tuple,String},buckets,count_projection(row,order))
        id=count_projection(row,key.selected)
        haskey(bucket,id) && return nothing
        bucket[id]=ref
    end
    return (;key,buckets)
end

"""Resolve all contributors to each edited projected row before applying
the batch. A new collision invalidates this key and requires fresh grouping."""
function count_projection_batch(evaluation,support,order,edits)
    changes=Dict{Tuple,Dict{Tuple,String}}()
    function bucket(row)
        visible=count_projection(row,order)
        rows=get!(changes,visible) do
            copy(get(Dict{Tuple,String},support.buckets,visible))
        end
        return rows,count_projection(row,support.key.selected)
    end
    for (row,ref) in edits.removed
        rows,id=bucket(row)
        pop!(rows,id,nothing)==ref || return nothing
    end
    for (row,old,ref) in edits.replaced
        rows,id=bucket(row)
        get(rows,id,nothing)==old || return nothing
        rows[id]=ref
    end
    for (row,ref) in edits.inserted
        rows,id=bucket(row)
        haskey(rows,id) && return nothing
        rows[id]=ref
    end
    aggregate(buckets)=emit_relation_rows(evaluation,Dict(row=>collect(values(proofs)) for (row,proofs) in buckets
        if !isempty(proofs)))
    before=aggregate((row=>support.buckets[row] for row in keys(changes) if haskey(support.buckets,row)))
    return count_output_edits((;rows=before,completion_ref=edits.completion.before),
        (;rows=aggregate(changes),completion_ref=edits.completion.after))
end

function apply_count_projection_edits(evaluation,kind,layout,header,old,source,edits)
    isnothing(edits) && return nothing
    whole_count_projection(old) && whole_count_projection(source) && old.columns==header &&
        scope_identity(old.scope)==scope_identity(source.scope)==scope_identity(evaluation.scope) &&
        source.completion_ref==edits.completion.after || return nothing
    before=relation_witness!(evaluation,kind * "_complete",[edits.completion.before];detail=layout)
    old.completion_ref==before || return nothing
    rows=copy(old.rows)
    for (row,ref) in edits.removed
        get(rows,row,nothing)==ref || return nothing
        delete!(rows,row)
    end
    for (row,ref) in edits.inserted
        haskey(rows,row) && return nothing
        rows[row]=ref
    end
    for (row,previous,ref) in edits.replaced
        get(rows,row,nothing)==previous || return nothing
        rows[row]=ref
    end
    table=finite_relation_result(evaluation,kind,header,rows,[source];detail=layout,witnessed=true)
    table.completion_ref in evaluation.withdrawn && return nothing
    !isempty(evaluation.withdrawn) && !same_relation(live_relation_table(evaluation,table),table) && return nothing
    completion=(;before,after=table.completion_ref)
    return (;table,edits=merge(edits,(;completion)))
end

function compile_count_projection(shape,parent_method;support_keys=nothing)
    (;count_sort,select_sort,project_sort,select_layout,project_layout)=shape
    constant=select_layout["value"]
    order=Tuple(project_layout["columns"])
    nominal(name)="prog_"*semantic_hash(["count-projection-v1",name,count_sort,select_sort,project_sort,constant,order])
    source_edits,selected_edits,projected_edits,selection,projection,context=
        nominal.(("count-edits","selected-edits","projected-edits","selection","projection","evaluation"))
    port(inputs,output,execute)=(;inputs,output,execute)
    operators=Dict{String,NamedTuple}(
        "filter_count_edits"=>port([source_edits],selected_edits,
            edits->transform_count_edits(edits,row->last(row)==constant,identity)),
        "project_selected_edits"=>port([selected_edits],projected_edits,
            edits->transform_count_edits(edits,_->true,row->count_projection(row,order))),
        "apply_select_edits"=>port([select_sort,count_sort,selected_edits,context],selection,
            (old,source,edits,evaluation)->apply_count_projection_edits(evaluation,"SelectEqual",select_layout,
                source.columns,old,source,edits)),
        "apply_project_edits"=>port([project_sort,select_sort,projected_edits,context],projection,
            (old,source,edits,evaluation)->apply_count_projection_edits(evaluation,"Project",project_layout,
                source.columns[collect(order).+1],old,source,edits)))
    ports=Dict(name=>Dict("inputs"=>port.inputs,"output"=>port.output) for (name,port) in operators)
    function stage(apply,transform,old_sort,source_sort,edit_sort,result)
        params=[old_sort,source_sort,edit_sort,context]
        edits=wire_call(transform,[wire_parameter(2)])
        body=wire_call(apply,[wire_parameter(0),wire_parameter(1),edits,wire_parameter(3)])
        return (;execute=compile_count_body(body,operators,ports,params,result),
            wire=(;parameters=Tuple(params),result,body=count_body_evidence(body)))
    end
    select=stage("apply_select_edits","filter_count_edits",select_sort,count_sort,source_edits,selection)
    project=if isnothing(support_keys)
        stage("apply_project_edits","project_selected_edits",project_sort,select_sort,selected_edits,projection)
    else
        support=nominal(("projection-support",support_keys))
        params=[project_sort,select_sort,selected_edits,context,support]
        operators["aggregate_project_edits"]=port([context,support,selected_edits],projected_edits,
            (evaluation,buckets,edits)->count_projection_batch(evaluation,buckets,order,edits))
        ports["aggregate_project_edits"]=Dict("inputs"=>[context,support,selected_edits],"output"=>projected_edits)
        delta=wire_call("aggregate_project_edits",wire_parameter.([3,4,2]))
        body=wire_call("apply_project_edits",[wire_parameter(0),wire_parameter(1),delta,wire_parameter(3)])
        (;execute=compile_count_body(body,operators,ports,params,projection),
            wire=(;parameters=Tuple(params),result=projection,body=count_body_evidence(body)))
    end
    material=(;version="count-projection-v1",parent_method,select=select.wire,project=project.wire)
    isnothing(support_keys) || (material=merge(material,(;version="count-projection-v2",support_keys)))
    return (;select=select.execute,project=project.execute,ref=semantic_hash(material),material)
end

function evaluate_relation(term, evaluation, signature; slots, library=[],read_set=nothing,purpose=:observation,
                           consumer=nothing,count_reads=nothing)
    purpose in (:observation,:prediction) || error("Invalid relation evaluation purpose")
    purpose == :prediction && evaluation.scope.phase != "before" && error("Prediction requires a before scene")
    compiled=prepare_relation_query(term,signature;slots,library)
    return evaluate_prepared_relation(compiled,evaluation,purpose;read_set,consumer,count_reads)
end

relation_expression_id(e,slots,purpose)=semantic_hash([relation_slot_identity(e),slots,String(purpose),e.cutoff])
relation_expression_owner(scope,key)=semantic_hash(["relation-expression",scope,key])

function stage_relation_expression!(evaluation,key,table,reads,inputs)
    scope=scope_identity(evaluation.scope)
    owner=relation_expression_owner(scope,key)
    staged = @timed (;table=copy_relation_table(table),reads,receipt=relation_cache_receipt(evaluation,reads,owner))
    register_relation_consumer!(evaluation,owner,(;kind=:relation_expression,key,scope),table,reads;inputs)
    return merge(staged.value,(;setup_ns=compression_ns(staged),setup_allocated=staged.bytes))
end

function evaluate_prepared_relation(compiled,evaluation,purpose;read_set=nothing,consumer=nothing,count_reads=nothing)
    (;signature,slots,registry,definitions,wire,sort)=compiled
    request=Ref{Union{Nothing,NamedTuple}}(nothing)
    projection=Ref{Union{Nothing,NamedTuple}}(nothing)
    function current_request()
        if isnothing(request[])
            range=ntuple(_->nothing,length(query_columns(signature,sort)))
            request[]=relation_request(evaluation,slots,purpose,wire_text(wire),range)
        end
        return request[]
    end
    memo = evaluation.expressions
    # Type checking verifies each operator and library ID against its meaning.
    # The term already supplies the identities of every definition it can call.
    identity = relation_expression_id(evaluation,slots,purpose)
    function record!(reads,parent)
        merge!(evaluation.reads,reads)
        isnothing(parent) || merge!(parent,reads)
    end
    function is_atom(node)
        get(node,"kind",nothing)=="Call" || return false
        head=node["operator"]
        return !haskey(definitions,head) && registry[head]["descriptor"]["kind"]=="Atom"
    end
    function evaluate(node,parent=nothing;read_counts=true,receipts=count_reads,parents=nothing)
        get(node,"kind",nothing) == "Call" || error("Expected relation operator")
        if is_atom(node)
            return apply(node,parent)
        end
        key = (identity,wire_text(node))
        screen=GUARD_OPERAND_SCREEN[]
        isnothing(screen) || requested_guard_intermediate!(screen,evaluation,key)
        previous = get(memo,key,nothing)
        # A materialized value with no matching proof of the requested
        # count inputs must be evaluated again before it can be frozen.
        if !isnothing(previous) && !isnothing(receipts) &&
                get(previous,:count_request,nothing)!=(current_request().ref,count_capture_key())
            previous=nothing
        end
        check = isnothing(previous) ? nothing : @timed begin
            relation_cache_current(evaluation,previous) &&
                all(read->relation_read_current(read,evaluation;preserve_proof=true),values(previous.reads)) &&
                (isempty(evaluation.withdrawn) || same_relation(live_relation_table(evaluation,previous.table),previous.table))
        end
        if !isnothing(check) && check.value
            deps = String[identity,semantic_hash(scope_identity(evaluation.scope))]
            append!(deps,[semantic_hash([read.name,read.pattern,read.digest,read.completion_ref]) for read in values(previous.reads)])
            # The materialized table points into this very evaluation's proof
            # DAG. Reads include witnessed absences and incomplete domains.
            equivalent(a,b)=scope_identity(a.scope)==scope_identity(b.scope) && same_relation(a,b)
            direct_receipts=isnothing(receipts) ? nothing : NamedTuple[]
            direct()=apply(node,parent;read_counts=false,receipts=direct_receipts,
                count_purpose=isnothing(receipts) ? nothing : purpose)
            chosen = compression_choice(:relation,content_hash(last(key)),deps,direct,
                ()->copy_relation_table(previous.table),equivalent;consumer="finite-relation-query",
                setup_ns=previous.setup_ns,setup_allocated=previous.setup_allocated,setup_token=string(objectid(previous.table.rows)),
                lookup_ns=compression_ns(check),lookup_allocated=check.bytes)
            isnothing(parents) || push!(parents,previous.receipt.owner)
            record!(previous.reads,parent)
            if !isnothing(receipts)
                append!(receipts,chosen.alternate ? previous.count_reads : direct_receipts)
            end
            return chosen.value
        end
        reads = empty(evaluation.reads)
        if node === wire && read_counts && purpose==:observation && evaluation.scope.phase=="before" &&
                isnothing(COMPRESSION_TRIAL[])
            shape=prepared_count_projection(compiled)
            if !isnothing(shape)
                previous=pop!(evaluation.count_workspace,:count_projection,nothing)
                if !isnothing(previous) && previous.key!=key
                    previous=nothing
                end
                projection[]=(;shape,previous,count=Ref{Union{Nothing,NamedTuple}}(nothing),
                    selection=Ref{Union{Nothing,NamedTuple}}(nothing),
                    plan=Ref{Union{Nothing,NamedTuple}}(nothing),count_read=Ref(false),applied=Ref(false))
            end
        end
        start=isnothing(receipts) ? 0 : length(receipts)
        inputs=String[]
        table = apply(node,reads;count_purpose=purpose,read_counts,receipts,inputs)
        if !isnothing(receipts) && (!read_counts || !isnothing(COMPRESSION_TRIAL[]))
            # Neither a rejected recomputation nor a speculative child may
            # replace the accepted expression and its dependency buffer.
            isnothing(parent) || merge!(parent,reads)
            return table
        end
        cached=stage_relation_expression!(evaluation,key,table,reads,inputs)
        isnothing(parents) || push!(parents,cached.receipt.owner)
        if !isnothing(receipts)
            cached=merge(cached,(count_request=(current_request().ref,count_capture_key()),
                count_reads=Tuple(unique(receipts[start+1:end]))))
        end
        memo[key]=cached
        pending=projection[]
        if node === wire && !isnothing(pending) && pending.count_read[] && whole_count_projection(table)
            tracked=pending.count[]
            count=get(memo,(identity,wire_text(pending.shape.count_node)),nothing)
            selected=get(memo,(identity,wire_text(pending.shape.select_node)),nothing)
            if !isnothing(count) && !isnothing(selected) && whole_count_projection(selected.table)
                support=pending.shape.lossy ?
                    count_projection_support(selected.table,pending.shape.project_layout["columns"]) : nothing
                evaluation.count_workspace[:count_projection]=(;key,tracked.token,parent_method=tracked.method,
                    count=count.table,selected=selected.table,projected=cached.table,
                    plan=pending.plan[],applied=pending.applied[],support)
            end
        end
        isnothing(parent) || merge!(parent,reads)
        return table
    end
    function advance_count_selection(pending,source,layout)
        tracked=pending.count[]
        !isnothing(tracked) && tracked.table === source && whole_count_projection(source) || return nothing
        pending.count_read[]=true
        previous=pending.previous
        # Another count with the same mathematical layout may have updated
        # the G1 workspace. Only this root's physical predecessor qualifies.
        !isnothing(previous) && tracked.before === previous.token &&
            tracked.method==previous.parent_method || return nothing
        edits=count_output_edits(previous.count,source;ordered=false)
        isempty(edits.removed) && isempty(edits.inserted) && isempty(edits.replaced) &&
            edits.completion.before==edits.completion.after && return nothing
        pending.shape.lossy && isnothing(previous.support) && return nothing
        support_keys=pending.shape.lossy ? previous.support.key.selected : nothing
        plan=isnothing(previous.plan) || get(previous.plan.material,:support_keys,nothing)!=support_keys ?
            compile_count_projection(pending.shape,tracked.method;support_keys) : previous.plan
        step=plan.select((previous.selected,source,edits,evaluation))
        isnothing(step) && return nothing
        pending.selection[]=step
        pending.plan[]=plan
        return record_relation_operation!(evaluation,"SelectEqual",[source],layout,step.table,"count_projection_delta")
    end
    function advance_count_projection(pending,source,layout)
        selection=pending.selection[]
        !isnothing(selection) && selection.table === source || return nothing
        plan=pending.plan[]
        step=plan.project((pending.previous.projected,source,selection.edits,evaluation,pending.previous.support))
        isnothing(step) && return nothing
        pending.applied[]=true
        tracked=pending.count[]
        count_delta=isnothing(tracked.parent) ? nothing : (;version=1,tracked.parent,
            predicate=pending.shape.select_layout,program=plan.material,plan.ref,
            key=pending.shape.lossy ? pending.previous.support.key : nothing)
        return record_relation_operation!(evaluation,"Project",[source],layout,step.table,"count_projection_delta";count_delta)
    end
    # Only the selected branch's buffer is returned to the caller. Pairs
    # outside the bounded proof workspace remain explicitly unpriced.
    function join_read!(receipts,node,delivery,kind)
        isnothing(delivery) && return
        root=current_request()
        operation=delivery[]
        push!(receipts,(;join=isnothing(operation) ? "unpriced" : kind,operation,request=root.ref,
            term=wire_text(node),before=evaluation.scope.frame_ref,program=content_hash(root.program)))
    end
    function eligible_three_join(node)
        ledger,capture=COMPRESSION_RUN[],OPERATION_RECEIPTS[]
        (isnothing(ledger) || isnothing(capture) || !isnothing(COMPRESSION_TRIAL[]) ||
            !isdefined(@__MODULE__,:THREE_JOIN_VERSION) || !isempty(evaluation.withdrawn) ||
            purpose!=:observation || evaluation.scope.phase!="before" || evaluation.scope.episode!="visible-frame" ||
            slots!=["SceneBefore"] || relation_slot_identity(evaluation)!=0 ||
            evaluation.scope.frame_ref!=capture.recorder.before_ref || !isempty(JOIN_DEFINITION_CONTEXT[])) && return nothing
        shape=three_join_shape(node,registry,definitions)
        isnothing(shape) && return nothing
        haskey(memo,(identity,wire_text(shape.first_join))) && return nothing
        all(name->haskey(evaluation.atoms,name),shape.names) || return nothing
        atoms=map(name->evaluation.atoms[name],shape.names)
        sizes=map(t->length(t.rows),atoms)
        (sum(sizes)<=4096 && max(sizes[1],sizes[2])>32 && minimum(sizes)>0) || return nothing
        for atom in atoms
            isnothing(atom.completion_ref) && return nothing
            proof=evaluation.witnesses[atom.completion_ref]
            proof["kind"]=="finite_domain" && proof["event_reads"]==[evaluation.scope.frame_ref] || return nothing
        end
        return (;ledger,shape)
    end
    function realize_guard_join(screen,sparse,reads,inputs,header)
        shape=sparse.shape
        tables=map(t->evaluate(t,reads;parents=inputs),(shape.a,shape.b,shape.c))
        return screen_guard_join!(screen,sparse,tables,header,inputs)
    end
    function realize_three_join(plan,node,reads,receipts,delivery,parents)
        (;ledger,shape)=plan
        layout=(inner=shape.inner,outer=shape.outer)
        inputs=(shape.a,shape.b,shape.c)
        tables=map(arg->evaluate(arg,reads;receipts,parents),inputs)
        meter=query_meter()
        prepared=@timed prepare_three_join(ledger,evaluation,tables,layout)
        if !isnothing(prepared.value)
            query_mark!(meter,:prepare)
            joint=execute_three_join(evaluation,tables,layout,prepared,current_request(),wire_text(node),shape,meter,delivery)
            if !isnothing(joint)
                join_read!(receipts,node,delivery,"three_join")
                return joint
            end
        end
        # Preserve ordinary materialization and resumable reads on rejection.
        # C and its selection have already been read, so do not charge a hit.
        first=evaluate(shape.first_join,reads;receipts,parents)
        maintenance_request=isnothing(delivery) ? nothing : (;request=current_request(),term=wire_text(node),delivery)
        result=exact_relation_join(evaluation,first,tables[3],shape.outer;reads=values(reads),maintenance_request)
        join_read!(receipts,node,delivery,"binary_join")
        return result
    end
    function apply(node,reads;range=nothing,count_purpose=nothing,read_counts=true,receipts=count_reads,inputs=nothing)
        node["kind"] == "Call" || error("Expected relation operator")
        name = node["operator"]
        if haskey(definitions,name)
            body=instantiate_wire(definitions[name]["body"],node["args"])
            chain=JOIN_DEFINITION_CONTEXT[]
            return Base.ScopedValues.with(() -> evaluate(body,reads;read_counts,receipts,parents=inputs),JOIN_DEFINITION_CONTEXT=>(chain...,name))
        end
        op = registry[name]
        operation = op["descriptor"]["kind"]
        layout = op["descriptor"]["layout"]
        header = query_columns(signature,op["output"])
        result = if operation == "Atom"
            name = bound_relation_atom(evaluation,layout,only(node["args"]))
            pattern = isnothing(range) ? ntuple(_ -> nothing,length(header)) : range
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
            delivery=operation=="Join" && purpose==:observation && !isnothing(receipts) ?
                Ref{Union{Nothing,String}}(nothing) : nothing
            if operation=="Join" && read_counts && isnothing(range)
                screen=GUARD_OPERAND_SCREEN[]
                if !isnothing(screen) && purpose===:observation && isnothing(receipts) &&
                        isnothing(consumer) && isnothing(read_set)
                    sparse=Base.inferencebarrier(guard_operand_plan)(screen,evaluation,compiled,node,identity)
                    if !isnothing(sparse)
                        return Base.inferencebarrier(realize_guard_join)(screen,sparse,reads,inputs,header)
                    end
                end
                # Binary joins never need to compile the three-table execution
                # path. Establish shape and evidence before entering it.
                plan=eligible_three_join(node)
                if !isnothing(plan)
                    joint=Base.inferencebarrier(realize_three_join)(plan,node,reads,receipts,delivery,inputs)
                    joint.columns==header || error("Joint query changed its ordered header")
                    return joint
                end
            end
            args = if operation=="SelectEqual" && isnothing(get(layout,"right",nothing)) && is_atom(only(node["args"]))
                child=only(node["args"])
                input_header=query_columns(signature,registry[child["operator"]]["output"])
                pattern=only(relation_input_ranges(operation,layout,ntuple(_->nothing,length(header)),[input_header]))
                [apply(child,reads;range=pattern)]
            else
                [evaluate(child,reads;read_counts,receipts,parents=inputs) for child in node["args"]]
            end
            pending=read_counts && !isnothing(count_purpose) ? projection[] : nothing
            table = if operation == "ExpectedRows"
                Base.inferencebarrier(exact_expected_rows)(evaluation,args,op,header,registry,definitions)
            elseif operation == "Join"
                columns=NamedTuple[]
                if !isempty(definitions) && evaluation.scope.phase=="before" &&
                        !isnothing(COMPRESSION_RUN[]) && isnothing(COMPRESSION_TRIAL[])
                    for (side,operand) in enumerate(node["args"])
                        for key in layout["shared"]
                            attribute=named_before_join_attribute(signature,registry,definitions,operand,key[side],side)
                            isnothing(attribute) || push!(columns,attribute)
                        end
                    end
                end
                members=isnothing(reads) ? values(evaluation.reads) : values(reads)
                maintenance_request=read_counts && count_purpose in (:observation,:prediction) &&
                    isnothing(range) && isnothing(COMPRESSION_TRIAL[]) ?
                    (;request=current_request(),term=wire_text(node)) : nothing
                if !isnothing(delivery)
                    maintenance_request=(;request=current_request(),term=wire_text(node),delivery,
                        detached=!read_counts || !isnothing(COMPRESSION_TRIAL[]))
                end
                joined=exact_relation_join(evaluation,args...,layout;reads=members,attribute_columns=columns,maintenance_request)
                join_read!(receipts,node,delivery,"binary_join")
                joined
            elseif operation == "CountDistinct"
                query=relation_count_node(current_request(),node,ntuple(_->nothing,length(header)),op)
                count_step=!isnothing(pending) && node === pending.shape.count_node ? pending.count : nothing
                apply_relation_operator(evaluation,operation,args,layout;purpose=count_purpose,count_query=query,
                    count_reads=receipts,count_step)
            else
                updated=if !isnothing(pending) && node === pending.shape.select_node
                    advance_count_selection(pending,only(args),layout)
                elseif !isnothing(pending) && node === wire
                    advance_count_projection(pending,only(args),layout)
                else
                    nothing
                end
                isnothing(updated) ? apply_relation_operator(evaluation,operation,args,layout;purpose=count_purpose) : updated
            end
            live_relation_table(evaluation,table)
        end
        result.columns == header || error("Relation evaluator returned a different header")
        return result
    end
    isnothing(consumer) && return evaluate(wire,read_set)
    # Keep the caller's buffer separate from the local bindings in each
    # recursive evaluate/apply call. An empty result still depends on every
    # input range used to establish that the domain was closed.
    consumer_reads=Dict{Tuple{String,Tuple},RelationRead}()
    consumer_inputs=String[]
    answer=evaluate(wire,consumer_reads;parents=consumer_inputs)
    register_relation_consumer!(evaluation,consumer,(kind=:relation_query,scope=scope_identity(evaluation.scope)),
        answer,consumer_reads;inputs=consumer_inputs)
    isnothing(read_set) || merge!(read_set,consumer_reads)
    return answer
end

function relation_member(table, values)
    haskey(table.rows,Tuple(values)) && return proven
    return table.enumerated && table.domain_complete ? disproven : unknown_truth
end


function relation_member(tables::AbstractVector, values; interpretation_complete)
    isempty(tables) && return unknown_truth
    interpretation_complete || return unknown_truth
    results = [relation_member(table,values) for table in tables]
    return all(==(first(results)),results) ? first(results) : unknown_truth
end
