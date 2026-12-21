# Compare external command arguments with the actual pre-dispatch operator.
# Each field is a projection of the ordered instructions, including absence.
# Observed labels, event names and the previous hand-written signal are not
# candidate keys. The learner never reads the current observation.
function projection_ports(contract)
    return (emitted=Bool[!isempty(p.writes) for p in contract.parts],
        kinds=String[p.kind for p in contract.parts],modes=String[p.mode for p in contract.parts],
        lengths=Int[length(p.writes) for p in contract.parts],status=contract.status,
        x=contract.command[2],y=contract.command[3])
end

# Rebind the learned modifier only to its actual solver. The new consumer
# has the canonical distinction selector as its only compatible parent.
function projection_modifier(store,ledger,groups,invalid,game)
    any(k->startswith(k,"installed/"),keys(ledger)) || return nothing
    lineage=active_lineage(ref->parse_json(String(read_blob(store,ref))),ledger,groups,invalid,game)
    lineage.generator.definition==cover_generator().definition || return nothing
    state=modifier_state(lineage,ledger,invalid)
    return isempty(state.active.claims) || !isdisjoint(invalid,state.reads) ? nothing : state.active
end

function projection_rate(past,ports,answer)
    answer.status==:covered || return nothing
    known=changed=0
    for r in past
        all(k->r.ports[k]==ports[k],answer.selected) || continue
        known+=1
        changed+=r.changed
    end
    iszero(known) && return nothing
    changed in (0,known) || error("Opposite outcomes share a projected key")
    return (;observations=known,changes=changed)
end

# In the canonical greedy order the first row takes its least column.
# If it hits every row then no other column is ever added, and deleting
# this one would violate every requirement. Preserve the original order
# for recovery, including duplicates and their distinct event pairs.
function projection_representative(rows)
    length(rows)==1 && return 1
    (isempty(rows) || any(isempty,rows)) && return nothing
    best=1
    for i in eachindex(rows)
        guard_clause_less(rows[i],rows[best]) && (best=i)
    end
    key=first(rows[best])
    return all(row->key in row,rows) ? best : nothing
end

function operator_projection(lookup,past,ports,epoch)
    # At most one diagnostic interval. Bind pairs only to opposing
    # outcomes, and retain the exact source pair even for duplicate rows.
    sources=Tuple{String,String}[]
    rows=Vector{Int}[]
    for (i,r) in pairs(past)
        for j in 1:i-1
            l=past[j]
            l.changed==r.changed && continue
            push!(sources,(l.event,r.event))
            push!(rows,Int[k for k in 1:length(ports) if l.ports[k]!=r.ports[k]])
        end
    end
    isempty(sources) && return nothing
    representative=projection_representative(rows)
    active=isnothing(representative) ? nothing : lookup()
    memo=CoverSolves()
    plan=(solver=:original,rule=nothing)
    program=isnothing(active) ? nothing : active.program
    solution=modified_cover_solve!(memo,rows,sources,plan,program;representative)
    # The ablation keeps the same paid rows, command family, coordinate
    # ports and target. Do not turn unseen keys into votes.
    outside=[[i for i in row if keys(ports)[i] in (:x,:y)] for row in rows]
    baseline=minimal_distinction_cover(outside;sources)
    history=(observations=length(past),changes=count(r->r.changed,past))
    external=projection_rate(past,ports,baseline)
    internal=projection_rate(past,ports,solution)
    route=isnothing(internal) ? :history : :projection
    return (;version=2,epoch,representative,events=[r.event for r in past],active,call=only(memo.receipts),
        baseline,history,external,internal,route)
end

function project_operator(lookup,memory,judgment,contract,epoch)
    judgment.before==contract.before && judgment.command==contract.command ||
        error("Detached comparison target")
    ports=projection_ports(contract)
    past=memory.head==contract.before ? [r for r in memory.prefix if
        r.command[1]==contract.command[1] && hasproperty(r,:ports)] : NamedTuple[]
    if length(past)<2 || all(r->r.changed==first(past).changed,past)
        return merge(judgment,(;ports,projection=nothing))
    end
    measured=@timed operator_projection(lookup,past,ports,epoch)
    price=(elapsed_ns=compression_ns(measured),allocated=measured.bytes)
    return merge(judgment,(;ports,projection=merge(measured.value,(;price))))
end

function projected_loss(plan,changed)
    isnothing(plan) && return nothing
    # Both arms retain the same fallback. The chosen method has already
    # been sealed and can fail on the next occurrence of a projected key.
    a=operator_loss(something(plan.external,plan.history),changed)
    rate=plan.route==:projection ? plan.internal : plan.history
    b=operator_loss(rate,changed)
    return (;history=operator_loss(plan.history,changed),external=a,selected=b)
end
