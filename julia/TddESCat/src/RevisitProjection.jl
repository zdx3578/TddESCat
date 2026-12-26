# The bank already excludes withdrawals, discontinuous actions, and other
# levels. A repeated command is only a candidate for postponement. Check the
# ordered public effect and the next input (including the legal menu) as
# independent legs before generalizing across occurrences.
function revisit_projection(memory,knowledge,entry;version=1)
    state=memory.generated
    bank=state.ordered
    prefix=entry.observation
    frame=last(prefix.frames)
    menu=sort!(unique(prefix.available_actions))
    positions=Int[i for (i,r) in pairs(bank.cases) if r.menu==menu && r.prior==frame]
    isempty(positions) && return nothing
    before=receipt_public_reads(prefix)
    refs=Set(bank.cases[i].event for i in positions)
    patterns=Dict(t.sample.event_id=>t.effects.pattern for t in knowledge.trials if t.sample.event_id in refs)
    filter!(i->patterns[bank.cases[i].event].public_before==before,positions)
    isempty(positions) && return nothing
    sort!(positions;by=i->(bank.cases[i].command,i))
    cases=bank.cases[positions]
    segments=[state.sweeps.history[i].segment for i in positions]
    successors=[(c.endpoint,patterns[c.event].public_after) for c in cases]
    return checked_revisits(entry.event["event_id"],cases,segments,state.sweeps.segment,successors;version)
end

function checked_revisits(before,cases,segments,current,successors;version=1)
    N=NativeActionCategory
    commands=[c.command for c in cases]
    # Comparing windows is equivalent to comparing every returned frame
    # because the source frame is fixed and each edit has its phase.
    q=N.projection(N.labels(commands),N.labels([c.windows for c in cases]),N.labels(successors))
    origins=Dict{PublicActionKey,Set{Int}}()
    for (i,command) in enumerate(commands)
        iszero(q.failed[i]) || continue
        push!(get!(Set{Int},origins,command),segments[i])
    end
    # A second, independent segment can still establish reproducibility.
    # A conflict keeps all of its alternatives open for a finer reading.
    resolved=sort!([k for (k,v) in origins if current in v || length(v)>1])
    proof=(;version,before,sources=[c.event for c in cases],q.blocks,q.classes,q.common,q.conflicts,
        q.representative,q.failed,resolved)
    version==1 && return proof
    version==2 || error("Unrecognized revisit proof")
    merge(proof,(reproduced=[k for k in resolved if length(origins[k])>1],))
end

# Only a proposed first input can wait. A continuation, controlled
# contrast or change of command still needs its original experiment.
function observational_history_start(p)
    subject=get(p,:subject,())
    length(subject)>=5 || return false
    h=get(something(subject[5],(;)),:history,nothing)
    !isnothing(prospective_history_ticket(h)) &&
        response_field(h,:continuation,nothing)===false && response_field(h,:window,0)>1 &&
        response_field(h,:changed_action,nothing)===false &&
        isnothing(response_field(h,:controlled_requirement)) &&
        string(response_field(h,:answer))=="unknown"
end

# This is a restriction on ordinary leaders only. No paid question, vote,
# receipt or controlled experiment is deleted. Fall back to the original
# domain when every available command is familiar.
function project_exploration(admissible,priority,ready,settings)
    proof=get(settings,:revisits,nothing)
    (isnothing(proof) || isempty(proof.resolved) || !isempty(get(settings,:branches,())) ||
        !isempty(get(settings,:history,()))) && return admissible,priority
    resolved=Set(proof.resolved)
    reproduced=Set(get(proof,:reproduced,()))
    fresh=!isempty(reproduced) && any(p->p.question in ready && action_key(p.action) ∉ resolved,admissible)
    pending_history(p)=p.source==:relation && p.reason=="test_history_response" &&
        !(fresh && action_key(p.action) in reproduced && observational_history_start(p))
    protected(p)=p.control || p.source==:repeat_confirmation ||
        hasproperty(p,:common_probe) || hasproperty(p,:endpoint_repetition) ||
        hasproperty(p,:permutation_probe) || hasproperty(p,:goal_continuation) ||
        hasproperty(p,:visual_continuation) || pending_history(p)
    retained(p)=action_key(p.action) ∉ resolved || protected(p)
    any(p->p.question in priority && !retained(p),admissible) || return admissible,priority
    remaining=filter(retained,admissible)
    any(p->p.question in priority,remaining) && return remaining,priority
    any(p->p.question in ready,remaining) ? (remaining,ready) : (admissible,priority)
end
