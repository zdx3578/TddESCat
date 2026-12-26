const SlotIntervention = Tuple{String,String,PublicActionKey}

mutable struct TransitionCandidate
    rule::EndpointTransform
    condition::TransitionCondition
    phase::Int  # zero denotes the final observation; positive indices specify an independent response frame
    version::String
    witnesses::Vector{String}
    observed::Dict{String,String}
    blocked::Dict{String,String}
    confirmed_contexts::Dict{Tuple{String,String},String}
    contradicted_contexts::Set{Tuple{String,String}}
    restricted::Bool
    checked::Set{String}
    supported::Bool
    numeric_guard::Tuple
    # A permutation can refine its classes while these concrete source/target
    # indices remain fixed. Evidence is local to the input, context and action.
    slot_evidence::Union{Nothing,Dict{SlotIntervention,Dict{Tuple{Int,Int},NamedTuple}}}
end
TransitionCandidate(rule,condition,phase,version,refs,observed,blocked,confirmed,contradicted,restricted,checked,supported,guard=()) =
    TransitionCandidate(rule,condition,phase,version,refs,observed,blocked,confirmed,contradicted,restricted,checked,supported,guard,
        rule isa SlotTransfer ? Dict{SlotIntervention,Dict{Tuple{Int,Int},NamedTuple}}() : nothing)

mutable struct SupportRelationSearch
    sources::Dict{Tuple,Vector{String}}
    pairs::Vector{NamedTuple}
    offers::Vector{NamedTuple}
    proofs::Dict{String,NamedTuple}
    turn::Bool
end
SupportRelationSearch() = SupportRelationSearch(Dict(),NamedTuple[],NamedTuple[],Dict(),true)

mutable struct SlotSearch
    queue::Vector{NamedTuple}
    turn::Bool
end
SlotSearch()=SlotSearch(NamedTuple[],false)

mutable struct TransitionMemory
    candidates::Dict{String,TransitionCandidate}
    triggers::Dict{Tuple{Int,Int,String},Vector{String}}
    actions::Dict{Int,Set{PublicActionKey}}
    readings::Dict{Tuple,Dict{String,NamedTuple}}
    frontiers::Dict{Tuple,ScalarFrontier}
    cursor::Int
    support_queue::Vector{SupportFrontier}
    support_observations::Dict{Tuple,Dict{String,NamedTuple}}
    support_turn::Bool
    source_parts::Dict{Tuple,Vector{String}}
    source_writes::Dict{Tuple,Set{Pixel}}
    joint_frontier::Vector{NamedTuple}
    joint_turn::Bool
    portable::Dict{Tuple{Int,String},Vector{Tuple{Int,String}}}
    derivations::Dict{String,NamedTuple}
    joint_assignments::Dict{Tuple,NamedTuple}
    role_language::Dict{String,NamedTuple}
    role_reopen::Vector{NamedTuple}
    role_turn::Bool
    residual_problems::Dict{String,NamedTuple}
    residual_claims::Dict{String,Set{String}}
    residual_results::Dict{NTuple{4,String},Dict{String,Symbol}}
    condition_queue::Vector{String}
    condition_cursor::Int
    condition_turn::Bool
    support_relations::SupportRelationSearch
    dependencies::DependencyIndex
    slot_search::SlotSearch
end
TransitionMemory() = TransitionMemory(Dict(),Dict(),Dict(),Dict(),Dict(),0,SupportFrontier[],Dict(),true,Dict(),Dict(),NamedTuple[],false,Dict(),Dict(),Dict(),Dict(),NamedTuple[],false,Dict(),Dict(),Dict(),String[],1,false,SupportRelationSearch(),DependencyIndex(),SlotSearch())

function transition_candidate(memory,trial;confirmed=false)
    stored=get(memory.candidates,trial.key,nothing)
    isnothing(stored) || return stored
    transfer=trial.transfer
    candidate=TransitionCandidate(transfer.rule,TransitionCondition(),transfer.phase,trial.key,
        copy(transfer.source_reads),Dict(),Dict(),Dict(),Set(),false,Set(),false,transfer.guard)
    if confirmed
        memory.candidates[trial.key]=candidate
        memory.derivations[trial.key]=hasproperty(trial,:rebound) ?
            merge(transfer,(source_reads=copy(transfer.source_reads),source_domain=trial.rebound)) : transfer
        push!(get!(Vector{String},memory.triggers,transfer.trigger),trial.key)
    end
    return candidate
end

function remember_endpoint!(memory,rule,trigger,phase,input,output,context,refs,observation)
    rule isa EdgeTransform || return nothing
    scope = (trigger,phase,rule.color,rule.edge,rule.fixed)
    rows = get!(Dict{String,NamedTuple},memory.readings,scope)
    rows[last(refs)] = (;input,output,context,refs,observation)
    frontier = get!(ScalarFrontier,memory.frontiers,scope)
    state=edge_numeric_state(input,rule.edge,observation)
    observe_numeric!(frontier,last(refs),isnothing(input) ? nothing : input[rule.edge],
        isnothing(output) ? nothing : output[rule.edge],state;reads=refs,phase)

    return rows
end

owns_endpoint_condition(rule) = rule isa Union{EdgeTransform,SupportTransform,JointSupportTransform}

function record_transition_condition!(memory,key,candidate,observation,outcome,context,refs;kwargs...)
    added=observe_condition!(candidate.condition,observation,outcome,context,refs,key,candidate.version,candidate.phase;kwargs...)
    if added && !candidate.condition.queued && mixed_condition_evidence(candidate.condition)
        candidate.condition.queued=true
        push!(memory.condition_queue,key)
    end
end

function replay_endpoint!(memory,key,candidate,rows,current)
    isnothing(rows) && return
    for (event,row) in rows
        current == event && continue
        (isnothing(row.input) || isnothing(row.output)) && continue
        state=edge_numeric_state(row.input,candidate.rule.edge,row.observation)
        scope=scalar_guard(candidate.numeric_guard,state)
        extent=get(something(row.observation,(;)),:domain,nothing)
        value=edge_value(candidate.rule,row.input)
        prediction=isnothing(value) ? nothing : Base.setindex(row.input,value,candidate.rule.edge)
        if isnothing(prediction) || !all(>(0),box_size(prediction)) ||
                !isnothing(extent) && !(inside_box(extent,prediction[1],prediction[2]) &&
                    inside_box(extent,prediction[3],prediction[4]))
            scope=disproven
        end
        signature = semantic_hash(row.input)
        fits = prediction==row.output
        if scope==proven && fits
            get!(candidate.observed,signature,event)
            get!(candidate.confirmed_contexts,(signature,row.context),event)
        elseif scope==proven
            restrict_transition!(candidate,event,signature,row.context)
        end
        if hasproperty(row.observation,:objects)
            query=(observable=true,raw_effect=fits,observed_value=row.output[candidate.rule.edge])
            applicability=scope==proven ? :applicable : scope==disproven ? :inapplicable : :unknown
            outcome=condition_outcome(fits ? :established : :refuted,(query,);applicability)
            record_transition_condition!(memory,key,candidate,row.observation,outcome,row.context,row.refs)
        end
    end
end

function numeric_endpoint_key(trigger,phase,rule::EdgeExpression,guard)
    expr=rule.expression
    syntax=expr isa ScalarProgram ? (string(expr.code),expr.ports) : (expr.coefficient,expr.offset)
    return semantic_hash([trigger,phase,rule.color,rule.edge,rule.fixed,"scoped-integer-program",syntax,guard])
end

function expand_scalar_transitions!(memory,work)
    isempty(memory.frontiers) && return nothing
    scopes = sort!(collect(keys(memory.frontiers));by=repr)
    memory.cursor = mod(memory.cursor,length(scopes))+1
    scope = scopes[memory.cursor]
    trigger,phase,color,edge,fixed = scope
    rows = memory.readings[scope]
    frontier = memory.frontiers[scope]
    added = String[]
    advance_numeric!(frontier,work)
    for ((expr,guard),claim) in frontier.claims
        length(claim.answers)==length(frontier.order) && any(==(:positive),values(claim.answers)) &&
            !any(==(:counterexample),values(claim.answers)) || continue
        rule = EdgeExpression(color,edge,fixed,expr)
        key = numeric_endpoint_key(trigger,phase,rule,guard)
        haskey(memory.candidates,key) && continue
        reads = unique([ref for e in frontier.order if claim.answers[e] in (:positive,:outside) for ref in rows[e].refs])
        candidate = TransitionCandidate(rule,TransitionCondition(),phase,key,reads,Dict(),Dict(),Dict(),Set(),false,Set(),false,guard)
        replay_endpoint!(memory,key,candidate,rows,nothing)
        memory.candidates[key] = candidate
        index_transition!(memory,trigger,key)
        push!(added,key)
    end
    return (;scope,added,frontier=(grammar=frontier.grammar_revision,unit=string(frontier.cursor),
        next_expression=string(frontier.grammar_cursor),pending=length(frontier.work)))
end

const SUPPORT_ROLE_INTERFACE=("typed_support_member","before")

function watch_support_source!(memory,scope,source,row)
    forms=get(row,:changed_forms,nothing)
    patterns=isnothing(forms) ? [(nothing,)] : [(shape,) for shape in sort!(collect(forms))]
    isempty(patterns) && return
    watches=[(;kind=:interest,space=SUPPORT_ROLE_INTERFACE,pattern) for pattern in patterns]
    id=semantic_hash(["support-role-interest",scope,source])
    register_consumer!(memory.dependencies,id,(;kind=:support_role,scope,source);reads=[row.previous,source],watches)
end

function restore_support_dependencies!(memory)
    # Older roots predate registration at observation. Reconstruct it once on import.
    for (scope,bank) in memory.support_observations, (source,row) in bank
        watch_support_source!(memory,scope,source,row)
    end
    return memory
end

function queue_role_snapshot!(memory,scope,source,bindings)
    added=sort!(collect(keys(bindings)))
    isempty(added) && return
    reads=[(name,semantic_hash(bindings[name])) for name in added]
    any(p->p.scope==scope && p.source==source && p.reads==reads,memory.role_reopen) && return
    push!(memory.role_reopen,(;scope,source,added,reads,bindings=deepcopy(bindings)))
end

function sync_support_language!(memory,language)
    updates=NamedTuple[]
    for name in sort!(collect(keys(language)))
        isequal(get(memory.role_language,name,nothing),language[name]) && continue
        fresh=add_role_occurrences!(memory.role_language,name,language[name];dependencies=memory.dependencies)
        isempty(fresh) && continue
        push!(updates,(;kind=:interest,space=SUPPORT_ROLE_INTERFACE,values=(canonical_bytes(language[name].template),),name,fresh))
    end
    isempty(updates) && return
    for hit in affected_by(memory.dependencies;updates)
        hit.origin.kind==:support_role || continue
        (;scope,source)=hit.origin
        for i in 1:maximum(length(c.fresh) for c in hit.causes)
            bindings=Dict(c.name=>c.fresh[i] for c in hit.causes if i<=length(c.fresh))
            queue_role_snapshot!(memory,scope,source,bindings)
        end
    end
end

function frozen_support_roles(memory,pending)
    invalid=memory.dependencies.invalid
    bank=get(memory.support_observations,pending.scope,nothing)
    (isnothing(bank) || !haskey(bank,pending.source) ||
        !isdisjoint((pending.source,bank[pending.source].previous),invalid)) && return nothing
    bindings=Dict{String,NamedTuple}()
    live=Dict{String,NamedTuple}()
    for (name,digest) in pending.reads
        current=get(memory.role_language,name,nothing)
        name in invalid && continue
        replacement=live_role_occurrence(memory.dependencies,name,current)
        isnothing(replacement) && continue
        live[name]=replacement
        row=get(get(pending,:bindings,memory.role_language),name,nothing)
        !isnothing(row) && semantic_hash(row)==digest &&
            !isnothing(live_role_occurrence(memory.dependencies,name,current,==(row))) && (bindings[name]=row)
    end
    if sort!(collect(keys(bindings)))!=pending.added
        queue_role_snapshot!(memory,pending.scope,pending.source,live)
        return nothing
    end
    return bindings
end

function support_role_reads(memory,rule)
    parts=rule isa JointSupportTransform ? rule.parts : (rule,)
    reads=String[]
    for part in parts, selector in part.selectors
        selector.kind in ("definition","partition_member") || continue
        role=get(memory.role_language,selector.ref,nothing)
        (isnothing(role) || selector.ref in memory.dependencies.invalid) && return nothing
        canonical_bytes(role.template)==selector.shape || return nothing
        source=live_role_occurrence(memory.dependencies,selector.ref,role,
            row->selector.kind=="partition_member" ?
                get(row,:witness,nothing)==selector.witness && row.members==selector.members :
                get(selector,:source_reads,role.reads)==row.reads)
        isnothing(source) && return nothing
        union!(reads,source.reads)
    end
    return reads
end

function queue_supports!(memory,before,after,trigger,phase,origin,event,previous,context;
        residuals=(),condition_before=nothing,edits=nothing,aligned=size(before.frame)==size(after.frame))
    archive = get!(Dict{String,NamedTuple},memory.support_observations,(trigger,phase))
    haskey(archive,event) && return
    for problem in residuals
        memory.residual_problems[problem.id]=problem
    end
    batch = if aligned && before.frame!=after.frame
        changes=support_changes(before,after,edits)
        layer=synthesize_effect_programs(before,after,changes;residuals)
        # These are competing hypotheses, not proofs. Keep the full residual
        # for the ordinary generator even when the source fit was exact.
        for images in (layer.rules,layer.compositions)
            isempty(images) || push!(memory.support_relations.pairs,
                (;scope=(trigger,phase),images,source=event))
        end
        support_frontiers(before,after,trigger,phase,origin,event,previous,context;
            language=memory.role_language,dependencies=memory.dependencies,residuals,edits,changes)
    else
        SupportFrontier[]
    end
    changed_forms = Set(a.shape for frontier in batch for a in frontier.atoms if a.kind=="shape")
    row = (;previous,context,origin,before=before.frame,after=after.frame,
        residuals=[p.id for p in residuals],condition_before,edits,aligned,changed_forms)
    archive[event]=row
    watch_support_source!(memory,(trigger,phase),event,row)
    append!(memory.support_queue,batch)
    if trigger[2]==6
        general = (trigger[1],trigger[2],"public-role-intervention")
        rows = get!(Dict{String,NamedTuple},memory.support_observations,(general,phase))
        rows[event] = row
        watch_support_source!(memory,(general,phase),event,row)
        queue_support_relation!(memory,(general,phase),event)
        for f in batch
            push!(memory.support_queue,SupportFrontier(f.event,f.previous,f.context,general,f.phase,f.origin,
                f.before,f.after,f.source_color,f.target_color,f.atoms,f.seeds,f.operations,0,0))
        end
    else
        queue_support_relation!(memory,(trigger,phase),event)
    end
end

function queue_support_relation!(memory,scope,event)
    search=memory.support_relations
    bank=memory.support_observations[scope]
    sources=get!(() -> sort!([e for e in keys(bank) if e!=event]),search.sources,scope)
    push!(sources,event)
    index=length(sources)
    index>1 && get(bank[event],:aligned,true) && push!(search.pairs,(;scope,index,partner=index-1,definitions=nothing))
end

function reopen_support_relations!(memory,pending)
    search=memory.support_relations
    sources=get(search.sources,pending.scope,())
    index=findfirst(==(pending.source),sources)
    (isnothing(index) || length(sources)<2) && return
    push!(search.pairs,(;scope=pending.scope,index,partner=length(sources),definitions=pending.added,
        bindings=pending.bindings))
end

support_relation_pending(search) = !isempty(search.offers) || !isempty(search.pairs)

function queue_support_refinement!(memory,trigger,phase,event,parent)
    general=trigger[2]==6 ? (trigger[1],trigger[2],"public-role-intervention") : trigger
    scope=(general,phase)
    bank=get(memory.support_observations,scope,nothing)
    isnothing(bank) && return
    (;rule,events,refinement)=parent
    allunique(events) && all(e->haskey(bank,e) && get(bank[e],:aligned,true),events) || return
    pushfirst!(memory.support_relations.pairs,(;scope,events,rule,refinement,source=event))
end

function next_support_relation!(memory,ground)
    search=memory.support_relations
    if isempty(search.offers) && hasproperty(first(search.pairs),:images)
        task=popfirst!(search.pairs)
        trigger,phase=task.scope
        for rule in task.images
            push!(search.offers,(;rule,trigger,phase,task.source,proof=nothing))
        end
    elseif !isempty(search.pairs) && hasproperty(first(search.pairs),:refinement)
        task=popfirst!(search.pairs)
        trigger,phase=task.scope
        bank=memory.support_observations[task.scope]
        offers=refine_support_transfer(bank,task.events,task.rule,phase,ground,task.refinement)
        prepend!(search.offers,[merge(offer,(;trigger,task.source)) for offer in offers])
    elseif isempty(search.offers)
        pair=popfirst!(search.pairs)
        (;scope,index,partner)=pair
        sources=search.sources[scope]
        if partner>1
            push!(search.pairs,merge(pair,(partner=partner-1,)))
        end
        index==partner && return nothing
        bank=memory.support_observations[scope]
        events=[sources[partner],sources[index]]
        contrast=findfirst(!in(events),sources)
        isnothing(contrast) || push!(events,sources[contrast])
        trigger,phase=scope
        language=isnothing(pair.definitions) ? memory.role_language :
            get(()->Dict(n=>memory.role_language[n] for n in pair.definitions),pair,:bindings)
        for candidate in support_transfer_factors(bank,events,ground;language,dependencies=memory.dependencies,action_id=trigger[2],phase)
            if isnothing(pair.definitions) || candidate.selector.kind in ("definition","partition_member")
                push!(search.offers,merge(candidate,(;trigger,source=sources[index])))
            end
        end
    end
    return isempty(search.offers) ? nothing : popfirst!(search.offers)
end

function offer_joint_subsets!(memory,scope,key,claim,before,after)
    parts = get!(Vector{String},memory.source_parts,scope)
    key in parts && return
    writes=Set{Pixel}((x,y) for (x,y,pos,_) in claim.cells if pos==1 && before.frame[y+1,x+1]!=after.frame[y+1,x+1])
    isempty(writes) && return
    others=copy(parts)
    push!(parts,key)
    memory.source_writes[(scope,key)]=writes
    isempty(others) && return
    # Prefer a compatible witness contributing additional required writes
    # of the same pigment. Every other subset remains in the same enumeration.
    rule=memory.candidates[key].rule
    partner=findfirst(others) do other
        q=memory.candidates[other].rule
        (q.input_color,q.query_color)==(rule.input_color,rule.query_color) || return false
        w=memory.source_writes[(scope,other)]
        return !issubset(w,writes) && !issubset(writes,w)
    end
    isnothing(partner) || ((others[1],others[partner])=(others[partner],others[1]))
    push!(memory.joint_frontier,(;scope,key,others,subset=big(1)))
end

function next_joint_support!(memory)
    cursor = popfirst!(memory.joint_frontier)
    selected = [k for (i,k) in pairs(cursor.others) if !iszero(cursor.subset & (big(1)<<(i-1)))]
    if cursor.subset+1 < big(1)<<length(cursor.others)
        push!(memory.joint_frontier,merge(cursor,(subset=cursor.subset+1,)))
    end
    keys = sort!([selected;cursor.key])
    parts = [memory.candidates[k].rule for k in keys]
    allunique(support_syntax(r) for r in parts) || return nothing
    return (;rule=JointSupportTransform(parts),scope=cursor.scope)
end

function record_joint_assignment!(memory,key,phase,before,event,claim)
    claim.kind==:joint_support || return
    # This is a contradiction or an open assignment in the computed joint
    # definition, scoped to its actual source. No environment sample is added.
    (claim.conflict || !isempty(claim.pending)) || return
    memory.joint_assignments[(key,phase,before,event)]=
        (;claim.roles,claim.conflicts,claim.pending,claim.read_set,claim.write_set)
end

"""Attach each phase's original unanswered pixel set to the actual bound output image."""
function bind_residual_image!(memory,key,rule,row,before,expected)
    ids=get(row,:residuals,())
    isempty(ids) && return
    cells=residual_image_cells(rule,expected)
    isnothing(cells) && return
    by_color=Dict{Tuple{Int,Int},Set{Pixel}}()
    for (x,y,positive,new) in cells
        positive==1 || continue
        old=Int(before.frame[y+1,x+1])
        old==new && continue
        push!(get!(Set{Pixel},by_color,(old,new)),(x,y))
    end
    for id in ids
        problem=memory.residual_problems[id]
        get(by_color,(problem.old,problem.new),nothing)==Set(problem.points) || continue
        push!(get!(Set{String},memory.residual_claims,key),id)
    end
end

function expand_support_transitions!(memory,work;reinterpretations=NamedTuple[])
    added = String[]
    views = IdDict{Matrix{UInt8},EndpointView}()
    ground(frame) = get!(() -> EndpointView(frame,public_components(frame)),views,frame)
    search=memory.support_relations
    registry=nothing
    for _ in 1:work
        proof=nothing
        search.turn=!search.turn
        ordinary=!isempty(memory.support_queue) || !isempty(memory.joint_frontier) || !isempty(memory.role_reopen)
        relational=support_relation_pending(search) && (search.turn || !ordinary)
        relational || (memory.role_turn=!memory.role_turn)
        if relational
            next=next_support_relation!(memory,ground)
            isnothing(next) && continue
            if !hasproperty(next,:rule)
                isnothing(registry) && (registry=support_transfer_signature())
                next=compile_support_offer(next,registry)
            end
            (;rule,trigger,source,proof)=next
            phase=isnothing(proof) ? next.phase : proof.phase
        elseif !isempty(memory.role_reopen) && (memory.role_turn || isempty(memory.support_queue) && isempty(memory.joint_frontier))
            pending=popfirst!(memory.role_reopen)
            scope,source=pending.scope,pending.source
            trigger,phase=scope
            language=frozen_support_roles(memory,pending)
            isnothing(language) && continue
            row=memory.support_observations[scope][source]
            frontiers = support_frontiers(ground(row.before),ground(row.after),trigger,phase,
                row.origin,source,row.previous,row.context;language,reopening=true,
                residuals=[memory.residual_problems[id] for id in get(row,:residuals,())],edits=get(row,:edits,nothing))
            append!(memory.support_queue,frontiers)
            reopen_support_relations!(memory,merge(pending,(bindings=language,)))
            kind = "support_role_interpretation"
            reads = [(name,semantic_hash(language[name])) for name in pending.added]
            work_id = interpretation_work_id(source,kind,scope,reads)
            push!(reinterpretations,(;work=work_id,event=source,kind,scope,reads,bindings=language,before=row.previous,
                admitted=[(;f.source_color,f.target_color,
                    roles=[a.ref for a in f.atoms if a.kind in ("definition","partition_member")]) for f in frontiers]))
            continue
        elseif isempty(memory.support_queue) && isempty(memory.joint_frontier)
            break
        elseif !isempty(memory.joint_frontier) && (isempty(memory.support_queue) || memory.joint_turn)
            memory.joint_turn=false
            next=next_joint_support!(memory)
            isnothing(next) && continue
            rule=next.rule
            trigger,phase,source=next.scope
        else
            memory.joint_turn=true
            f = popfirst!(memory.support_queue)
            rule = next_support_rule!(f)
            isnothing(rule) && continue
            push!(memory.support_queue,f)
            trigger,phase,source=f.trigger,f.phase,f.event
        end
        bank = memory.support_observations[(trigger,phase)]
        observation = bank[source]
        isdisjoint((source,observation.previous),memory.dependencies.invalid) || continue
        role_reads=support_role_reads(memory,rule)
        isnothing(role_reads) && continue
        key = semantic_hash([trigger,phase,"support-expression",support_syntax(rule)])
        if haskey(memory.candidates,key)
            rule isa SupportTransform || continue
            found=key in get(memory.source_parts,(trigger,phase,source),())
            isnothing(proof) && found && isempty(get(observation,:residuals,())) && continue
        end
        before,after = ground(observation.before),ground(observation.after)
        input = support_image_input(rule,before,observation.origin,proof,observation.previous)
        isnothing(input) && continue
        expected = endpoint_expectation(rule,input,before,observation.origin)
        isnothing(expected) && continue
        replay = endpoint_agreement(rule,expected,before,after)
        record_joint_assignment!(memory,key,phase,observation.previous,source,expected)
        eligible = replay.status==:established || replay.status==:unresolved && rule isa JointSupportTransform &&
            any(q->q.independent && q.status==:established,replay.queries)
        eligible && (replay.actual.changed || !isnothing(proof)) || continue
        bind_residual_image!(memory,key,rule,observation,before,expected)
        if haskey(memory.candidates,key)
            if !isnothing(proof) && !haskey(search.proofs,key)
                search.proofs[key]=proof
                union!(memory.candidates[key].witnesses,[r for p in proof.reads for r in (p.before_ref,p.event)])
                push!(added,key)
            end
            replay.actual.changed && offer_joint_subsets!(memory,(trigger,phase,source),key,expected,before,after)
            continue
        end
        reads=String[observation.previous,source]
        if !isnothing(proof)
            search.proofs[key]=proof
            union!(reads,[r for p in proof.reads for r in (p.before_ref,p.event)])
        end
        union!(reads,role_reads)
        candidate = TransitionCandidate(rule,TransitionCondition(),phase,key,reads,
            Dict(),Dict(),Dict(),Set(),false,Set(),false)
        for (event,row) in bank
            b,a = ground(row.before),ground(row.after)
            x = get(row,:aligned,true) ? support_image_input(rule,b,row.origin,proof,row.previous) : nothing
            claim = isnothing(x) ? nothing : endpoint_expectation(rule,x,b,row.origin)
            if !isnothing(claim) && !isempty(get(row,:residuals,())) &&
                    endpoint_agreement(rule,claim,b,a).status==:established
                bind_residual_image!(memory,key,rule,row,b,claim)
            end
            snapshot=get(row,:condition_before,nothing)
            # A legacy graph carries no complete before-condition read.
            if isnothing(claim)
                if !isnothing(snapshot)
                    outcome=condition_outcome(:unresolved,();applicability=:unknown,reason=:unbound_role)
                    record_transition_condition!(memory,key,candidate,snapshot,outcome,row.context,(row.previous,event))
                end
                continue
            end
            result=endpoint_agreement(rule,claim,b,a)
            v=result.status
            record_joint_assignment!(memory,key,phase,row.previous,event,claim)
            condition_refuted=false
            if !isnothing(snapshot)
                outcome=condition_outcome(v,result.queries)
                record_transition_condition!(memory,key,candidate,snapshot,outcome,row.context,(row.previous,event))
                condition_refuted=outcome.truth==:refuted
            end
            signature = semantic_hash(x)
            if v==:refuted || condition_refuted
                restrict_transition!(candidate,event,signature,row.context)
            elseif v==:established
                get!(candidate.observed,signature,event)
                get!(candidate.confirmed_contexts,(signature,row.context),event)
            end
        end
        memory.candidates[key] = candidate
        index_transition!(memory,trigger,key)
        rule isa SupportTransform && replay.actual.changed && offer_joint_subsets!(memory,(trigger,phase,source),key,expected,before,after)
        push!(added,key)
    end
    return added
end

function expand_condition_frontier!(memory,work;cursor=memory.condition_cursor)
    key=memory.condition_queue[cursor]
    candidate=memory.candidates[key]
    condition=candidate.condition
    definition=endpoint_domain_definition(key,candidate)
    effect=(;definition.key,definition.rule_type,definition.rule,definition.guard,definition.phase)
    result=advance_transition_condition!(condition,work;effect)
    if result.complete
        finish_condition_frontier!(memory,condition,cursor)
    else
        memory.condition_cursor=mod1(cursor+1,length(memory.condition_queue))
    end
    return (;definition=key,result...)
end

function finish_condition_frontier!(memory,condition,index)
    condition.queued=false
    isnothing(index) && return
    memory.condition_queue[index]=last(memory.condition_queue)
    pop!(memory.condition_queue)
    memory.condition_cursor=index>length(memory.condition_queue) ? 1 : index
end

function endpoint_support_request(row)
    return (;kind="supporting_endpoint_response",scope=row.definition,event=row.event,before_ref=row.source,
        ticket=get(row,:ticket,row.version),window=string(row.window),row.phase)
end

function install_endpoint_support!(memory,request)
    condition=memory.candidates[request.scope].condition
    row=condition.rows[request.event]
    row.outcome.truth==:refuted && endpoint_support_request(row)==request ||
        error("Endpoint support search lost its original refuted ticket")
    condition.rows[request.event]=merge(row,(support_request=request,))
end

function pending_endpoint_support(candidate,context,signature,history)
    rows=candidate.condition.rows
    if !candidate.restricted || isnothing(rows) || !isnothing(candidate.condition.construction)
        return ()
    end
    pending=NamedTuple[]
    for row in values(rows)
        row.outcome.truth==:supported && return ()
        if row.context==context && get(row,:input_signature,signature)==signature &&
                endpoint_history_binding(row.observation.history)==endpoint_history_binding(history)
            return ()
        end
        hasproperty(row,:support_request) && push!(pending,row.support_request)
    end
    return sort!(pending;by=r->r.event)
end

function fit_revised_endpoint!(memory,key,event,advance;optimize=run->run(),
        explicit_search=false,start_explicit_search=()->nothing)
    candidate=memory.candidates[key]
    condition=candidate.condition
    witness=condition.rows[event]
    witness.outcome.truth==:refuted || error("Endpoint repair lacks its confirmed refutation")
    matching=sort!([r.event for r in values(condition.rows) if r.outcome.truth==:supported])
    negatives=sort!([r.event for r in values(condition.rows) if r.outcome.truth==:refuted])
    reads=Dict(row.event=>row.observation.history.reads for row in values(condition.rows)
        if row.event in matching || row.event in negatives)
    receipt_reads=Dict(row.event=>endpoint_receipt_reads(row.observation.history) for row in values(condition.rows)
        if haskey(reads,row.event) && !isempty(endpoint_receipt_keys(row.observation.history)))
    receipt=(;scope=key,version=get(witness,:ticket,witness.version),refutation=event,
        anchors=matching,negatives,reads,receipt_reads,
        contact_version=Int(all(r->hasproperty(r.observation,:contacts),
            (r for r in values(condition.rows) if r.event in keys(reads)))))
    isempty(matching) && return (;receipt...,frontiers=NamedTuple[],status="awaiting_supporting_response",
        next_query=endpoint_support_request(witness))
    advance()
    factored = explicit_search ? nothing : optimize(()->factored_transition_guards(condition,256;clause_families=true))
    if !isnothing(factored)
        old=condition.construction
        rows=values(condition.rows)
        solutions=Dict{String,NamedTuple}()
        if !isnothing(old)
            for (id,previous) in old.solutions
                guard=grade_transition_guard(previous.terms,rows)
                isnothing(guard) || (solutions[id]=guard)
            end
        end
        finished=(events=factored.events,known=factored.known,inputs=factored.inputs,frontiers=Dict{String,GuardFrontier}(),
            solutions,finished=factored.finished,next=Int[1],factored=factored.proofs)
        condition.construction=finished
        finish_condition_frontier!(memory,condition,findfirst(==(key),memory.condition_queue))
        current=applicable_condition(condition,witness.observation)
        (isnothing(current) || current.truth!=proven) ||
            error("A replacement condition relabelled its confirmed counterexample")
        frontiers=[f.proof for f in factored.proofs]
        return (;receipt...,frontiers,status="finite_scope_evaluated")
    end
    explicit_search || start_explicit_search()
    while true
        index=findfirst(==(key),memory.condition_queue)
        previous=isnothing(condition.construction) ? 0 : length(condition.construction.finished)
        result=optimize() do
            if isnothing(index)
                effect=endpoint_domain_definition(key,candidate)
                effect=(;effect.key,effect.rule_type,effect.rule,effect.guard,effect.phase)
                advance_transition_condition!(condition,256;effect)
            else
                expand_condition_frontier!(memory,256;cursor=index)
            end
        end
        result.complete && break
        result.visited>0 || length(condition.construction.finished)>previous ||
            error("A necessary condition search failed to advance its original frontier")
        advance()
    end
    current=applicable_condition(condition,witness.observation)
    (isnothing(current) || current.truth!=proven) ||
        error("A replacement condition relabelled its confirmed counterexample")
    finished=condition.construction
    Set(matching)==finished.finished || error("Condition search stopped with active support anchors")
    rows=sort!(collect(values(condition.rows));by=r->r.event)
    terms=Dict(predicate_key(p)=>p for p in transition_condition_pool(filter(r->r.outcome.truth!=:unknown,rows)))
    frontiers=map(matching) do ref
        f=finished.frontiers[ref]
        f.cursor>length(f.queue) && isempty(f.deferred) ||
            error("An evaluated condition retained executable guard work")
        distinction=transition_distinction([terms[key] for key in f.literals],rows)
        (;ref,digest=f.digest,literals=f.literals,solutions=collect.(f.solutions),distinction)
    end
    return (;receipt...,frontiers,status="finite_scope_evaluated")
end

function open_condition_cursor(memory,paused)
    queue=memory.condition_queue
    isempty(queue) && return nothing
    for offset in 0:length(queue)-1
        index=mod1(memory.condition_cursor+offset,length(queue))
        queue[index] in paused || return index
    end
    return nothing
end

endpoint_example_key(trigger,phase,identity) = phase==0 ? semantic_hash([trigger,identity]) :
    semantic_hash([trigger,identity,"indexed_public_frame",phase-1])

function slot_progress(layer)
    matches=layer.status==:layer_complete ? length(layer.rules) : nothing
    return (;layer.status,layer.work,layer.spent,layer.provisional,matches)
end

function record_slot_layer!(memory,example,source)
    layer=example.layer
    signature=semantic_hash((;source,boxes=example.rule.boxes,example.input,example.output))
    queue=memory.slot_search.queue
    position=findfirst(r->r.signature==signature,queue)
    if layer.status==:work_limit
        job=(;source,signature,layer.continuation)
        if isnothing(position)
            push!(queue,job)
        elseif queue[position].continuation.spent<layer.spent
            queue[position]=job
        end
    elseif !isnothing(position)
        deleteat!(queue,position)
    end
    return (;source,signature,slot_progress(layer)...)
end

# Bind a deferred publication back to the same ordered layout and both
# original frames. A later observation is never its training witness.
function slot_source_matches(row,job)
    c=job.continuation
    before=EndpointView(row.before,public_components(row.before))
    after=EndpointView(row.after,public_components(row.after))
    extent=box_size(first(c.boxes))
    boxes=sort!([b for b in keys(before.rectangles) if box_size(b)==extent])
    return length(boxes)==length(c.boxes) && all(eachindex(boxes)) do i
        box=boxes[i]
        offset_box(box,.-row.origin)==c.boxes[i] && before.rectangles[box]==c.input[i] &&
            get(after.rectangles,box,nothing)==c.output[i]
    end
end

function expand_slot_layer!(memory,slot_work)
    search=memory.slot_search
    job=first(search.queue)
    (;source,signature,continuation)=job
    (;trigger,phase,origin,context,event,before_ref)=source
    (;boxes,input,output)=continuation
    added=String[]
    function finish(progress)
        popfirst!(search.queue)
        return (;source,signature,progress...,added,pending=length(search.queue))
    end
    function withdraw()
        return finish((;status=:withdrawn,work=0,continuation.spent,
            provisional=0,matches=nothing))
    end
    signature==semantic_hash((;source,boxes,input,output)) || return withdraw()
    bank=get(memory.support_observations,(trigger,phase),nothing)
    row=isnothing(bank) ? nothing : get(bank,event,nothing)
    !isnothing(row) && row.aligned && row.previous==before_ref &&
        row.context==context && row.origin==origin &&
        isdisjoint((event,before_ref,signature),memory.dependencies.invalid) || return withdraw()
    layer=synthesize_slot_programs(boxes,input,output;max_work=slot_work,continuation)
    if layer.status==:work_limit
        push!(search.queue,(;source,signature,layer.continuation))
    elseif !slot_source_matches(row,job)
        return finish((;status=:withdrawn,layer.work,layer.spent,provisional=0,matches=nothing))
    elseif layer.status==:layer_complete
        for rule in layer.rules
            key=endpoint_example_key(trigger,phase,("slot-program",boxes,rule.program))
            # A live candidate can already carry evidence from later
            # receipts. Never re-label it from an earlier search.
            haskey(memory.candidates,key) && continue
            refs=[before_ref,event]
            candidate=TransitionCandidate(rule,TransitionCondition(),phase,key,refs,
                Dict(),Dict(),Dict(),Set(),false,Set(),false)
            fit=register_transition!(candidate,key,trigger,origin,input,output,context,refs,NamedTuple[])
            fit==:compatible || error("Deferred slot program lost its training fit")
            memory.candidates[key]=candidate
            index_transition!(memory,trigger,key)
            push!(added,key)
        end
    end
    return finish(slot_progress(layer))
end

# Share the existing scheduler. A unit funds at most one bounded landmark
# slice. With only one unit, alternate it with the other synthesis families.
function expand_transition_frontier!(memory,work;paused=(),slot_work=SLOT_PROGRAM_WORK)
    positive_integer(work) && positive_integer(slot_work) || throw(ArgumentError("Invalid synthesis work"))
    search=memory.slot_search
    isempty(search.queue) && return expand_other_transitions!(memory,work;paused)
    if work==1 && (other_transition_work(memory) || !isnothing(open_condition_cursor(memory,paused)))
        search.turn=!search.turn
        # A fruitless search consumed its unit just as a successful one did.
        search.turn || return expand_other_transitions!(memory,work;paused)
    end
    slots=expand_slot_layer!(memory,slot_work)
    other=work==1 ? nothing : expand_other_transitions!(memory,work-1;paused)
    isnothing(other) && return (;scope="slots",frontier=nothing,added=slots.added,condition=nothing,
        reinterpretations=NamedTuple[],slot_search=slots)
    return merge(other,(added=[slots.added;other.added],slot_search=slots))
end

other_transition_work(memory) = !isempty(memory.frontiers) || !isempty(memory.support_queue) ||
    !isempty(memory.joint_frontier) || !isempty(memory.role_reopen) || support_relation_pending(memory.support_relations)

function expand_other_transitions!(memory,work;paused=())
    condition=nothing
    cursor=open_condition_cursor(memory,paused)
    if !isnothing(cursor)
        units=other_transition_work(memory) ? div(work,2)+Int(isodd(work) && memory.condition_turn) : work
        memory.condition_turn=!memory.condition_turn
        units>0 && (condition=expand_condition_frontier!(memory,units;cursor))
        work-=units
    end
    support_pending = !isempty(memory.support_queue) || !isempty(memory.joint_frontier) ||
        !isempty(memory.role_reopen) || support_relation_pending(memory.support_relations)
    support_work = !support_pending ? 0 : isempty(memory.frontiers) ? work :
        div(work,2)+Int(isodd(work) && memory.support_turn)
    work>0 && (memory.support_turn = !memory.support_turn)
    scalar = work>support_work ? expand_scalar_transitions!(memory,work-support_work) : nothing
    reinterpretations=NamedTuple[]
    support = expand_support_transitions!(memory,support_work;reinterpretations)
    isnothing(scalar) && isempty(support) && isempty(reinterpretations) && isnothing(condition) && return nothing
    isnothing(scalar) && return (;scope="support",frontier=nothing,added=support,condition,reinterpretations)
    return merge(scalar,(added=[scalar.added;support],condition,reinterpretations))
end

# Per-frame prefixes share the visible component, while the denominator
# and both relative coordinates remain part of each distinct public click.
function indexed_click_profile(cache,group,point)
    isnothing(cache) && return click_profile(group,point)
    item=get!(cache,group) do
        (;head=query_hash_prefix("[6,",canonical_bytes(shape_template(group)),","),
            origin=anchor(group),unit=support_grid(group).unit)
    end
    click=Tuple(relative_click(point,item.origin,item.unit))
    complete_query_hash(item.head,canonical_bytes(click),"]")
end

function transition_binding(action,groups,profiles=nothing)
    id,x,y = action_key(action)
    id!=6 && return (;profile=primitive_profile(id),origin=(0,0))
    group = point_component(groups,(x,y))
    isnothing(group) && return nothing
    return (;profile=indexed_click_profile(profiles,group,(x,y)),origin=(x,y))
end

function index_transition!(memory,trigger,key)
    local_keys=get!(Vector{String},memory.triggers,trigger)
    key in local_keys || push!(local_keys,key)
    portable=get!(Vector{Tuple{Int,String}},memory.portable,(trigger[2],trigger[3]))
    (trigger[1],key) in portable || push!(portable,(trigger[1],key))
    return key
end

function translated_scalar(p::ScalarProgram,shift)
    iszero(shift) && return p
    occurrence=0
    function replace(code)
        if iszero(code)
            occurrence+=1
            primary = occurrence>length(p.ports) || isempty(p.ports[occurrence])
            return primary ? scalar_binary(4,big(0),scalar_constant(shift)) : code
        end
        payload,tag=divrem(code-1,8)
        iszero(tag) && return code
        tag<=2 && return 1+tag+8replace(payload)
        a,b=scalar_children(payload)
        return scalar_binary(tag,replace(a),replace(b))
    end
    return ScalarProgram(scalar_binary(3,replace(p.code),scalar_constant(shift)),p.ports)
end

function rebound_rules(rule,view,origin,action_id)
    if rule isa EdgeTransform
        # The opposite edge anchors the learned coordinate system. The two
        # perpendicular edges certify the role's public cross-section.
        opposite=mod1(rule.edge+2,4)
        cross=isodd(rule.edge) ? (2,4) : (1,3)
        out=NamedTuple[]
        for (absolute,color) in view.rectangles
            color==rule.color || continue
            box=offset_box(absolute,.-origin)
            box[cross[2]]-box[cross[1]] == rule.fixed[cross[2]]-rule.fixed[cross[1]] || continue
            fixed=mask_edge(box,rule.edge)
            shift=box[opposite]-rule.fixed[opposite]
            next = if rule isa EdgeDisplacement
                EdgeDisplacement(color,rule.edge,fixed,rule.delta)
            elseif rule.expression isa ScalarProgram
                EdgeExpression(color,rule.edge,fixed,translated_scalar(rule.expression,shift))
            else
                e=rule.expression
                EdgeExpression(color,rule.edge,fixed,ScalarEffect(e.coefficient,e.offset+(1-e.coefficient)*shift))
            end
            push!(out,(;rule=next,shift,binding=(color,rule.edge,fixed)))
        end
        return out
    elseif rule isa SlotTransfer
        return slot_rebindings(rule,view,origin)
    elseif rule isa Union{SupportTransform,JointSupportTransform}
        parts=rule isa JointSupportTransform ? rule.parts : (rule,)
        # A primitive's origin is the screen origin. Source pixel coordinates
        # in that coordinate system have no role mapping in the new level.
        any(term.kind=="coordinate" && action_id!=6 for p in parts for term in p.selectors) && return NamedTuple[]
        input=endpoint_input(rule,view,origin)
        (isnothing(input) || rule isa JointSupportTransform && any(isnothing,input)) && return NamedTuple[]
        return [(;rule,shift=0,binding=semantic_hash(input))]
    end
    return NamedTuple[]
end

function transition_options(memory,level,action,binding,view)
    trigger=(level,action["id"],binding.profile)
    profiles=action["id"]==6 ? unique([binding.profile,"public-role-intervention"]) : [binding.profile]
    options=NamedTuple[]
    seen=Set{String}()
    for profile in profiles
        for key in get(memory.triggers,(level,action["id"],profile),String[])
            key in seen && continue
            push!(seen,key)
            original=memory.candidates[key]
            parent=get(memory.derivations,key,nothing)
            if !isnothing(parent) && hasproperty(parent,:layout)
                # A revoked source cannot silently issue fresh experiments.
                haskey(memory.candidates,parent.source) && !memory.candidates[parent.source].restricted || continue
                any(isnothing,endpoint_input(original.rule,view,binding.origin)) && continue
            end
            push!(options,(;key,candidate=original,transfer=parent))
            isnothing(parent) && !original.restricted && original.phase==0 && action["id"] in 1:5 || continue
            rebound=translated_role_candidate(original.rule,view)
            isnothing(rebound) && continue
            id=semantic_hash(["rebound-intension",key,level,rebound.binding])
            id in seen && continue
            push!(seen,id)
            transfer=get(memory.derivations,id,nothing)
            if isnothing(transfer)
                transfer=(;source=key,source_level=level,trigger,source_reads=copy(original.witnesses),
                    original.phase,rebound.rule,rebound.binding,guard=(),layout=first(rebound.binding))
            end
            candidate=transition_candidate(memory,(key=id,transfer=transfer))
            push!(options,(key=id,candidate,transfer))
        end
        for (source_level,source) in get(memory.portable,(action["id"],profile),Tuple{Int,String}[])
            source_level==level && continue
            original=memory.candidates[source]
            for rebound in rebound_rules(original.rule,view,binding.origin,action["id"])
                key=semantic_hash(["rebound-intension",source,level,rebound.binding])
                key in seen && continue
                push!(seen,key)
                guard=Tuple((k,k=="value" ? v+rebound.shift : v) for (k,v) in original.numeric_guard)
                transfer=(;source,source_level,trigger,source_reads=original.witnesses,original.phase,
                    rebound.rule,rebound.binding,guard)
                candidate=transition_candidate(memory,(;key,transfer))
                push!(options,(;key,candidate,transfer))
            end
        end
    end
    return options
end

endpoint_scope_excluded(candidate,location) = location in candidate.contradicted_contexts

function required_support_confirmation(candidate,relation,location,extent,guard)
    isnothing(candidate.condition.rows) && return nothing
    expression=semantic_hash(relation)
    guarded=isnothing(guard) || !guard.qualified ? () : guard.guard.support
    for event in sort!(collect(keys(candidate.condition.rows));rev=true)
        row=candidate.condition.rows[event]
        confirmation=get(row,:support_confirmation,nothing)
        isnothing(confirmation) && continue
        original=(confirmation.signature,row.context)
        row.outcome.truth==:supported && confirmation.expression==expression && row.observation.extent==extent &&
            !endpoint_scope_excluded(candidate,original) || continue
        candidate.restricted && original!=location && event ∉ guarded && continue
        return merge(confirmation,(;row.source,row.event,row.context,row.ticket))
    end
    return nothing
end

function transition_trials(memory,obs,action,view,context;history=EMPTY_ENDPOINT_HISTORY,condition_views=Dict{Pixel,NamedTuple}(),
                           before_ref=nothing,profiles=nothing,support_inputs=nothing)
    binding = transition_binding(action,view.groups,profiles)
    isnothing(binding) && return NamedTuple[]
    history=endpoint_input_history(action,history)
    # Primitive commands and a click at (0,0) share an origin. An isolated
    # condition must neither use nor populate their cached observation.
    guard_command(action["id"]) || (condition_views=Dict{Pixel,NamedTuple}())
    trigger = (obs.levels_completed,action["id"],binding.profile)
    trials = NamedTuple[]
    for option in transition_options(memory,obs.levels_completed,action,binding,view)
        (;key,candidate,transfer)=option
        rule = candidate.rule
        if rule isa Union{SupportTransform,JointSupportTransform}
            isdisjoint(candidate.witnesses,memory.dependencies.invalid) || continue
            isnothing(support_role_reads(memory,rule)) && continue
        end
        support_relation=get(memory.support_relations.proofs,isnothing(transfer) ? key : transfer.source,nothing)
        input = support_image_input(rule,view,binding.origin,support_relation,before_ref;support_inputs)
        isnothing(input) && continue
        numeric_applicability=proven
        if rule isa EdgeTransform && !isempty(candidate.numeric_guard)
            state=edge_numeric_state(input,rule.edge,rectangle_observation(view,binding.origin))
            numeric_applicability=scalar_guard(candidate.numeric_guard,state)
            numeric_applicability==disproven && continue
        end
        signature = semantic_hash(input)
        location = (signature,context)
        joint_excluded=endpoint_scope_excluded(candidate,location)
        conflicted = haskey(candidate.blocked,signature)
        local_witness = get(candidate.confirmed_contexts,location,nothing)
        guard = if candidate.restricted && (joint_excluded || isnothing(local_witness)) &&
                !isnothing(candidate.condition.construction)
            observation=get!(() -> transition_condition_observation(view,binding.origin,history),condition_views,binding.origin)
            applicable_condition(candidate.condition,observation)
        end
        inferred=!isnothing(guard) && guard.truth==proven && guard.qualified
        guard_question=!isnothing(guard) && guard.truth!=disproven && !inferred
        outside=!isnothing(guard) && guard.truth==disproven
        tested=guard_question && any(r->r.context==context &&
            endpoint_history_binding(r.observation.history)==endpoint_history_binding(history),values(candidate.condition.rows))
        requests = joint_excluded || outside || inferred || guard_question || numeric_applicability!=proven ?
            () : pending_endpoint_support(candidate,context,signature,history)
        support_question=!isempty(requests)
        joint_applicable = (!joint_excluded || inferred) && !outside &&
            (!conflicted || !isnothing(local_witness) || inferred || guard_question || support_question) &&
            (!candidate.restricted || haskey(candidate.observed,signature) || inferred || guard_question || support_question)
        if !joint_applicable && !(rule isa SlotTransfer)
            continue
        end
        slots=()
        slot_observations=isnothing(candidate.slot_evidence) ? nothing :
            get(candidate.slot_evidence,(signature,context,action_key(action)),nothing)
        !joint_applicable && isnothing(slot_observations) && continue
        expected = endpoint_expectation(rule,input,view,binding.origin)
        isnothing(expected) && continue
        if rule isa SlotTransfer
            slot_reads=String[]
            slots=map(enumerate(expected.ports)) do (i,p)
                length(p.sources)==1 && !isnothing(p.expected) || return nothing
                source=only(p.sources)
                evidence=isnothing(slot_observations) ? nothing : get(slot_observations,(i,source),nothing)
                isnothing(evidence) || append!(slot_reads,(evidence.before_ref,evidence.event))
                (;source,box=expected.ports[source].box,p.expected,evidence)
            end
            if !joint_applicable
                any(s->!isnothing(s) && !isnothing(s.evidence),slots) || continue
                ports=map(expected.ports,slots) do port,slot
                    usable=!isnothing(slot) && (isnothing(slot.evidence) || slot.evidence.status!=:withdrawn)
                    usable ? port : merge(port,(expected=nothing,))
                end
                expected=slot_expectation(ports)
                expected.known>0 || continue
            end
        end
        if candidate.phase > 0
            expected = merge(expected,(frame_index=candidate.phase-1,recovery=recovery_ports(rule,input,expected,view)))
        end
        support_question && !any(p->p.independent && !isnothing(p.expected),endpoint_ports(rule,expected)) && continue
        partial = expected.known < expected.total
        contrast = signature ∉ candidate.checked && (!candidate.supported || partial || !isnothing(support_relation)) ||
            !joint_applicable && any(s->!isnothing(s) && isnothing(s.evidence),slots) ||
            guard_question && !tested || support_question
        reads = copy(candidate.witnesses)
        for request in requests
            append!(reads,(request.before_ref,request.event))
        end
        seen = conflicted ? local_witness : get(candidate.observed,signature,nothing)
        isnothing(seen) || push!(reads,seen)
        isnothing(local_witness) || push!(reads,local_witness)
        conflicted && push!(reads,candidate.blocked[signature])
        scope = !joint_applicable ? :independent_slots : inferred ? :inferred_context :
            support_question ? :support_experiment : guard_question ? :condition_experiment : conflicted ? :observed_context :
            candidate.restricted ? :observed_input : :hypothesis
        joint_applicable && (inferred || guard_question) && append!(reads,guard.reads)
        rule isa SlotTransfer && append!(reads,slot_reads)
        validation = isnothing(support_relation) ? nothing :
            required_support_confirmation(candidate,support_relation,location,size(view.frame),guard)
        isnothing(validation) || append!(reads,(validation.source,validation.event))
        unique!(reads)
        clauses = joint_applicable && inferred ? guard.clauses : nothing
        condition_proof = joint_applicable && inferred ?
            merge(guard.guard,(definition=endpoint_domain_definition(key,candidate),)) : nothing
        residual_origins=String[]
        residual_qualified=String[]
        residual_covers_prediction=false
        cells=haskey(memory.residual_claims,key) ? residual_image_cells(rule,expected) : nothing
        if !isnothing(cells) && hasproperty(obs,:game_id)
            available=sort(obs.available_actions)
            claimed=Dict((x,y)=>color for (x,y,pos,color) in cells if pos==1)
            qualified=Set{Pixel}()
            for id in sort!(collect(get(memory.residual_claims,key,())))
                r=memory.residual_problems[id]
                r.game==obs.game_id && r.level==obs.levels_completed && r.action==action &&
                    r.shape==size(view.frame) && r.available==available &&
                    (candidate.phase==0 ? r.window=="final" && r.phase==-1 : r.window=="indexed" && r.phase==candidate.phase-1) || continue
                # A held-out frame may bind a smaller support. Such a trial
                # still tests the rule but cannot settle the original region.
                all(p->get(claimed,p,nothing)==r.new && screen_color(view.frame,p)==r.old,r.points) || continue
                outcomes=get(memory.residual_results,(key,signature,context,id),nothing)
                if !isnothing(outcomes)
                    union!(reads,sort!([evt for (evt,v) in outcomes if v!=:unknown]))
                    :refuted in values(outcomes) && continue
                end
                push!(residual_origins,id)
                union!(reads,[r.before_ref,r.event])
                if !isnothing(outcomes) && :supported in values(outcomes)
                    push!(residual_qualified,id)
                    union!(qualified,r.points)
                else
                    contrast=true
                end
            end
            residual_covers_prediction=!isempty(qualified) && !partial && length(qualified)==length(cells)
        end
        # Variation in the proof or guard belongs to the frozen interpretation.
        material=isnothing(condition_proof) ? clauses : (clauses,condition_proof.id)
        support_question && (material=requests)
        version = candidate.restricted || !isempty(residual_origins) ?
            semantic_hash([candidate.version,string(scope),signature,material,sort(copy(reads)),residual_origins]) : candidate.version
        endpoint=rule isa Union{EdgeTransform,SlotTransfer}
        local_confirmation=endpoint && !isnothing(local_witness) &&
            endpoint_context_signature(signature,context,candidate.version) in candidate.checked
        general_support=if inferred
            isnothing(transfer)
        elseif endpoint
            candidate.supported && isnothing(transfer) && !candidate.restricted
        else
            candidate.supported && (!candidate.restricted && isnothing(transfer) ||
                signature in candidate.checked && !isnothing(local_witness))
        end
        # A landmark hypothesis predicts color, not object identity. The
        # unrestricted slot learner retains sole authority to give a uniquely
        # resolved correspondence to control.
        hypothetical=rule isa SlotTransfer && !isnothing(rule.program)
        supported_here=!hypothetical && !support_question && joint_applicable && numeric_applicability==proven &&
            (residual_covers_prediction || local_confirmation || general_support)
        trial=(;key,version,signature,expected,contrast,scope,reads,clauses,transfer,supported_here,numeric_applicability,
            edge=rule isa EdgeTransform ? rule.edge : 0)
        support_question && (trial=merge(trial,(support_requests=requests,)))
        isnothing(support_relation) || (trial=merge(trial,(;support_relation)))
        isnothing(validation) || (trial=merge(trial,(support_validation=validation,)))
        isnothing(condition_proof) || (trial=merge(trial,(;condition_proof)))
        rule isa SlotTransfer && (trial=merge(trial,(;slots,joint_applicable)))
        hypothetical && (trial=merge(trial,(slot_program=rule.program,)))
        if isempty(residual_origins)
            push!(trials,trial)
        else
            syntax=support_syntax(rule)
            profiles=action["id"]==6 ? unique([binding.profile,"public-role-intervention"]) : [binding.profile]
            role=only((obs.levels_completed,action["id"],profile) for profile in profiles if
                semantic_hash([(obs.levels_completed,action["id"],profile),candidate.phase,"support-expression",syntax])==key)
            push!(trials,merge(trial,(;residual_origins,residual_qualified,residual_definition=(;trigger=role,syntax))))
        end
    end
    return trials
end

"""Set-valued disagreement for versions making a claim about the same public operand."""
# Discrete endpoint observations admit a one-pass histogram. Preserve
# the original == semantics for other values (including signed zero).
function endpoint_separation(known)
    if !all(v->v isa Integer || v isa AbstractString,known)
        return length(known)-maximum((count(==(v),known) for v in unique(known));init=0)
    end
    length(known)<=1 && return 0
    counts=Dict{Any,Int}()
    largest=0
    for v in known
        n=counts[v]=get(counts,v,0)+1
        largest=max(largest,n)
    end
    length(known)-largest
end

function endpoint_comparisons(trials,measurements=())
    groups=Dict{Tuple,Dict{Tuple{String,String},Any}}()
    function claim!(scope,key,version,value)
        rows=get!(Dict{Tuple{String,String},Any},groups,scope)
        id=(key,version)
        rows[id]=haskey(rows,id) && rows[id]!=value ? nothing : value
    end
    for trial in trials
        p=trial.expected
        phase=get(p,:frame_index,-1)
        edge=get(trial,:edge,0)
        conflict=get(p,:conflict,false) || get(trial,:numeric_applicability,proven)!=proven
        if hasproperty(p,:box)
            scope=edge_variable(p.source,p.color,edge,phase)
            claim!(scope,trial.key,trial.version,conflict ? nothing : p.box[edge])
        elseif hasproperty(trial,:support_relation)
            for (x,y,_,color) in p.cells
                claim!(pixel_variable(x,y,phase),trial.key,trial.version,color)
            end
        elseif get(p,:kind,nothing) in (:support_transform,:joint_support)
            joint=p.kind==:joint_support
            parts=joint ? p.claims : (p,)
            for (i,part) in enumerate(parts)
                unbound_peer=joint && any(j->i!=j && parts[j].unbound &&
                    parts[j].source_color==part.source_color,eachindex(parts))
                for (x,y,positive,value) in part.cells
                    observation=support_observation(("pixel",x,y,positive,part.query_color),value,phase)
                    independent=!unbound_peer && (!joint || (x,y) ∉ p.overlap)
                    claim!(observation.variable,trial.key,trial.version,
                        conflict || !independent ? nothing : observation.predicted_value)
                end
                for (x,y) in get(part,:missing,())
                    claim!(support_variable(x,y,part.query_color,phase),trial.key,trial.version,nothing)
                end
            end
        elseif hasproperty(p,:ports)
            for (index,port) in pairs(p.ports)
                scope=slot_variable(p.ports,index,phase)
                isnothing(scope) || claim!(scope,trial.key,trial.version,port.expected)
            end
        end
    end
    for m in measurements, a in m.alternatives
        value=get(a,:applicable,proven)==proven ? a.value : nothing
        claim!(("reading",m.instance,m.input,-1),a.definition,m.id,value)
    end
    comparisons=NamedTuple[]
    for (scope,rows) in sort!(collect(groups);by=x->repr(first(x)))
        options=[(;definition=first(id),version=last(id),value=rows[id]) for id in sort!(collect(keys(rows)))]
        known=Any[o.value for o in options if !isnothing(o.value)]
        push!(comparisons,(;scope,options,separation=endpoint_separation(known),unknown=length(options)-length(known)))
    end
    return comparisons
end

transition_separation(trials) = maximum((r.separation for r in endpoint_comparisons(trials));init=0)

# Model counts can change at every comparison. Keep the key ordered, including
# repeated definitions, without specializing hashing and lookup on that count.
endpoint_offer_identity(predicate,models)=(predicate,String[p.definition for p in models])

include("EndpointRepetition.jl")
include("EndpointProjection.jl")

function transition_experiments(agenda,obs,decision,context;service=nothing,before_ref=nothing,projections=nothing)
    memory=agenda.transitions
    actions=get(memory.actions,obs.levels_completed,Set{PublicActionKey}())
    view=EndpointView(last(obs.frames),decision.groups)
    ranked=Dict(action_key(row.action)=>row for row in decision.ranked)
    candidates=unique([sort!(collect(actions));[action_key(row.action) for row in decision.ranked]])
    pending=Dict{Tuple,Vector{NamedTuple}}()
    if !isnothing(service)
        for row in values(service.pending)
            row.source==:endpoint && hasproperty(row,:observation) || continue
            key=(action_key(row.action),row.observation.variable)
            push!(get!(Vector{NamedTuple},pending,key),row.observation)
        end
    end
    offers=NamedTuple[]
    history=endpoint_history(agenda,context;before_ref)
    condition_views=Dict{Pixel,NamedTuple}()
    profiles=IdDict{MotionShape,NamedTuple}()
    support_inputs=IdDict{Any,NamedTuple}()
    for key in candidates
        first(key) in obs.available_actions || continue
        observed_failure(agenda,context,key,agenda.previous) && continue
        action=concrete_action(key)
        trials=transition_trials(memory,obs,action,view,context;history,condition_views,before_ref,profiles,support_inputs)
        item=get(ranked,key,nothing)
        measurements=isnothing(item) ? () : get(item,:meter_predictions,())
        comparisons=endpoint_comparisons(trials,measurements)
        unresolved=any(m->hasproperty(m,:obligations) && !isempty(m.obligations.indistinguishable),measurements)
        repetitions=action_key(obs.action)==key ? endpoint_repetitions(memory,trials,before_ref) : Dict{Tuple,NamedTuple}()
        contrasting=Set(t.key for t in trials if t.contrast)
        support_checks=Set((p.definition,p.version) for c in comparisons if first(c.scope)=="support" && c.separation>0
            for p in c.options if !isnothing(p.value))
        reading_index=isempty(measurements) ? nothing : endpoint_reading_index(measurements,before_ref,action)
        requests=NamedTuple[]
        other=NamedTuple[]
        supports=Set(c.scope for c in comparisons if first(c.scope)=="support")
        for comparison in comparisons
            reading=first(comparison.scope)=="reading" &&
                all(p->isnothing(p.value) || haskey(reading_index.by_version,p.version),comparison.options)
            if first(comparison.scope) ∉ ("edge","slot","pixel_color","support") && !reading
                push!(other,comparison)
                continue
            end
            known=[p for p in comparison.options if !isnothing(p.value)]
            isempty(known) && continue
            identities=Set{Tuple{Any,Vector{String}}}()
            function offer_observation(models,predicate,separation,declared)
                identity=endpoint_offer_identity(predicate,models)
                identity in identities && return
                push!(identities,identity)
                obligation=(;endpoint_variable=comparison.scope,predicate,models,context)
                push!(requests,(;obligation,reading,definitions=last(identity),separation,declared))
            end
            support=first(comparison.scope)=="support"
            needs_check=any(p->p.definition in contrasting && (!support || (p.definition,p.version) ∉ support_checks),known)
            if comparison.separation>0 || needs_check || !isnothing(repetition_offer(repetitions,known,comparison.scope))
                predicate=comparison.separation>0 ? :distinguish : :check_prediction
                offer_observation(known,predicate,comparison.separation,comparison)
                # One scoped check serves each remaining contrast. Complete
                # port feedback still reads every original window of the trial.
                support && union!(support_checks,((p.definition,p.version) for p in known))
            end
            history_rows=get(pending,(key,comparison.scope),())
            isempty(history_rows) && continue
            # Equal predicate and requested definition set select exactly
            # the same ordered subsequence of this comparison, including
            # repeated versions. Filter before materializing that slice.
            selected=Set{Tuple{Any,Set{String}}}((pred,Set(defs)) for (pred,defs) in identities)
            for previous in history_rows
                ids=Set(p.definition for p in previous.predictions)
                fingerprint=(previous.predicate,ids)
                fingerprint in selected && continue
                push!(selected,fingerprint)
                models=[p for p in known if p.definition in ids]
                Set(p.definition for p in models)==ids || continue
                separation=endpoint_separation([p.value for p in models])
                previous.predicate==:distinguish && separation==0 && continue
                declared=(;comparison.scope,options=models,separation,unknown=0)
                offer_observation(models,previous.predicate,separation,declared)
            end
        end
        offered=!isempty(requests)
        build_endpoint_offers!(offers,requests,memory,trials,measurements,context,before_ref,action,
                               supports,repetitions,projections;reading_index)
        separation=maximum((r.separation for r in other);init=0)
        other_contrast=any(t->t.contrast && t.expected.kind ∉ (:edge_displacement,:slot_transfer) &&
            !hasproperty(t,:support_relation),trials)
        separation>0 || other_contrast || unresolved || (!offered && !isempty(contrasting)) || continue
        offered || (other=comparisons; separation=maximum((r.separation for r in other);init=0))
        reads=unique([ref for t in Iterators.flatten((trials,measurements)) for ref in t.reads])
        push!(offers,(;action,intent=:test_endpoint_transform,tests=NamedTuple[],separation,comparisons=other,
            reads,obligation=nothing,transitions=trials,measurements))
    end
    return offers
end

function transition_experiment(agenda,obs,decision,context)
    offers=transition_experiments(agenda,obs,decision,context)
    return isempty(offers) ? nothing : offers[argmax([r.separation for r in offers])]
end

function endpoint_domain_definition(key,candidate)
    return (;key,rule_type=string(nameof(typeof(candidate.rule))),rule=parse_json(JSON.json(candidate.rule)),
        guard=parse_json(JSON.json(candidate.numeric_guard)),phase=candidate.phase,restricted=candidate.restricted,
        excluded=sort!(collect(candidate.contradicted_contexts)))
end

function endpoint_slot(trial,port)
    first(port.operand)=="slot" && hasproperty(trial,:slots) || return nothing
    return trial.slots[port.operand[2]]
end

function endpoint_port_qualified(trial,port)
    port.independent && !isnothing(port.expected) || return false
    hasproperty(trial,:slot_program) && return false
    slot=endpoint_slot(trial,port)
    evidence=isnothing(slot) ? nothing : slot.evidence
    return isnothing(evidence) ? trial.supported_here : evidence.status==:supported
end

function endpoint_port_prediction(trial,p,w,i)
    kind=first(p.operand)
    if kind=="edge"
        variable=edge_variable(p.operand[2],p.operand[4],trial.edge,i)
        return (;variable,predicted_value=p.operand[3][trial.edge])
    elseif kind=="slot"
        variable=slot_variable(trial.expected.ports,p.operand[2],i)
        isnothing(variable) || return (;variable,predicted_value=p.expected)
    elseif kind=="pixel" && p.operand[4]==1 && w!=:recovery &&
            hasproperty(trial,:support_relation) && !isnothing(p.expected)
        return (;variable=pixel_variable(p.operand[2],p.operand[3],i),predicted_value=p.expected)
    end
    nothing
end

function endpoint_query_ref(trial,p,before_ref,action,context,w,i)
    obligation=(trial.key,p.operand,p.expected)
    binding=(trial.signature,p.operand)
    frozen_query_ref(trial.version,obligation,binding,before_ref,action,context,w,i)
end

function freeze_endpoint_trial(memory,trial,context,before_ref,action)
    candidate=transition_candidate(memory,trial)
    domain = if owns_endpoint_condition(candidate.rule) || candidate.rule isa SlotTransfer
        definition=endpoint_domain_definition(trial.key,candidate)
        rebound=if !isnothing(trial.transfer)
            source=trial.transfer.source
            if haskey(memory.derivations,trial.key)
                get(trial.transfer,:source_domain,nothing)
            else
                endpoint_rebound_source(memory,source,trial.transfer.source_level)
            end
        end
        (;domain_ref=semantic_hash(definition),domain_definition=definition,rebound)
    else
        (;)
    end
    phase=candidate.phase==0 ? -1 : candidate.phase-1
    window=candidate.phase==0 ? :final : :indexed
    function bind(p,w,i)
        query_ref=endpoint_query_ref(trial,p,before_ref,action,context,w,i)
        row=(;p...,window=w,phase=i,query_ref,definition_version=trial.version,semantic_digest=trial.key,context,before_ref)
        prediction=endpoint_port_prediction(trial,p,w,i)
        isnothing(prediction) || (row=merge(row,prediction))
        slot=endpoint_slot(trial,p)
        if !isnothing(slot)
            scope_ref=semantic_hash([trial.key,trial.signature,context,action,p.operand,slot.box,slot.expected,string(w),i])
            proof=(;slot...,scope_ref,qualified=endpoint_port_qualified(trial,p))
            row=merge(row,(slot=proof,))
        end
        return isempty(domain) ? row : merge(row,(domain_ref=domain.domain_ref,))
    end
    declarations=[bind(p,window,phase) for p in endpoint_ports(candidate.rule,trial.expected)]
    recovery=[bind(p,:recovery,-1) for p in get(trial.expected,:recovery,())]
    frozen=merge(trial,(;query_refs=[declarations;recovery]),domain)
    isempty(get(trial,:residual_origins,())) && return frozen
    contracts=NamedTuple[]
    for id in trial.residual_origins
        p=memory.residual_problems[id]
        coords=Set(p.points)
        queries=String[]
        for q in declarations
            string(q.window)==p.window && q.phase==p.phase && q.independent && q.expected==p.new || continue
            op=first(q.operand)=="part" ? q.operand[3] : q.operand
            first(op)=="pixel" && op[4]==1 && (op[2],op[3]) in coords && push!(queries,q.query_ref)
        end
        length(queries)==length(coords) && !isnothing(before_ref) || continue
        push!(contracts,(;problem=id,event=p.event,source_before=p.before_ref,p.points,p.old,p.new,queries,
            candidate=trial.key,version=trial.version,definition=trial.residual_definition,before_ref,context,trial.signature))
    end
    return merge(frozen,(;residual_contracts=contracts))
end

function endpoint_rebound_source(memory,source,level)
    definition=endpoint_domain_definition(source,memory.candidates[source])
    return (;source,domain_ref=semantic_hash(definition),definition,level)
end

function settle_endpoint_slots!(candidate,trial,queries,before_ref,event,context,action)
    isnothing(candidate.slot_evidence) && return ()
    scope=(trial.signature,context,action_key(action))
    results=NamedTuple[]
    for q in queries
        hasproperty(q,:slot) || continue
        port=(q.operand[2],q.slot.source)
        observed=get(candidate.slot_evidence,scope,nothing)
        previous=isnothing(observed) ? nothing : get(observed,port,nothing)
        outcome=if q.applicability==:applicable && q.observable && q.independent
            q.agreement==:established ? :supported : q.agreement==:refuted ? :refuted : :unknown
        else
            :unknown
        end
        expected=if outcome==:refuted
            :withdrawn
        elseif outcome==:supported && isnothing(q.slot.evidence)
            :supported
        end
        repeated=!isnothing(expected) && !isnothing(previous) &&
            previous==(;status=expected,before_ref,event,q.query_ref)
        isequal(previous,q.slot.evidence) || repeated || error("Slot proof changed before receipt settlement")
        current=previous
        if !isnothing(expected) && (isnothing(previous) || previous.status!=:withdrawn)
            current=(;status=expected,before_ref,event,q.query_ref)
            get!(Dict{Tuple{Int,Int},NamedTuple},candidate.slot_evidence,scope)[port]=current
        end
        push!(results,(;q.query_ref,q.slot.scope_ref,outcome,
            previous=isnothing(q.slot.evidence) ? :unknown : q.slot.evidence.status,
            current=isnothing(current) ? :unknown : current.status))
    end
    return results
end

function settle_residual_ports!(memory,trial,queries,before_ref,event,context)
    rows=NamedTuple[]
    isempty(get(trial,:residual_contracts,())) && return rows
    by_ref=Dict(q.query_ref=>q for q in queries)
    for frozen in trial.residual_contracts
        p=memory.residual_problems[frozen.problem]
        p.event==event && continue  # Source-fit and recovery never become an independent observation.
        frozen.before_ref==before_ref && frozen.context==context && p.event in trial.reads &&
            p.before_ref in trial.reads && frozen.problem in memory.residual_claims[trial.key] ||
            error("Residual query lost its frozen public source")
        answers=[get(by_ref,ref,nothing) for ref in frozen.queries]
        determined(q)=!isnothing(q) && q.observable && q.independent && q.applicability==:applicable
        status=if any(q->determined(q) && q.agreement==:refuted,answers)
            :refuted
        elseif !isempty(answers) && all(q->determined(q) && q.agreement==:established,answers)
            :supported
        else
            :unknown
        end
        ledger=get!(Dict{String,Symbol},memory.residual_results,(trial.key,trial.signature,context,frozen.problem))
        get!(ledger,event,status)==status || error("A confirmed residual query changed on replay")
        push!(rows,merge(frozen,(;consumer_event=event,status)))
    end
    return rows
end

function bind_transition_trials(agenda,proposal,obs,action,groups;context=relation_context(obs),before_ref=nothing,required_endpoint=false)
    !required_endpoint && !isnothing(proposal) && proposal.intent == :test_rebound_omission &&
        !hasproperty(proposal,:transitions) && return proposal
    if !required_endpoint && !isnothing(proposal) && hasproperty(proposal,:transitions)
        trials=proposal.transitions
        if !isnothing(before_ref) && any(t->hasproperty(get(t,:support_relation,nothing),:row_image),trials)
            view=EndpointView(last(obs.frames),groups)
            binding=transition_binding(action,groups)
            for trial in trials
                proof=get(trial,:support_relation,nothing)
                hasproperty(proof,:row_image) || continue
                isnothing(binding) && error("A selected pixel experiment lost its action binding")
                candidate=transition_candidate(agenda.transitions,trial)
                input=support_image_input(candidate.rule,view,binding.origin,proof,before_ref)
                expected=endpoint_expectation(candidate.rule,input,view,binding.origin)
                if candidate.phase>0
                    expected=merge(expected,(frame_index=candidate.phase-1,recovery=recovery_ports(candidate.rule,input,expected,view)))
                end
                semantic_hash(input)==trial.signature && expected==trial.expected ||
                    error("A selected pixel experiment changed between its proposal and its public before frame")
            end
        end
    else
        actions = get(agenda.transitions.actions,obs.levels_completed,nothing)
        already_seen=!isnothing(actions) && any(k->first(k)==action["id"],actions)
        required_endpoint || already_seen || any(k->first(k)==action["id"],keys(agenda.transitions.portable)) || return proposal
        trials = transition_trials(agenda.transitions,obs,action,EndpointView(last(obs.frames),groups),context;
            history=endpoint_history(agenda,context;before_ref),before_ref)
    end
    isempty(trials) && return proposal
    isnothing(proposal) && (proposal=(;action,intent=:apply_endpoint_transform,tests=NamedTuple[],reads=String[],obligation=nothing))
    reads = unique([proposal.reads;reduce(vcat,(t.reads for t in trials))])
    bound = isnothing(before_ref) ? trials : [freeze_endpoint_trial(agenda.transitions,t,context,before_ref,action) for t in trials]
    return merge(proposal,(;reads,transitions=bound))
end

endpoint_context_signature(signature,context,version) = semantic_hash(["verified-endpoint-context",signature,context,version])

function restrict_transition!(candidate,event,signature,context)
    endpoint_scope_excluded(candidate,(signature,context)) && return
    candidate.supported = false
    delete!(candidate.checked,signature)
    if candidate.rule isa Union{EdgeTransform,SlotTransfer}
        delete!(candidate.checked,endpoint_context_signature(signature,context,candidate.version))
    else
        empty!(candidate.checked)
    end
    candidate.blocked[signature] = event
    push!(candidate.contradicted_contexts,(signature,context))
    if !candidate.restricted || candidate.rule isa Union{EdgeTransform,SlotTransfer} && event ∉ candidate.witnesses
        push!(candidate.witnesses,event)
    end
    candidate.restricted = true
end

function register_transition!(candidate,key,trigger,origin,input,output,context,refs,learned;created=false)
    signature = semantic_hash(input)
    updated = refine_endpoint(candidate.rule,input,output)
    if isnothing(updated)
        restrict_transition!(candidate,last(refs),signature,context)
        return :refuted
    end
    refined = updated !== candidate.rule
    if refined
        candidate.rule = updated
        candidate.version = endpoint_version(updated,key)
        append!(candidate.witnesses,refs)
        unique!(candidate.witnesses)
    end
    get!(candidate.observed,signature,last(refs))
    get!(candidate.confirmed_contexts,(signature,context),last(refs))
    if created || refined
        push!(learned,(;key,candidate.version,candidate.phase,trigger,origin,rule=candidate.rule,reads=copy(candidate.witnesses)))
    end
    return :compatible
end

function observe_transitions!(memory,prev,next,event,before_ref,proposal,groups,after_groups;
        context=relation_context(prev),after_regions=nothing,partitions=nothing,pattern=nothing,residuals=(),history=EMPTY_ENDPOINT_HISTORY,
        endpoint_view=nothing,slot_work=SLOT_PROGRAM_WORK)
    history=endpoint_input_history(next.action,history)
    trials = isnothing(proposal) ? () : get(proposal,:transitions,())
    checks,learned,witnessed = NamedTuple[],NamedTuple[],String[]
    left,right = last(prev.frames),last(next.frames)
    boundary = receipt_query_boundary(prev,next)
    changed = left != right
    before = EndpointView(left,isnothing(groups) ? public_components(left) : groups)
    binding = transition_binding(next.action,before.groups)
    _,x,y=action_key(next.action)
    origin=isnothing(binding) ? (x,y) : binding.origin
    scene = Ref{Any}(nothing)
    function condition_before()
        isnothing(scene[]) && (scene[]=transition_condition_observation(before,origin,history))
        return scene[]
    end
    function label!(candidate,trial,status,queries;applicability=:applicable,reason=:observed)
        owns_endpoint_condition(candidate.rule) || return
        ports=condition_endpoint_ports(status,filter(q->get(q,:window,nothing)!=:recovery,queries))
        outcome=condition_outcome(status,ports;applicability,reason)
        refs=(q.query_ref for q in ports if hasproperty(q,:query_ref))
        support_confirmation=if hasproperty(trial,:support_relation) && outcome.truth==:supported &&
                length(ports)==trial.expected.known==trial.expected.total && !isempty(ports) &&
                all(q->q.observable && q.independent && q.agreement==:established && hasproperty(q,:variable),ports) &&
                all(r->r.event!=event,trial.support_relation.reads)
            (;trial.signature,expression=semantic_hash(trial.support_relation),queries=sort!([q.query_ref for q in ports]))
        end
        record_transition_condition!(memory,trial.key,candidate,condition_before(),outcome,context,(before_ref,event);
            ticket=trial.version,queries=refs,support_confirmation,input_signature=trial.signature)
        return outcome
    end
    after = changed ? EndpointView(right,isnothing(after_groups) ? public_components(right) : after_groups) : before
    stages = Dict{Int,EndpointView}(0=>after)
    observed_variables=Dict{Tuple,Union{Nothing,Int}}()
    function stage_view(i)
        return get!(stages,i) do
            frame = next.frames[i]
            frame == left && return before
            frame == right && return after
            parts = isnothing(after_regions) ? public_components(frame) : after_regions.frames[i].groups
            EndpointView(frame,parts)
        end
    end
    function declared_rows(trial,candidate)
        queries=get(trial,:query_refs,())
        all(q->q.before_ref==before_ref && q.context==context,queries) || error("Endpoint queries belong to another public prefix")
        return queries
    end
    function missing_query(q,why)
        row=merge(q,(raw_value=nothing,raw_effect=nothing,observable=false,observation_reason=why,
            applicability=:unknown,agreement=:unresolved,status=:unresolved,event,independent=false,joint_status=:unresolved))
        return hasproperty(q,:variable) ? merge(row,(observed_value=nothing,)) : row
    end
    function endpoint_window(trial,window,phase)
        access=query_window(boundary,window,phase)
        if access.readable && (hasproperty(trial,:support_relation) || !isempty(get(trial,:residual_contracts,()))) &&
                any(!=(boundary.before_size),@view(boundary.sizes[1:access.index+1]))
            return merge(access,(readable=false,reason=:changed_global_extent))
        end
        return access
    end
    if boundary.reason!=:continuous || isnothing(binding)
        for trial in trials
            candidate=transition_candidate(memory,trial)
            if candidate.rule isa Union{EdgeTransform,SupportTransform,JointSupportTransform}
                candidate=transition_candidate(memory,trial;confirmed=true)
            end
            queries=[missing_query(q,isnothing(binding) ? :unbound_action_role : query_window(boundary,q.window,q.phase).reason)
                for q in declared_rows(trial,candidate)]
            label!(candidate,trial,:unresolved,queries;applicability=:unknown,
                reason=isnothing(binding) ? :unbound_action_role : boundary.reason)
            settled=(;trial.key,trial.version,candidate.phase,status=:unresolved,query_status=:unresolved,actual=nothing,queries,
                residual_checks=settle_residual_ports!(memory,trial,queries,before_ref,event,context))
            if candidate.rule isa SlotTransfer
                settled=merge(settled,(slot_checks=settle_endpoint_slots!(candidate,trial,queries,before_ref,event,context,next.action),))
            end
            push!(checks,settled)
        end
        return (;checks,learned,witnessed)
    end
    trigger = (prev.levels_completed,next.action["id"],binding.profile)
    if !isnothing(partitions) || next.action["id"]==6 && !isnothing(after_regions)
        after_regions.event==event || error("Partition evidence belongs to another receipt")
        roles=isnothing(partitions) ? clicked_partition_roles(prev,next,after_regions,before_ref) : partitions
        isempty(roles) || sync_support_language!(memory,roles)
    end
    if !changed
        # A single aligned hold can be read by an output relation as well as
        # by the condition fitter. Multi-frame receipts retain each phase.
        if length(next.frames)==1
            queue_supports!(memory,before,after,trigger,0,binding.origin,event,before_ref,context;
                condition_before=condition_before(),edits=UInt8[])
            isempty(trials) && return (;checks,learned,witnessed)
        end
    end
    measured = Set{String}()
    refinements = NamedTuple[]
    for trial in trials
        candidate = transition_candidate(memory,trial;confirmed=true)
        phase = candidate.phase
        scoped=get(trial,:numeric_applicability,proven)==proven
        frozen_queries=declared_rows(trial,candidate)
        candidate.rule isa JointSupportTransform &&
            record_joint_assignment!(memory,trial.key,phase,before_ref,event,trial.expected)
        if isempty(frozen_queries)
            label!(candidate,trial,:unresolved,();applicability=:unknown,reason=:missing_frozen_queries)
            push!(measured,trial.key)
            push!(checks,(;trial.key,trial.version,phase,status=:unresolved,query_status=:unresolved,
                actual=nothing,queries=NamedTuple[],reason=:missing_frozen_queries,
                residual_checks=settle_residual_ports!(memory,trial,(),before_ref,event,context)))
            continue
        end
        window=phase==0 ? :final : :indexed
        access=endpoint_window(trial,window,phase-1)
        response=access.readable ? stage_view(phase) : nothing
        result=if isnothing(response)
            (;status=:unresolved,actual=nothing,queries=())
        elseif candidate.rule isa Union{EdgeTransform,SlotTransfer}
            observe(variable)=get!(() -> read_endpoint_variable(variable,before,response),observed_variables,variable)
            endpoint_agreement(candidate.rule,trial.expected,before,response;phase=phase-1,observe)
        elseif candidate.rule isa SupportTransform && hasproperty(trial,:support_relation)
            endpoint_agreement(candidate.rule,trial.expected,before,response;phase=phase-1,typed_pixels=true)
        else
            endpoint_agreement(candidate.rule,trial.expected,before,response)
        end
        joint_applicable=get(trial,:joint_applicable,true)
        joint_status=joint_applicable ? result.status : :inapplicable
        results=Dict(r.operand=>r for r in result.queries)
        queries=NamedTuple[]
        for q in frozen_queries
            access=endpoint_window(trial,q.window,q.phase)
            if !access.readable
                push!(queries,missing_query(q,access.reason))
                continue
            end
            r=q.window==:recovery ? read_recovery_port(q,after) : get(results,q.operand,nothing)
            if isnothing(r)
                push!(queries,missing_query(q,:unobserved_port))
            else
                if hasproperty(q,:variable) && get(r,:variable,nothing)!=q.variable
                    error("Endpoint receipt changed the variable declared before dispatch")
                end
                qualified=scoped && (r.independent || joint_status==:established && q.window!=:recovery)
                push!(queries,merge(q,r,(;event,applicability=!scoped || isnothing(q.expected) ? :unknown : :applicable,
                    joint_status,independent=r.independent,agreement=qualified ? r.status : :unresolved)))
            end
        end
        slot_checks=settle_endpoint_slots!(candidate,trial,queries,before_ref,event,context,next.action)
        status=scoped && joint_applicable ? result.status : :unresolved
        edge_output=nothing
        if candidate.rule isa EdgeTransform && status in (:established,:refuted)
            input=offset_box(trial.expected.source,.-binding.origin)
            coordinate=only(result.queries).observed_value
            axis=isodd(candidate.rule.edge) ? 1 : 2
            edge_output=Base.setindex(input,coordinate-binding.origin[axis],candidate.rule.edge)
            remember_endpoint!(memory,candidate.rule,trigger,phase,input,edge_output,context,[before_ref,event],condition_before())
        end
        if status == :refuted
            restrict_transition!(candidate,event,trial.signature,context)
        elseif candidate.rule isa Union{SupportTransform,JointSupportTransform} && status==:established
            get!(candidate.observed,trial.signature,event)
            get!(candidate.confirmed_contexts,(trial.signature,context),event)
        elseif !isnothing(response) && (status == :established || candidate.rule isa SlotTransfer && joint_applicable)
            # Unchanged displays also constrain a permutation. Check even the
            # slots whose individual colors could not be forecast at dispatch.
            input = endpoint_input(candidate.rule,before,binding.origin)
            output = candidate.rule isa EdgeTransform ? edge_output : endpoint_input(candidate.rule,response,binding.origin)
            if isnothing(output) || candidate.rule isa SlotTransfer && (any(isnothing,input) || any(isnothing,output))
                status = :unresolved
            else
                fit = register_transition!(candidate,trial.key,trigger,binding.origin,input,output,
                    context,[before_ref,event],learned)
                fit == :refuted && (status = :refuted)
            end
        end
        status in (:established,:refuted) && push!(candidate.checked,trial.signature)
        if status == :established
            if candidate.rule isa Union{EdgeTransform,SlotTransfer}
                if !candidate.supported && any(q->q.applicability==:applicable &&
                        q.agreement==:established && q.independent && q.window!=:recovery,queries)
                    union!(candidate.witnesses,[before_ref,event])
                end
                candidate.confirmed_contexts[(trial.signature,context)]=event
                push!(candidate.checked,endpoint_context_signature(trial.signature,context,candidate.version))
            end
            candidate.supported=true
        end
        observed_reason=isnothing(response) ? access.reason : :observed
        condition_evidence=label!(candidate,trial,status,queries;applicability=scoped && joint_applicable ? :applicable : :unknown,
            reason=observed_reason)
        independent_refutation=status==:inconsistent && !isnothing(condition_evidence) && condition_evidence.truth==:refuted
        if independent_refutation
            restrict_transition!(candidate,event,trial.signature,context)
            push!(candidate.checked,trial.signature)
        end
        push!(measured,trial.key)
        settled=(;trial.key,trial.version,phase,status,result.actual,query_status=scoped ? joint_status : :unresolved,queries,
            residual_checks=settle_residual_ports!(memory,trial,queries,before_ref,event,context))
        candidate.rule isa SlotTransfer && (settled=merge(settled,(;slot_checks)))
        if (status==:refuted || independent_refutation) && hasproperty(trial,:domain_definition)
            rejected=[q.query_ref for q in queries if q.applicability==:applicable && q.agreement==:refuted &&
                q.independent && q.observable && q.window!=:recovery]
            replacement=endpoint_domain_definition(trial.key,candidate)
            replacement_ref=semantic_hash(replacement)
            if !isempty(rejected) && replacement_ref!=trial.domain_ref && (trial.signature,context) in candidate.contradicted_contexts
                revision=(;kind="endpoint_domain",event_ref=event,domain_continuous=true,parent_meaning=trial.domain_definition,
                    parent_semantics=trial.domain_ref,withdrawn=trial.domain_ref,replacement_meaning=replacement,
                    replacement_semantics=replacement_ref,replacement=replacement_ref,refuted_queries=rejected,
                    signature=trial.signature,context,withdrawn_ticket=trial.version)
                settled=merge(settled,(;revision))
                if candidate.rule isa SupportTransform && hasproperty(trial,:support_relation)
                    proof=trial.support_relation
                    frozen_pixels=sort!([q.query_ref for q in queries if q.query_ref in rejected && hasproperty(q,:variable)])
                    if !isempty(frozen_pixels)
                        seeds=hasproperty(proof,:refinement) ? proof.reads : proof.reads[1:2]
                        refinement=(;event,trial.key,trial.version,trial.domain_ref,trial.signature,
                            expression=semantic_hash(proof),queries=frozen_pixels)
                        push!(refinements,(;phase,rule=candidate.rule,events=[getproperty.(seeds,:event);event],refinement))
                    end
                end
            end
        end
        push!(checks,settled)
    end
    slot_layers=NamedTuple[]
    endpoint_edits = if !isnothing(pattern)
        pattern.event==event && pattern.before==before_ref || error("Endpoint evidence changed its public source")
        receipt_endpoint_edits(pattern,endpoint_view)
    end
    for phase in 0:(length(next.frames)>1 ? length(next.frames) : 0)
        target = stage_view(phase)
        edits = isnothing(endpoint_edits) ? nothing : endpoint_edits[phase==0 ? length(endpoint_edits) : phase]
        aligned = isnothing(endpoint_edits) ? size(before.frame)==size(target.frame) : !isnothing(edits)
        queue_supports!(memory,before,target,trigger,phase,binding.origin,event,before_ref,context;
            residuals=filter(r->phase==0 ? r.window=="final" : r.window=="indexed" && r.phase==phase-1,residuals),
            condition_before=condition_before(),edits,aligned)
        aligned && target.frame!=left || continue
        push!(get!(Set{PublicActionKey},memory.actions,prev.levels_completed),action_key(next.action))
        for example in endpoint_examples(before,target,binding.origin;slot_work)
            if hasproperty(example,:layer)
                source=(;trigger,phase,origin=binding.origin,context,event,before_ref)
                push!(slot_layers,record_slot_layer!(memory,example,source))
            end
            key = example.rule isa EdgeExpression ? numeric_endpoint_key(trigger,phase,example.rule,()) :
                endpoint_example_key(trigger,phase,example.identity)
            if key in measured
                memory.candidates[key].supported && push!(witnessed,key)
                continue
            end
            snapshot=example.rule isa EdgeTransform ? condition_before() : nothing
            rows = remember_endpoint!(memory,example.rule,trigger,phase,example.input,example.output,
                context,[before_ref,event],snapshot)
            created = !haskey(memory.candidates,key)
            candidate = get!(memory.candidates,key) do
                index_transition!(memory,trigger,key)
                push!(get!(Set{PublicActionKey},memory.actions,prev.levels_completed),action_key(next.action))
                TransitionCandidate(example.rule,TransitionCondition(),phase,key,[before_ref,event],Dict(),Dict(),Dict(),Set(),false,Set(),false)
            end
            created && replay_endpoint!(memory,key,candidate,rows,event)
            fit = register_transition!(candidate,key,trigger,binding.origin,example.input,example.output,
                context,[before_ref,event],learned;created)
            fit == :compatible && push!(witnessed,key)
            if example.rule isa EdgeTransform
                output=endpoint_expectation(candidate.rule,example.input,before,binding.origin)
                if !isnothing(output)
                    outcome=endpoint_agreement(candidate.rule,output,before,target;phase=phase-1)
                    label!(candidate,(;key,candidate.version,signature=semantic_hash(example.input)),outcome.status,outcome.queries)
                end
            end
        end
    end
    for parent in refinements
        queue_support_refinement!(memory,trigger,parent.phase,event,parent)
    end
    isempty(slot_layers) || return (;checks,learned,witnessed,slot_search=slot_layers)
    return (;checks,learned,witnessed)
end

