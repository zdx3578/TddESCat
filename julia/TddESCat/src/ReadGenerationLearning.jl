# Only the anonymous, final nonempty obligation of each actual search can
# be evidence. The stage indices below refer to distinct source components,
# not to the number of binary guards induced from an action.
function read_generation_journal()
    return (;version=READ_GENERATOR_VERSION,events=String[],sources=NamedTuple[],
        grants=NamedTuple[],pending=Int[],proposal=NamedTuple[])
end

function generation_scope(rows,groups)
    !isempty(rows) && allunique(r.event_id for r in rows) || error("Missing or repeated generation source")
    events=String[r.event_id for r in rows]
    prior=String[r.before_id for r in rows]
    origins=[confirmation_group(groups,e) for e in events]
    support=sort!(unique!(String[events;prior;filter(!isnothing,origins);
        filter(!isnothing,[confirmation_group(groups,e) for e in prior])]))
    source=(;events,prior,support,known=all(!isnothing,origins))
    return (;source...,root=semantic_hash(source))
end

# An overlap excludes the corresponding grant from this request, but
# neither retracts unrelated derivations nor confers a new vote.
function generation_review_context(journal,scope,invalid)
    journal.version===READ_GENERATOR_VERSION || error("Unknown read generator contract")
    event=last(scope.events)
    event ∉ journal.events || error("Repeated generation settlement")
    order=length(journal.events)+1
    lost=Set{String}()
    shared=String[]
    for sample in journal.sources
        src=sample.scope
        !isdisjoint(src.support,scope.support) && push!(shared,src.root)
        if !isdisjoint(invalid,src.support) || src.root in invalid || !isdisjoint(invalid,sample.ids)
            push!(lost,src.root)
        end
    end
    for p in journal.proposal
        p.definition in invalid && push!(lost,p.definition)
    end
    for g in journal.grants
        for ref in (g.definition,g.program.definition,g.proposal)
            ref in invalid && push!(lost,ref)
        end
    end
    active=scope.known && isdisjoint(invalid,scope.support) && scope.root ∉ invalid
    status=!scope.known ? "unconfirmed" : !active ? "withdrawn" : !isempty(shared) ? "shared" : "available"
    book=VerifiedGenerationLineage()
    active && append!(book.grants,journal.grants)
    selection=eligible_generator(book,scope.root,order;invalid=union(lost,shared))
    return (;selection,scope,order,status,shared,withdrawn=sort!(collect(lost)))
end

function begin_read_generation(journal,rows,groups,invalid)
    context=generation_review_context(journal,generation_scope(rows,groups),invalid)
    pass=ReadGenerationPass(context.selection.program;trace=context.status=="available")
    return (;context,pass)
end

# Last rounds already include all previous conflicts. Repeated occurrences
# are charged to the actual pass, but a single root cannot multiply support.
function retained_generation_cases(pass,scope,order)
    pass.owner===current_task() && pass.trace || error("Not a recorded generation")
    rows=NamedTuple[]
    seen=Set{String}()
    for (i,r) in pairs(pass.records)
        i<length(pass.records) && pass.records[i+1].number==r.number && continue
        (isempty(r.q.rows) || r.result.status!="solved") && continue
        key=semantic_hash(r.q)
        key in seen && continue
        push!(seen,key)
        data=(;parent=pass.program,r.q,root=scope.root,order,r.limit,trace=r.result)
        push!(rows,(;r.number,r.q,r.limit,id=semantic_hash(data)))
    end
    return rows
end

function replay_read_cases(parent,sample)
    parent.definition==sample.program || error("Foreign generation parent")
    cases=NamedTuple[]
    for r in sample.cases
        example=generation_example(parent,r.q,sample.scope.root,sample.order;r.limit)
        example.id==r.id && example.trace.status=="solved" && !isempty(r.q.rows) ||
            error("Read search did not reproduce the original trace")
        push!(cases,example)
    end
    return cases
end

function clear_generation_review!(journal)
    empty!(journal.pending)
    empty!(journal.proposal)
end

function review_generation_source!(journal,context,retained)
    (;selection,scope,order,status,withdrawn)=context
    (;program,proof)=selection
    status=="available" && !isempty(retained) || error("Ineligible generation evidence")
    ids=String[r.id for r in retained]
    numbers=Int[r.number for r in retained]
    allunique(ids) && allunique(numbers) && issorted(numbers) && first(numbers)>0 &&
        allunique(semantic_hash(r.q) for r in retained) || error("Duplicate generation witness")
    sample=(;scope,order,program=program.definition,proof,cases=retained,ids,withdrawn)
    if any(j->begin
            prior=journal.sources[j]
            prior.proof!=proof || prior.scope.root in withdrawn
        end,journal.pending) || any(p->p.definition in withdrawn,journal.proposal)
        clear_generation_review!(journal)
    end
    push!(journal.sources,sample)
    push!(journal.pending,length(journal.sources))
    stage=length(journal.pending)
    stage==1 && return (;status="first_training")
    stage==3 && return (;status="first_validation")
    gather(js)=reduce(vcat,[replay_read_cases(program,journal.sources[j]) for j in js])
    training=gather(journal.pending[1:2])
    if stage==2
        result=derive_generator_edit(program,training;language=:open)
        accepted=result.status===:candidate && length(result.proposal.support)>=2
        if accepted
            push!(journal.proposal,result.proposal)
        else
            clear_generation_review!(journal)
        end
        return (;status=accepted ? "proposed" : "not_proposed",result)
    end
    stage==4 && length(journal.proposal)==1 || error("Out of order generation review")
    validation=gather(journal.pending[3:4])
    book=VerifiedGenerationLineage()
    append!(book.grants,journal.grants)
    result=admit_generator_edit!(book,program,only(journal.proposal),training,validation;prior=proof)
    if result.status===:verified
        push!(journal.grants,deepcopy(result.grant))
    end
    clear_generation_review!(journal)
    return (;status=string(result.status),result)
end

function settle_read_generation!(journal,run,invalid)
    (;context,pass)=run
    (;selection,scope,order,status,shared,withdrawn)=context
    pass.owner===current_task() && !pass.sealed && pass.program==selection.program.definition &&
        generation_review_context(journal,scope,invalid)==context || error("Stale generation decision")
    retained=pass.trace ? retained_generation_cases(pass,scope,order) : NamedTuple[]
    decision=if status!="available"
        (;status)
    elseif isempty(retained)
        (;status="no_witness")
    else
        review_generation_source!(journal,context,retained)
    end
    push!(journal.events,last(scope.events))
    packet=(;journal.version,scope,order,program=pass.program,selection.proof,selection.epoch,
        shared,withdrawn,pass.questions,pass.counters,sources=String[r.id for r in retained],decision)
    if !isempty(pass.reused)
        packet=merge(packet,(;execution=read_factorization(pass)))
    end
    pass.sealed=true
    pass.image=nothing
    empty!(pass.depths)
    empty!(pass.local_runs)
    return packet
end

# The live program and the proposal are projections, not authorities.
# On recovery re-run each retained question under its original parent.
# A subsequent withdrawal may make it ineligible now, never retroactively
# substitute a different program into a prior trajectory.
function restore_read_generation(saved,groups)
    saved.version===READ_GENERATOR_VERSION && allunique(saved.events) &&
        issorted([s.order for s in saved.sources]) && allunique(s.order for s in saved.sources) ||
        error("Invalid read generation journal")
    result=read_generation_journal()
    for s in saved.sources
        positive_integer(s.order) && s.order<=length(saved.events) &&
            saved.events[s.order]==last(s.scope.events) || error("Wrong generation event")
        rows=[(;event_id=e,before_id=b) for (e,b) in zip(s.scope.events,s.scope.prior)]
        generation_scope(rows,groups)==s.scope || error("Generation source changed during recovery")
        append!(result.events,saved.events[length(result.events)+1:s.order-1])
        context=generation_review_context(result,s.scope,Set(s.withdrawn))
        context.selection.program.definition==s.program && context.selection.proof==s.proof &&
            context.withdrawn==s.withdrawn || error("Wrong generation parent in checkpoint")
        replay_read_cases(context.selection.program,s)
        review_generation_source!(result,context,deepcopy(s.cases))
        push!(result.events,last(s.scope.events))
    end
    append!(result.events,saved.events[length(result.events)+1:end])
    result==saved || error("Unreproducible read generation journal")
    return saved
end

function bind_read_generation(contract,restored)
    version=get(contract,"read_generation_version",0)
    saved=isnothing(restored) ? nothing : get(restored.state,:read_generation,nothing)
    if version===0
        isnothing(saved) || error("Unexpected generation journal")
        return nothing
    end
    version===READ_GENERATOR_VERSION && get(contract,"frozen",true)===false &&
        get(contract,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION ||
        error("Unknown read generation service")
    isnothing(restored) && return read_generation_journal()
    isnothing(saved) && error("Missing read generation receipts")
    # checked_recovery_protocol replays the journal before any interrupted
    # settlement is resumed. Do not pay again on entering the driver.
    saved.version===version || error("Changed read generation journal")
    return saved
end
