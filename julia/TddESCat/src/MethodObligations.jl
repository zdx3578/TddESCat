# The issuing path executes compiled keys and groups successful members.
# This checker joins the actual requests to the original finite examples.
# It does not call revision_calls, fibre_preview or the term interpreter.
function method_fibre_candidate(t,programs=nothing)
    f=t.failure
    isnothing(f) && return false
    length(f.ports)==1 && length(t.events)==length(t.target)==length(t.rows)==3 &&
        allunique(t.groups) && allunique(t.events) && allequal(first.(t.rows)) || return false
    j=only(f.ports)+1
    1<j<=length(first(t.rows)) && all(r->r[j]!=-1,t.rows) && t.rows[1][j]!=t.rows[2][j] || return false
    i=findfirst(i->t.rows[i][j]==t.rows[3][j],1:2)
    !isnothing(i) && t.target[i]==f.expected!=t.target[3] && valid_repair(t,programs)
end

function method_positions(rows)
    out=Dict{Tuple{String,Int},NamedTuple}()
    for row in rows
        members=haskey(row,:members) ? row.members : (row.member,)
        !isempty(members) && issorted(members) || error("Empty or unordered method use")
        for n in members
            key=(row.id,n)
            !haskey(out,key) || error("Duplicate method member")
            out[key]=row
        end
    end
    out
end

function direct_revision(t,row,slots)
    any(j->row[j]==-1,slots) && return nothing
    i=findfirst(r->all(j->r[j]==row[j],slots),t.rows)
    isnothing(i) ? nothing : t.target[i]
end

function check_method_coverage(history,plan,frame,requests,profile,invalid)
    p=plan.fibre
    p.source==fibre_root(history.fibre,invalid) || error("Different available generator")
    frozen=method_positions(Iterators.flatten((plan.calls,plan.challenges)))
    probes=method_positions(p.probes)
    calls=method_positions(p.calls)
    claimed=Set{Tuple{Symbol,Int,Int}}()
    covered=Set{Tuple{Symbol,Int,Int}}()
    terminal=Set{Int}()
    for c in Iterators.flatten((plan.calls,plan.challenges)),n in c.members
        isempty(c.inputs) && error("Missing projection")
        c.purpose===:terminal ? push!(terminal,n) : push!(claimed,(c.purpose,first(c.inputs),n))
    end
    prev=history.previous
    ready=!isnothing(prev) && prev.event==plan.before && prev.size==size(frame) &&
        history.sequence+1==plan.sequence && first(plan.command) ∉ (0,7) && prev.event ∉ invalid
    # Rebuild from the entire original population, including readers the
    # issuer screened out. Extract each chronological key just once.
    active=ready ? collect(values(history.active)) : NamedTuple[]
    chronology=NTuple{2,Int}[t.order for t in active]
    issorted(chronology) || (active=active[sortperm(chronology)])
    unknown=skipped=eligible=unserved=ignored=0
    primary=Set{Tuple{Symbol,Int,Int}}()
    programs=repair_programs()
    for t in active
        t.id in invalid && continue
        head=first(first(t.rows))
        kind=t.purpose
        kind===:aggregate && (isnothing(profile) || t.binding!=profile.binding) && continue
        demand=get(requests,(kind,head),nothing)
        kind!==:terminal && isnothing(demand) && continue
        candidate=method_fibre_candidate(t,programs)
        slots=[1;t.ports .+ 1]
        authority=nothing
        for n in t.members
            kind===:terminal || insorted(n,demand) || continue
            key=(kind,head,n)
            target=(t.id,n)
            if key in primary
                skipped+=1
            else
                values=revision_inputs(frame,n,plan.command,prev.command,t,profile;ports=t.ports)
                answer=direct_revision(t,values,slots)
                if isnothing(answer)
                    unknown+=1
                else
                    use=pop!(frozen,target,nothing)
                    !isnothing(use) && use.expected===answer && use.inputs==values[slots] &&
                        use.method==t.method && use.generation==t.generation && use.purpose===kind ||
                        error("Missing or changed eligible projection")
                    push!(primary,key)
                end
            end
            candidate || continue
            if kind===:terminal
                (n in terminal || revision_at(frame,n)!=head) && continue
            else
                key in claimed && continue
            end
            eligible+=1
            if key in covered
                ignored+=1
                continue
            end
            if isnothing(p.source)
                witness=get(history.fibre.verified,target,nothing)
                if isnothing(witness) || witness.sequence>=plan.sequence || witness.event in invalid
                    unserved+=1
                    continue
                end
                probe=client_input(frame,n,plan.command,prev.command,kind,head;profile)
                rows=[r[1:length(probe)] for r in t.rows]
                if probe in rows || only(t.failure.ports)>=length(probe)
                    unserved+=1
                    continue
                end
                q=pop!(probes,target,nothing)
                !isnothing(q) && q.purpose===kind && q.verified==witness.event &&
                    q.probe==probe && q.rows==rows || error("Missing or changed teaching probe")
            elseif kind in (:reuse,:protection)
                if isnothing(authority)
                    raw=fibre_raw(history,t)
                    scope=minimum(fibre_binding(t,raw))
                    id=get(history.fibre.current,scope,p.source)
                    authority=(;id,scope,available=id ∉ invalid &&
                        isdisjoint(history.fibre.sources[p.source].roots,t.events))
                end
                if authority.available
                    c=pop!(calls,target,nothing)
                    !isnothing(c) && c.purpose===kind && c.head==head && c.source==authority.id &&
                        c.scope==authority.scope && c.generation==history.fibre.sources[c.source].body.generation ||
                        error("Missing or unauthorized generated reader")
                else
                    unserved+=1
                end
            else
                unserved+=1
                continue
            end
            push!(covered,key)
        end
    end
    isempty(frozen) && isempty(probes) && isempty(calls) && plan.unknown===unknown &&
        plan.skipped===skipped && p.eligible===eligible && p.skipped===ignored && p.unserved===unserved ||
        error("Inconsistent method obligation census")
    true
end

function check_method_returns(active,plan,paid,after,eligible,answers,withdrawn=())
    uses=method_positions(paid.uses)
    denied=method_positions(paid.challenges)
    lost=Dict{String,Vector{Int}}()
    for c in Iterators.flatten((plan.calls,plan.challenges))
        t=active[c.id]
        current=eligible && c.id ∉ withdrawn && paid.group ∉ t.groups && paid.event ∉ t.events &&
            isdisjoint((paid.event,paid.group),t.teaching)
        challenge=haskey(c,:reason)
        for n in c.members
            result=pop!(challenge ? denied : uses,(c.id,n),nothing)
            actual=!current ? nothing : t.purpose===:terminal ? revision_at(after,n) :
                get(answers,(t.purpose,first(first(t.rows)),n),nothing)
            status=isnothing(actual) ? :unknown : actual==c.expected ? :supported : :refuted
            !isnothing(result) && result.method==t.method && result.generation==t.generation &&
                result.purpose===t.purpose && result.expected===c.expected && result.actual===actual &&
                result.status===status || error("Missing or altered method outcome")
            if challenge
                answer=c.answer.expected
                replacement=isnothing(answer) ? :open : isnothing(actual) ? :unknown :
                    actual==answer ? :supported : :refuted
                result.replacement===replacement || error("Wrong screened outcome")
            end
            status===:refuted && push!(get!(Vector{Int},lost,c.id),n)
        end
    end
    for w in paid.withdrawn
        w.cause===:refutation || continue
        bad=pop!(lost,w.id,nothing)
        !isnothing(bad) && sort!(bad)==w.members && w.closed==(length(bad)==length(active[w.id].members)) ||
            error("Unrelated revision withdrawal")
    end
    isempty(uses) && isempty(denied) && isempty(lost) && paid.unknown===plan.unknown ||
        error("Unaccounted method outcomes")
    true
end


# Reconcile every paid member with its batch and the resulting authority.
# A refutation requires a new program in that scope, never merely a count.
function check_fibre_returns(index,history,plan,receipt,event,group,answers,available,retired)
    ledger=history.fibre
    p=plan.fibre
    length(receipt.uses)==length(p.calls) || error("Missing generated outcome")
    charged=Dict{Tuple,Vector{String}}()
    failed=Dict{Tuple,String}()
    for (c,r) in zip(p.calls,receipt.uses)
        t=history.active[c.id]
        ok=available && event==group && event ∉ t.events && group ∉ t.groups
        value=ok && !isnothing(c.answer) ? get(answers,(c.purpose,c.head,c.member),nothing) : nothing
        status=isnothing(c.answer) ? :open : isnothing(value) ? :unknown : c.answer==value ? :supported : :refuted
        r.call==c.call && r.source==c.source && r.generation==c.generation && r.member==c.member &&
            r.answer===c.answer && r.actual===value && r.status===status ||
            error("Mismatched generated outcome")
        isnothing(value) && continue
        push!(get!(Vector{String},charged,c.scope),c.call)
        status===:refuted && (failed[c.scope]=c.source)
    end
    children=Dict(x.scope=>x.id for x in receipt.revisions)
    length(children)==length(receipt.revisions) && keys(children)==keys(failed) &&
        keys(retired)==keys(failed) || error("Unjustified or missing generator revision")
    for (scope,calls) in charged
        batch=last(ledger.batches[(p.source,scope)])
        batch.event==event && batch.before==plan.before && batch.at==2plan.sequence+1 &&
            batch.child==get(children,scope,nothing) && calls==[x.call for x in batch.paid] ||
            error("Incomplete generator evidence")
    end
    for r in receipt.revisions
        src=ledger.sources[r.id]
        owner=index.owners[r.id]
        old=failed[r.scope]
        r.parent==old && src.article.body.parents==(old,) && src.article.body.acquired==2plan.sequence+1 &&
            ledger.current[r.scope]==r.id && r.generation==ledger.sources[old].body.generation+1 &&
            src.body==(;r.generation,r.scope,r.term,r.changes) &&
            src.body.term!=ledger.sources[old].body.term && src.article.body.definition==response_digest(src.body) &&
            r.id ∉ index.invalid && owner.origin.article==src.article && event in src.roots &&
            r.retired==retired[r.scope] && issubset(r.retired,index.invalid) &&
            issubset(charged[r.scope],index.invalid) || error("Broken generator lineage or stale grant")
    end
    if !isnothing(receipt.publication)
        source=receipt.publication
        available && isnothing(p.source) && !isempty(p.probes) && event==group &&
            source.id==fibre_root(ledger,index.invalid) && source.generation==1 &&
            source.term==ledger.sources[source.id].body.term &&
            event==last(ledger.proofs[source.id]).test || error("Unbacked method publication")
    end
    true
end
