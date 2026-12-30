# A generator operates on differences that actually invalidated a previously
# sealed program. The material is local to a single continuous consumer.
function sealed_search_method(k,previous,e,invalid)
    isnothing(previous) && return nothing
    method=previous.record.method.next
    isnothing(method) && return nothing
    index=k.dependencies
    owner=get(index.owners,method.id,nothing)
    if method.id in index.invalid || isnothing(owner)
        push!(invalid,method.id)
        return nothing
    end
    origin=owner.origin
    origin.kind==:search_use && origin.source==method.source==e.origin &&
        origin.definition==method.definition && origin.fields==method.fields &&
        origin.delivery==semantic_hash(method) && issubset(owner.reads,e.reads) &&
        isdisjoint(owner.reads,index.invalid) || error("Unproved search generator")
    deepcopy(method)
end

# A smaller set of distinguishing fields entails every larger clause that
# contains it. Keep the original counterexamples in their own receipt slots.
function retain_dispute!(clauses,streams,witness,width,event)
    fields=differing_coordinates(streams,witness,width)
    isempty(fields) && error("Unseparable observed edit records")
    any(c->issubset(c.fields,fields),clauses) && return false
    filter!(c->!issubset(fields,c.fields),clauses)
    push!(clauses,(;fields,event,witness=collect(witness)))
    sort!(clauses;by=c->c.fields)
    true
end

function joint_method_bases!(k,s,clauses,width)
    # Every non-zero row must be separated from the origin. A column takes
    # its second value exactly when it distinguishes the witnessed pair.
    columns=[Int[1;[1+Int(j in c.fields) for c in clauses]] for j in 1:width]
    bindings=String["origin/"*s.anchor;["dispute/"*semantic_hash(c) for c in clauses]]
    choices=[Set([isone(i) ? 1 : 2]) for i in eachindex(bindings)]
    query=JointUse(s.prefix,bindings,columns,choices)
    result=advance_search!(k,s,query)
    while result.status==:pending
        query=resume_search(query,result)
        result=advance_search!(k,s,query)
    end
    result.status==:ready && !isempty(result.proof.minimal) || error("Lost a finite separating projection")
    bases=sort!(deepcopy(result.proof.minimal))
    all(b->issorted(b) && allunique(b) && all(c->!isdisjoint(b,c.fields),clauses),bases) ||
        error("Unverified generator")
    bases
end

# Specialise one learned family on the local verified inputs. Do not form
# the product of both sets of alternatives when a shorter key already wins.
function extend_search_method(plans,bases)
    choices=Vector{Int}[]
    shortest=typemax(Int)
    for p in plans,b in bases
        max(length(p.fields),length(b))>shortest && continue
        n=length(p.fields)+count(j->!(j in p.fields),b)
        n>shortest && continue
        n<shortest && empty!(choices)
        shortest=n
        fields=sort!(union(p.fields,b))
        fields in choices || push!(choices,fields)
    end
    sort!(choices)
end

function method_test(e,parent,paid,baseline,trial,alternatives)
    method=e.issue.method
    isnothing(method) && return (;tested=false,valid=nothing,witness=Int[],gain=false,applied=false,groups=nothing)
    plans=e.issue.plans
    isempty(plans) && error("No verified generator inputs")
    if method.fields==first(plans).fields
        answer=trial
    else
        answer=apply_partition(e.blocks,parent,paid,e.streams,method.fields,e.actual)
    end
    valid=answer.status==:verified && check_partition(answer.groups,baseline)
    gain=valid && trial.status!=:verified && !any(p->p.valid,alternatives)
    # Same answer or other independently sufficient plans carry no unique
    # contribution. A new rule has to earn its authority on a later event.
    applied=gain && method.enabled && search_mode()!=:shadow
    (;tested=true,valid,witness=valid ? Int[] : collect(answer.witness),gain,applied,
        groups=applied ? answer.groups : nothing)
end

function revise_search_method!(k,s,e,root,trial,result,plans,probe,parent,paid,baseline)
    issue=e.issue
    old=issue.method
    prior=get(k.constructions.search_events,search_slot(issue.prefix),nothing)
    memory=if isnothing(prior) || prior.anchor!=s.anchor || !isempty(issue.invalid) ||
            search_mode() ∉ (:full,:shadow,:no_opportunity)
        nothing
    else
        prior.record.method
    end
    clauses=isnothing(memory) ? NamedTuple[] : copy(memory.clauses)
    revisions=isnothing(memory) ? 0 : memory.revisions
    bases=isnothing(memory) ? Vector{Int}[] : memory.bases
    history=isnothing(memory) ? nothing : memory.history
    tested=probe.tested
    withdrawn=tested && !probe.valid ? old.id : nothing
    revised=(result.trigger=="failure" && trial.status==:conflict || !isnothing(withdrawn)) &&
        search_mode() in (:full,:shadow,:no_opportunity)
    changed=false
    if revised
        revisions+=1
        history=semantic_hash((history,root.occurrence,probe.witness))
        width=root.role.arity
        if trial.status==:conflict
            changed |= retain_dispute!(clauses,e.streams,trial.witness,width,e.origin)
        end
        if !isnothing(withdrawn)
            changed |= retain_dispute!(clauses,e.streams,probe.witness,width,e.origin)
        end
        if hasproperty(result,:proof) && result.proof.status==:ready
            for c in result.proof.conflicts
                changed |= retain_dispute!(clauses,e.streams,c.witness,width,e.origin)
            end
        end
    end
    solved=revisions>=2 && (changed || isempty(bases))
    solved && (bases=joint_method_bases!(k,s,clauses,root.role.arity))
    next=nothing
    if !isempty(bases) && !isempty(plans)
        pool=extend_search_method(plans,bases)
        fields=first(pool)
        definition=semantic_hash((root.origin.problem,s.catalog,s.build,bases))
        same=tested && probe.valid && old.definition==definition
        confirmed=!same ? nothing : old.enabled ? old.confirmed : probe.gain ? e.origin : nothing
        enabled=!isnothing(confirmed)
        # This receipt is used only for training. Preserve all tied choices
        # and recheck the selected derivation from the full input domain.
        if !any(p->p.fields==fields,plans)
            actual=coordinate_program(k,s,e.streams,parent,paid,fields)
            actual.labels==search_parents(baseline,length(parent)) || error("Generated rule lost an observed member")
        end
        id="search-method/"*semantic_hash((root.occurrence,issue.seal,definition,pool,history,confirmed))
        next=(;id,definition,source=e.origin,fields,pool,history,confirmed,enabled)
        origin=(;kind=:search_use,definition,fields,source=e.origin,delivery=semantic_hash(next))
        register_consumer!(k.dependencies,id,origin;reads=[issue.reads;e.origin])
    end
    (;revisions,history,clauses,bases,solved,revised,tested,probe.valid,probe.witness,probe.gain,
        probe.applied,withdrawn,next)
end
