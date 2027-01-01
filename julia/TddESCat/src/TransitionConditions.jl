const RectangleFact = Tuple{EndpointBox,UInt8}

# Older cognitive graphs still describe this type in their type table. The
# recorded-graph diagnostic can discard the aggregates when importing them.
mutable struct OutcomeIncidence
    common::Set{RectangleFact}
    seen::Set{RectangleFact}
    examples::Dict{String,String}
    reads::Vector{String}
end

mutable struct TransitionCondition
    rows::Union{Nothing,Dict{String,NamedTuple}}
    construction::Union{Nothing,NamedTuple}
    queued::Bool
end
TransitionCondition() = TransitionCondition(nothing,nothing,false)

function rectangle_observation(view,origin)
    bounds = (0,0,size(view.frame,2)-1,size(view.frame,1)-1)
    facts = Set((offset_box(box,.-origin),color) for (box,color) in view.rectangles)
    return (;facts,domain=offset_box(bounds,.-origin))
end

const ENDPOINT_HISTORY_VERSION = 1
const EMPTY_ENDPOINT_HISTORY = (actions=(),reads=())

# Coverage remembers what led to an isolated command. Its endpoint
# condition, like the sample's preceding link, starts at that command.
endpoint_input_history(action,history) = guard_command(action["id"]) ? history : EMPTY_ENDPOINT_HISTORY

endpoint_receipt_keys(history) = get(history,:receipt_keys,())
endpoint_history_binding(history) = (history.actions,endpoint_receipt_keys(history))
endpoint_receipt_reads(history) = history.reads[end-length(endpoint_receipt_keys(history))+1:end]

function endpoint_history_from(agenda,indices,receipt_width=0)
    history=(actions=Tuple(agenda.samples[i].effects.action["id"] for i in indices),
        reads=Tuple(relation_ref(agenda.samples[i]) for i in indices))
    (iszero(receipt_width) || isempty(indices)) && return history
    receipt_indices=indices[max(1,length(indices)-receipt_width+1):end]
    receipt_keys=Tuple((action_key(agenda.samples[i].effects.action),agenda.samples[i].receipt) for i in receipt_indices)
    return merge(history,(;receipt_keys))
end

function endpoint_history(agenda,context;before_ref=nothing)
    !hasproperty(agenda,:previous) && return EMPTY_ENDPOINT_HISTORY
    previous=agenda.previous
    previous==0 && return EMPTY_ENDPOINT_HISTORY
    row=agenda.samples[previous]
    row.next_context==context && (isnothing(before_ref) || relation_ref(row)==before_ref) ||
        return EMPTY_ENDPOINT_HISTORY
    width=maximum((scope.width for scope in values(agenda.history_scopes));init=1)
    indices=frontier_prior(agenda,previous,width)
    scope=history_scope(agenda,context)
    return endpoint_history_from(agenda,indices,scope.receipts ? scope.width : 0)
end

include("EndpointContactDimensions.jl")

function transition_condition_observation(view,origin,history=EMPTY_ENDPOINT_HISTORY)
    objects=Dict{Tuple{Pixel,String,EndpointBox},Set{UInt8}}()
    contacts=Dict{Tuple{Pixel,String,EndpointBox},Dict{Tuple{Pixel,UInt8},Int}}()
    colors=Dict{UInt8,Int}()
    members=Dict{String,Int}()
    for group in view.groups
        color=first(group)[3]
        at=anchor(group) .- origin
        template=semantic_hash(shape_template(group))
        x,u=extrema(first,group)
        y,v=extrema(c->c[2],group)
        box=offset_box((x,y,u,v),.-origin)
        neighbors=Set{UInt8}()
        counts=Dict{Tuple{Pixel,UInt8},Int}()
        for (xx,yy,_) in group, (dx,dy) in FOUR_NEIGHBORS
            a,b=xx+dx+1,yy+dy+1
            checkbounds(Bool,view.frame,b,a) || continue
            ink=view.frame[b,a]
            ink==color && continue
            push!(neighbors,ink)
            edge=((dx,dy),ink)
            counts[edge]=get(counts,edge,0)+1
        end
        objects[(at,template,box)]=neighbors
        contacts[(at,template,box)]=counts
        colors[color]=get(colors,color,0)+1
        members[template]=get(members,template,0)+1
    end
    return merge(rectangle_observation(view,origin),(;objects,contacts,colors,members,history,extent=size(view.frame)))
end

# A signed literal is used by the common minimum-conjunction frontier. Its
# descriptor is plain data so it can be replayed by a receipt verifier.
struct TransitionConditionLiteral <: MotionPredicate
    atom::Tuple
    required::Bool
end
predicate_record(p::TransitionConditionLiteral) = (;p.atom,p.required)

function condition_value(atom,observation)
    kind=first(atom)
    domain=observation.domain
    if kind=="rectangle"
        _,box,ink=atom
        inside_box(domain,box[1],box[2]) && inside_box(domain,box[3],box[4]) || return unknown_truth
        return (box,ink) in observation.facts ? proven : disproven
    elseif kind=="contact_count_at_least"
        _,at,form,box,shift,ink,minimum=atom
        shift in FOUR_NEIGHBORS && positive_integer(minimum) || error("Bad oriented count")
        n=endpoint_contact_count(observation,(at,form,box),shift,ink)
        return isnothing(n) ? unknown_truth : n>=minimum ? proven : disproven
    elseif kind in ("object","adjacent_color")
        _,at,form,box=atom
        inside_box(domain,box[1],box[2]) && inside_box(domain,box[3],box[4]) || return unknown_truth
        neighbors=get(observation.objects,(at,form,box),nothing)
        kind=="object" && return isnothing(neighbors) ? disproven : proven
        isnothing(neighbors) && return unknown_truth
        return last(atom) in neighbors ? proven : disproven
    elseif kind in ("component_member","color_count","member_count")
        _,extent,key=atom
        observation.extent==extent || return unknown_truth
        counts=kind=="color_count" ? observation.colors : observation.members
        count=get(counts,key,0)
        valid=kind=="component_member" ? count>0 : count==last(atom)
        return valid ? proven : disproven
    elseif kind in ("public_action_suffix","public_receipt_suffix")
        prior=kind=="public_action_suffix" ? observation.history.actions : endpoint_receipt_keys(observation.history)
        suffix=last(atom)
        length(prior)>=length(suffix) || return unknown_truth
        return prior[end-length(suffix)+1:end]==suffix ? proven : disproven
    end
    error("Unknown transition condition fact $kind")
end

function condition_term(term,observation)
    value=condition_value(term.atom,observation)
    value==unknown_truth && return value
    return (value==proven)==term.required ? proven : disproven
end

function condition_conjunction(terms,observation)
    uncertain=false
    for term in terms
        truth=condition_term(term,observation)
        truth==disproven && return disproven
        uncertain |= truth==unknown_truth
    end
    return uncertain ? unknown_truth : proven
end

function transition_condition_pool(rows)
    atoms=Set{Tuple}()
    colors=Dict{Tuple,Set{UInt8}}()
    members=Dict{Tuple,Set{String}}()
    observations=[r.observation for r in rows]
    for o in observations
        union!(atoms,(("rectangle",box,color) for (box,color) in o.facts))
        rectangles=Set(box for (box,_) in o.facts)
        for ((at,form,box),neighbors) in o.objects
            # Solid components already have a corresponding rectangle fact.
            box in rectangles || push!(atoms,("object",at,form,box))
            union!(atoms,(("adjacent_color",at,form,box,ink) for ink in neighbors))
        end
        extent=o.extent
        union!(get!(Set{UInt8},colors,extent),keys(o.colors))
        union!(get!(Set{String},members,extent),keys(o.members))
        union!(atoms,(("component_member",extent,key) for key in keys(o.members)))
        actions=o.history.actions
        union!(atoms,(("public_action_suffix",actions[i:end]) for i in eachindex(actions)))
        receipts=endpoint_receipt_keys(o.history)
        union!(atoms,(("public_receipt_suffix",receipts[i:end]) for i in eachindex(receipts)))
    end
    for o in observations
        extent=o.extent
        union!(atoms,(("color_count",extent,key,get(o.colors,key,0)) for key in colors[extent]))
        union!(atoms,(("member_count",extent,key,get(o.members,key,0)) for key in members[extent]))
    end
    endpoint_contact_cuts!(atoms,rows)
    return MotionPredicate[TransitionConditionLiteral(atom,required) for atom in atoms for required in (true,false)]
end

function condition_endpoint_ports(status,queries)
    status==:inconsistent || return queries
    return filter(q->get(q,:independent,false) && get(q,:applicability,:applicable)==:applicable &&
        get(q,:window,nothing)!=:recovery,queries)
end

function condition_outcome(status,queries;applicability=:applicable,reason=:observed)
    observable=0
    observed=0
    reversed=0
    output_value=nothing
    for q in condition_endpoint_ports(status,queries)
        get(q,:observable,false) || continue
        observable+=1
        hasproperty(q,:observed_value) && (output_value=q.observed_value)
        get(q,:raw_effect,nothing) isa Bool || continue
        observed+=1
        reversed+=!q.raw_effect
    end
    truth=if applicability==:applicable
        status==:established && observed>0 && reversed==0 ? :supported :
            status in (:refuted,:inconsistent) && reversed>0 ? :refuted : :unknown
    else
        :unknown
    end
    return (;truth,applicability,observable=observable>0,observed,reversed,output_value,reason)
end

function observe_condition!(condition,observation,outcome,context,refs,definition,version,phase;ticket=version,queries=(),
        support_confirmation=nothing,input_signature=nothing)
    isnothing(condition.rows) && (condition.rows=Dict{String,NamedTuple}())
    source,event=refs
    row=(;observation,outcome,context,source,event,definition,version,ticket,
        window=iszero(phase) ? :final : :indexed,phase=phase-1,queries=Tuple(queries))
    isnothing(input_signature) || (row=merge(row,(;input_signature)))
    isnothing(support_confirmation) || (row=merge(row,(;support_confirmation)))
    if haskey(condition.rows,event)
        old=condition.rows[event]
        (old.source,old.context,old.definition,old.outcome.truth)==(source,context,definition,outcome.truth) ||
            error("A transition condition receipt changed its evidenced outcome")
        return false
    end
    condition.rows[event]=row
    return true
end

function mixed_condition_evidence(condition)
    isnothing(condition.rows) && return false
    rows=values(condition.rows)
    return any(r->r.outcome.truth==:supported,rows) && any(r->r.outcome.truth==:refuted,rows)
end

# This audit is local to one implementation of a conjunction. A failed
# deletion is not evidence that the variable is necessary for the effect.
function transition_deletions(terms,observation)
    literals=[condition_term(t,observation) for t in terms]
    (;truth=DirectionalConditions.conjunction(literals),literals,
      removed=DirectionalConditions.deletions(literals))
end

# Run on the *independently measured* effect, even for an uncalled guard.
# Legacy outcome.truth concerns the original forecast, not this effect.
function transition_implications(rows,measure;limit=nothing)
    isempty(rows) && throw(ArgumentError("Empty effect comparison"))
    atoms=sort!([t for t in transition_condition_pool(rows) if t.required];by=t->repr(t.atom))
    columns=[[condition_term(t,r.observation) for r in rows] for t in atoms]
    effects=[measure(r) for r in rows]
    discovery=DirectionalConditions.propose(columns,effects,[r.event for r in rows];limit)
    (;atoms,discovery)
end

function grade_transition_guard(terms,rows;deletion_audit=nothing)
    support,excluded,unresolved=String[],String[],String[]
    contexts=Set{String}()
    sole_falsifiers=BitSet()
    if !isnothing(deletion_audit)
        for row in rows
            deletion_audit[row.event]=transition_deletions(terms,row.observation)
        end
    end
    for row in rows
        truth=condition_conjunction(terms,row.observation)
        if row.outcome.truth==:refuted
            truth==disproven || return nothing
            falsifiers=findall(t->condition_term(t,row.observation)==disproven,terms)
            length(falsifiers)==1 && push!(sole_falsifiers,only(falsifiers))
            push!(excluded,row.event)
        elseif row.outcome.truth==:supported && truth==proven
            push!(support,row.event)
            push!(contexts,row.context)
        elseif row.outcome.truth==:unknown && row.outcome.applicability!=:inapplicable && truth!=disproven
            push!(unresolved,row.event)
        end
    end
    # A reinterpreted history may leave coverage intact while making one of
    # the former terms redundant. Reopen its subguards before granting use.
    (isempty(support) || length(sole_falsifiers)!=length(terms)) && return nothing
    foreach(sort!, (support,excluded,unresolved))
    return (;terms,support,excluded,unresolved,qualified=length(contexts)>=2 && isempty(unresolved))
end

function transition_distinction(terms,rows)
    negatives=[r for r in rows if r.outcome.truth==:refuted]
    clauses=[BitSet(i for (i,t) in pairs(terms) if condition_term(t,r.observation)==disproven)
        for r in negatives]
    return minimal_distinction_cover(clauses;sources=[r.event for r in negatives])
end

# Source events and public scenes are immutable. Reinterpretation can change
# history, definitions and applicability without adding a receipt.
transition_fit_inputs(rows)=[(;r.event,r.source,r.context,r.definition,r.version,r.window,r.phase,
    r.outcome,r.observation.history,signature=get(r,:input_signature,nothing)) for r in rows]

function factored_transition_guards(condition,work;clause_families=false)
    rows=sort!(collect(values(condition.rows));by=r->r.event)
    known=filter(r->r.outcome.truth!=:unknown,rows)
    negatives=filter(r->r.outcome.truth==:refuted,known)
    anchors=filter(r->r.outcome.truth==:supported,known)
    pool=sort!(unique(predicate_key,transition_condition_pool(known));by=predicate_key)
    proofs=NamedTuple[]
    for anchor in anchors
        terms=filter(term->condition_term(term,anchor.observation)==proven,pool)
        clauses=[BitSet(i for (i,term) in pairs(terms) if condition_term(term,row.observation)==disproven)
            for row in negatives]
        factors=factored_guard_subsets(clauses,length(terms);work)
        distinction=minimal_distinction_cover(clauses;sources=[r.event for r in negatives])
        proof=(;ref=anchor.event,literals=predicate_key.(terms),distinction)
        if isnothing(factors)
            clause_families || return nothing
            # The minimal hitting sets are unchanged by absorbing supersets.
            # Keep their clause representation until a live binding needs a guard.
            proof=merge(proof,(;negatives=[r.event for r in negatives],clauses=collect.(minimal_guard_clauses(clauses))))
        else
            proof=merge(proof,factors)
        end
        push!(proofs,(;proof,terms=predicate_record.(terms)))
    end
    return (;events=[r.event for r in rows],known=[r.event for r in known],inputs=transition_fit_inputs(rows),proofs,
        finished=Set(r.event for r in anchors))
end

function advance_transition_condition!(condition,work;effect=nothing)
    mixed_condition_evidence(condition) || return (;complete=true,visited=0)
    rows=sort!(collect(values(condition.rows));by=r->r.event)
    ids=[r.event for r in rows]
    graded_rows=filter(r->r.outcome.truth!=:unknown,rows)
    known=[r.event for r in graded_rows]
    negative=filter(r->r.outcome.truth==:refuted,graded_rows)
    previous=condition.construction
    inputs=transition_fit_inputs(rows)
    seeds=[r.event for r in graded_rows if r.outcome.truth==:supported]
    if isnothing(previous) || previous.events!=ids || !isequal(get(previous,:inputs,nothing),inputs)
        frontier=isnothing(previous) ? Dict{String,GuardFrontier}() : previous.frontiers
        solutions=isnothing(previous) ? Dict{String,NamedTuple}() : previous.solutions
        for (id,guard) in solutions
            current=grade_transition_guard(guard.terms,rows)
            isnothing(current) ? delete!(solutions,id) : (solutions[id]=current)
        end
        finished=Set{String}()
        next_seed=isnothing(previous) ? 1 : mod1(previous.next[1],length(seeds))
        previous=(events=ids,known,inputs,frontiers=frontier,solutions,finished,next=Int[next_seed],factored=NamedTuple[])
        condition.construction=previous
    end
    if length(previous.finished)==length(seeds)
        return (;complete=true,visited=0)
    end
    while seeds[previous.next[1]] in previous.finished
        previous.next[1]=mod1(previous.next[1]+1,length(seeds))
    end
    seed=seeds[previous.next[1]]
    previous.next[1]=mod1(previous.next[1]+1,length(seeds))
    pool=transition_condition_pool(graded_rows)
    anchor=rows[searchsortedfirst(ids,seed)]
    selection=[anchor;negative]
    evaluate=(p,i)->condition_term(p,selection[i].observation)
    history_reads=[row.observation.history.reads for row in selection]
    receipt_reads=[endpoint_receipt_reads(row.observation.history) for row in selection]
    scope=(kind="transition_support_domain",anchor.definition,anchor.version,window=string(anchor.window),anchor.phase,
        anchor=seed,effect,history_reads)
    if any(!isempty,receipt_reads)
        scope=merge(scope,(;receipt_reads))
    end
    groundings=()->map(selection) do r
        history=r.observation.history
        raw=(before=r.source,history_reads=history.reads)
        reads=endpoint_receipt_reads(history)
        isempty(reads) ? raw : merge(raw,(receipt_reads=reads,))
    end
    result=search_guards([r.event for r in selection],[1],2:length(selection),pool,evaluate;max_work=work,
        local_scopes=false,keep_frontier=true,frontier=get(previous.frontiers,seed,nothing),query_scope=scope,groundings)
    previous.frontiers[seed]=result.frontier
    result.complete && push!(previous.finished,seed)
    if result.feasible
        for terms in guard_alternatives(result.atoms)
            id=guard_identity(terms)
            haskey(previous.solutions,id) && continue
            descriptors=Tuple(predicate_record(p) for p in terms)
            graded=grade_transition_guard(descriptors,rows)
            isnothing(graded) && continue
            previous.solutions[id]=graded
        end
    end
    return (;complete=length(previous.finished)==length(seeds),result.visited)
end

transition_guard_rank(row)=(!row.guard.qualified,length(row.guard.terms),row.id)

function live_guard_family(proof,negatives,truth)
    proof.negatives==negatives && !any(isempty,proof.clauses) || return (;clauses=nothing,possibilities=Truth[])
    if any(clause->all(i->truth(i)==disproven,clause),proof.clauses)
        return (;clauses=nothing,possibilities=[disproven])
    end
    proven_clauses=[BitSet(i for i in clause if truth(i)==proven) for clause in proof.clauses]
    if any(isempty,proven_clauses)
        # A non-false minimal guard exists because the non-false literals
        # hit every clause. Every relevant literal can occur in a minimal guard.
        possible=any(i->truth(i)==disproven,Iterators.flatten(proof.clauses)) ?
            [unknown_truth,disproven] : [unknown_truth]
        return (;clauses=nothing,possibilities=possible)
    end
    return (;clauses=minimal_guard_clauses(proven_clauses),possibilities=Truth[])
end

function best_live_transition_guard(fit,clauses,rows;memo=Dict{String,Union{Nothing,NamedTuple}}())
    anchor=only(r for r in rows if r.event==fit.proof.ref)
    literals=fit.proof.literals
    terms=fit.terms
    active=BitSet(i for clause in clauses for i in clause)
    # Qualification needs a second supporting context and a false literal
    # for every still-applicable unknown response in the original scope.
    unknown=BitSet[BitSet(i for i in active if condition_term(terms[i],r.observation)==disproven)
        for r in rows if r.outcome.truth==:unknown && r.outcome.applicability!=:inapplicable]
    choices=BitSet[]
    if !any(isempty,unknown)
        for row in rows
            row.outcome.truth==:supported && row.context!=anchor.context || continue
            available=BitSet(i for i in active if condition_term(terms[i],row.observation)==proven)
            all(c->!isdisjoint(c,available),clauses) || continue
            any(other->issubset(available,other),choices) && continue
            filter!(other->!issubset(other,available),choices)
            push!(choices,available)
        end
    end
    best=shared_guard_cover(clauses,unknown,choices,literals,memo)
    if isnothing(best)
        best=shared_guard_cover(clauses,BitSet[],(active,),literals,memo)
    end
    isnothing(best) && return nothing
    guard=grade_transition_guard(Tuple(terms[i] for i in best.indices),rows)
    isnothing(guard) && error("A live guard cover lost its frozen source")
    return (;best.id,guard,truth=proven)
end

function factored_transition_answer(proofs,rows,observation)
    readings=Dict{String,NamedTuple}()
    live_readings=Dict{String,Truth}()
    negatives=[r.event for r in rows if r.outcome.truth==:refuted]
    possibilities=Set{Truth}()
    candidates=NamedTuple[]
    selected=nothing
    memo=Dict{String,Union{Nothing,NamedTuple}}()
    for fit in proofs
        literals=fit.proof.literals
        terms=fit.terms
        live_value(i)=get!(() -> condition_term(terms[i],observation),live_readings,literals[i])
        physical=fit.proof
        if hasproperty(fit.proof,:clauses)
            live=live_guard_family(fit.proof,negatives,live_value)
            union!(possibilities,live.possibilities)
            if !isnothing(live.clauses)
                answer=best_live_transition_guard(fit,live.clauses,rows;memo)
                if !isnothing(answer)
                    push!(possibilities,proven)
                    if isnothing(selected) || transition_guard_rank(answer)<transition_guard_rank(selected)
                        selected=answer
                    end
                end
            end
            continue
        end
        (;factors,covers)=physical
        options=map(factors) do factor
            profiles=Dict{Tuple,Vector{Int}}()
            for i in factor
                read=get!(readings,literals[i]) do
                    (;past=Tuple(condition_term(terms[i],r.observation) for r in rows),
                        live=live_value(i))
                end
                push!(get!(Vector{Int},profiles,read.past),i)
            end
            return map(collect(values(profiles))) do group
                truth(i)=readings[literals[i]].live
                (;representative=first(group),yes=filter(i->truth(i)==proven,group),
                    unknown=any(i->truth(i)==unknown_truth,group),no=any(i->truth(i)==disproven,group))
            end
        end
        for cover in covers, choices in Iterators.product(options[cover]...)
            representatives=Tuple(terms[o.representative] for o in choices)
            guard=grade_transition_guard(representatives,rows)
            isnothing(guard) && continue
            any(o->o.no,choices) && push!(possibilities,disproven)
            if any(o->o.unknown,choices) && all(o->o.unknown || !isempty(o.yes),choices)
                push!(possibilities,unknown_truth)
            end
            if all(o->!isempty(o.yes),choices)
                push!(possibilities,proven)
                push!(candidates,(;rank=(!guard.qualified,length(cover)),guard,literals,terms,choices))
            end
        end
    end
    isempty(candidates) && return (;possibilities,selected)
    best_rank=minimum(c.rank for c in candidates)
    !isnothing(selected) && transition_guard_rank(selected)[1:2]<best_rank && return (;possibilities,selected)
    for c in candidates
        c.rank==best_rank || continue
        for binding in Iterators.product((o.yes for o in c.choices)...)
            id=content_hash(JSON.json(sort!([c.literals[i] for i in binding])))
            if isnothing(selected) || (c.rank...,id)<transition_guard_rank(selected)
                terms=Tuple(c.terms[i] for i in sort!(collect(binding)))
                selected=(;id,guard=merge(c.guard,(;terms)),truth=proven)
            end
        end
    end
    return (;possibilities,selected)
end

function applicable_condition(condition,observation)
    state=condition.construction
    isnothing(state) && return nothing
    proofs = get(state,:factored,())
    isempty(state.solutions) && isempty(proofs) && return nothing
    rows=sort!(collect(values(condition.rows));by=r->r.event)
    inputs=transition_fit_inputs(rows)
    previous=get(state,:inputs,nothing)
    changed=!isequal(previous,inputs)
    if changed && !isempty(proofs)
        # A new unread example does not change the training language. Recheck
        # the unresolved set and qualification on *all* rows below. Fresh
        # negatives change the clauses, so reconstruct those before use.
        # A replaced or withdrawn source requires the normal refit frontier.
        original=isnothing(previous) ? Dict() : Dict(r.event=>r for r in previous)
        retained=[r for r in inputs if haskey(original,r.event)]
        added=[r for r in inputs if !haskey(original,r.event)]
        compatible=!isempty(original) && isequal(retained,previous) &&
            all(r->any(q->(q.definition,q.version,q.phase,q.window)==
                (r.definition,r.version,r.phase,r.window),previous),added)
        if !compatible || any(r->r.outcome.truth==:supported,added)
            proofs=()
        elseif any(r->r.outcome.truth==:refuted,added)
            proofs=factored_transition_guards(condition,0;clause_families=true).proofs
        end
    end
    answers=NamedTuple[]
    for (id,saved) in state.solutions
        guard=changed ? grade_transition_guard(saved.terms,rows) : saved
        isnothing(guard) && continue
        truth=condition_conjunction(guard.terms,observation)
        push!(answers,(;id,guard,truth))
    end
    if !isempty(proofs)
        factored = factored_transition_answer(proofs,rows,observation)
        isnothing(factored.selected) || push!(answers,factored.selected)
        if isempty(answers)
            isempty(factored.possibilities) && return nothing
            return (;truth=guard_consensus(factored.possibilities),qualified=false,clauses=nothing,reads=String[],guard=nothing)
        end
    elseif isempty(answers)
        return nothing
    end
    sort!(answers;by=transition_guard_rank)
    selected=findfirst(a->a.truth==proven,answers)
    if isnothing(selected)
        possible=(a.truth for a in answers)
        truth=isempty(proofs) ? guard_consensus(possible) : guard_consensus(union(Set(possible),factored.possibilities))
        return (;truth,qualified=false,clauses=nothing,reads=String[],guard=nothing)
    end
    (;id,guard)=answers[selected]
    distinction=transition_distinction(guard.terms,rows)
    distinction.status==:covered && length(distinction.selected)==length(guard.terms) ||
        error("Selected endpoint guard lost a necessary distinction")
    events=Set([guard.support;guard.excluded;guard.unresolved])
    width=maximum((length(t.atom[2]) for t in guard.terms
        if first(t.atom) in ("public_action_suffix","public_receipt_suffix"));init=0)
    history_reads(h)=h.reads[max(1,length(h.reads)-width+1):end]
    reads=sort!(unique!([ref for row in rows if row.event in events
        for ref in (row.source,row.event,history_reads(row.observation.history)...)]))
    union!(reads,history_reads(observation.history))
    clauses=all(t->first(t.atom)=="rectangle",guard.terms) ?
        [(t.required,(t.atom[2],t.atom[3])) for t in guard.terms] : nothing
    return (;truth=proven,qualified=guard.qualified,clauses,reads,guard=merge(guard,(;id,distinction)))
end
