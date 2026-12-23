# A profile already pays to count distinct neighbours of each colour.
# Isolate the *subsequent* truth-only calls. A caller willing to consume a
# table or an integer has a common answer and is outside this contract.
const CARDINALITY_REQUEST_VERSION=1

function cardinality_operand(observed,d,pigment)
    ctx=observed.context
    scope=ctx.scope
    d in (4,8) && d isa Int && pigment isa Int && 0<=pigment<16 ||
        throw(ArgumentError("Invalid component range"))
    scope.episode=="visible-frame" && scope.phase=="before" &&
        scope.interpretation=="components-exact" && startswith(scope.view,"color-support-") &&
        get(ctx.sequence_by_event,scope.frame_ref,ctx.cutoff)<ctx.cutoff || return nothing
    who=get(observed.subjects,d,nothing)
    isnothing(who) && return nothing
    marker=get(ctx.atoms,"member-color-$d",nothing)
    # Composite roles need a separate independent rebinding proof.
    (isnothing(marker) || marker.domain_complete) && return nothing
    return (;scope=Tuple(scope_identity(scope)),d,who,pigment)
end

"""Independently join just the selected subject posting to the selected
pigment. The two finite-domain references are needed even for zero rows."""
function cardinality_support(observed,operand)
    (;d,who,pigment)=operand
    cardinality_operand(observed,d,pigment)===operand || return nothing
    ctx=observed.context
    a,b="adjacent-$d","color-$d"
    haskey(ctx.atoms,a) && haskey(ctx.atoms,b) || return nothing
    edge=live_relation_table(ctx,ctx.atoms[a])
    color=live_relation_table(ctx,ctx.atoms[b])
    all(t->t.role===:observation && t.enumerated && t.domain_complete && t.witnesses_complete &&
        !isnothing(t.completion_ref) && t.scope==ctx.scope,(edge,color)) || return nothing
    proofs=NamedTuple[]
    scanned=0
    for ((_,role),ref) in relation_matching_rows(ctx,edge,(who,nothing))
        scanned+=1
        match=get(color.rows,(role,pigment),nothing)
        isnothing(match) || push!(proofs,handler_proof((role,),ref,(ref,match)))
    end
    return (;operand,scanned,closure=(edge.completion_ref,color.completion_ref),
        rows=handler_snapshot(proofs;closed=true))
end

function cardinality_count(source)
    rows=source.rows
    rows.closed && source.scanned isa Int && source.scanned>=length(rows.proofs) &&
        length(source.closure)==2 && all(s->s isa String && !isempty(s),source.closure) &&
        rows==handler_snapshot(rows.proofs;closed=true) && allunique(p.key for p in rows.proofs) &&
        all(p->length(p.key)==1 && p.key[1] isa String && length(p.roots)==2 && p.ref in p.roots,
            rows.proofs) || error("Invalid closed distinct role domain")
    return length(rows.proofs)
end

function cardinality_pair(source,anchor,reader,observed)
    reader in ("distinct_count","count_guard_pattern") || error("Not a scalar truth consumer")
    k=cardinality_count(source)
    n=cardinality_count(anchor)
    o=source.operand
    nref=anchor.operand
    (o.d,o.pigment)==(nref.d,nref.pigment) || error("Threshold captured from a foreign port")
    answers=(k>0,k==n)
    observed===answers || error("Cardinality differs from public premises")
    return (;source,anchor,reader,answers,conditions=(handler_condition(),handler_condition(n,n)))
end

cardinality_arguments(o)=(o.d,o.who,o.pigment)
function cardinality_obligations(pair)
    (;source,anchor,reader,answers)=pair
    pair==cardinality_pair(source,anchor,reader,answers) || error("Changed profile predicates")
    # The caller, frame, reference count and answer never become extra reads.
    base=cardinality_arguments(source.operand)
    return [handler_obligation(base,c,(truth ? "yes" : "no",))
        for (c,truth) in zip(pair.conditions,answers)]
end

# This signature has no external constraint tables. Preserve all
# equality cores and the assignments that make each deletion necessary.
function cardinality_core(rounds)
    return [(;r.selected,core=[(;kind=String(c.kind),c.ports,c.allowed,breakers=collect(c.breakers))
        for c in r.core],r.deletion,r.cut) for r in rounds]
end

# Only the colliding boundary is enlarged. If the lower bounds already
# differ, no conflict has been shown under this interface.
function propose_cardinality_request(pair;max_work=100000)
    calls=cardinality_obligations(pair)
    # Hoist a shared lower bound into the definition. It must not be
    # charged or sent as an additional operand at every use.
    exposed=allequal(c.condition.lower for c in calls) ? () : (:lower,)
    signature=discover_request_signature(calls;exposed,max_work)
    signature.status==:solved || return (;signature.status)
    signature.category==:expressive && signature.readable || return (;status=signature.category)
    snapshot=pair.source.rows
    length(snapshot.proofs)>=2 || error("Missing distinguishing sources")
    # Independent single-edge subresults of this same computation. A
    # withdrawal is a reference challenge, never a new public example.
    p,q=snapshot.proofs[1:2]
    parts=[handler_snapshot([x]) for x in (p,q)]
    state=discover_handler_state(parts,[p.ref];max_work)
    state.status==:solved || return (;state.status)
    state.classes.partition[1]!=state.classes.partition[2] && !isempty(state.fields) ||
        error("Lost deletion distinction")
    candidate=synthesize_row_handler([snapshot,parts...],pair.conditions;max_work)
    candidate.status==:candidate || return (;candidate.status)
    binding=HandlerBinding(VerifiedRowHandler(candidate.program),signature.operation)
    proof=(;version=CARDINALITY_REQUEST_VERSION,operation=computation_material(signature.operation),
        extra=string.(signature.extra),signature.derivations,prior=cardinality_core(signature.old.rounds),
        deletions=[(;name=String(r.name),rounds=cardinality_core(r.rounds)) for r in signature.deletions],
        signature.work,summary=(;fields=string.(state.fields),cut=p.ref,second=q.ref,
            classes=(state.classes.partition[1],state.classes.partition[2])),
        candidate.program)
    method=(;proof...,definition=semantic_hash(proof))
    return (;status=:candidate,binding,method,failures=candidate.updates.failures,candidate.rejected,
        candidate.cells,candidate.states,search=candidate.work)
end

function evaluate_cardinality_request(binding,source,condition)
    (;operand,rows)=source
    program=binding.handler.program
    site=bind_handler_request(binding.operation,"neighbor-pigment",cardinality_arguments(operand),condition;
        instance=program.definition,reads=("adjacent-$(operand.d)","color-$(operand.d)"))
    predicate=decode_handler_condition(binding,site)
    state=HandlerAccumulator()
    seen=0
    # The reference support is already present. Prefix counts below
    # measure consumption by the generated handler only.
    for p in rows.proofs
        add_handler_proof!(state,program.plan,p)
        seen+=1
        answer=handler_answer(program,state,predicate,"read")
        answer.reply=="more" && continue
        answer.reply in ("yes","no") || error("Uncertified streaming exit")
        return (;args=site.args,seen,complete=false,truth=answer.reply=="yes")
    end
    rows.closed || error("Missing closure")
    state.closed=true
    answer=handler_answer(program,state,predicate,"end")
    answer.reply in ("yes","no") || error("Invalid closed reply")
    return (;args=site.args,seen,complete=true,truth=answer.reply=="yes")
end

"""The first reply was consumed by the incidence calculation. Recheck it
and supply only the requested second result to the calling comparison."""
function verify_cardinality_request(binding,pair)
    cardinality_obligations(pair)
    uses=map(c->evaluate_cardinality_request(binding,pair.source,c),pair.conditions)
    map(x->x.truth,uses)===pair.answers || error("Generated profile reply diverged")
    return uses
end

function check_cardinality_withdrawal(binding,source)
    n=cardinality_count(source)
    n>=2 || throw(ArgumentError("No two-source conflict"))
    plan=binding.handler.program.plan
    state=handler_from_snapshot(source.rows,plan)
    a,b=source.rows.proofs[1:2]
    withdraw_handler_source!(state,plan,a.ref) && !state.closed &&
        haskey(state.rows,b.key) && !haskey(state.rows,a.key) && handler_count(state,plan.measure)==n-1 ||
        error("Could not isolate withdrawn origin")
    add_handler_proof!(state,plan,a)
    state.closed=true
    handler_projection(state)==Set((p.key,p.ref,p.roots) for p in source.rows.proofs) ||
        error("Cardinality support failed to recover")
    return (;removed=a.ref,retained=b.ref,remaining=n-1,restored=n)
end
