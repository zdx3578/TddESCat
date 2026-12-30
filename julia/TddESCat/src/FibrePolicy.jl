# A computation can propose changing a frozen consumer's claim. The
# proposal still learns from its own outcomes if the consumer keeps the
# original. This module never grants control and never consumes a grader.
module FibrePolicy
const T=parentmodule(@__MODULE__)
const VERSION=1

function enabled(record)
    isnothing(record) && return false
    haskey(record,"step_review_version") || return false
    record["step_review_version"]===VERSION || error("Unsupported method review")
    true
end

# A fresh operating segment begins after every discontinuity, including a
# skipped action or reset. A mere generation change does not begin one.
function segment(history,plan)
    prev=history.previous
    !isnothing(prev) && prev.event==plan.before && history.sequence+1==plan.sequence ?
        get(prev,:policy_anchor,plan.before) : plan.before
end

# For reuse, the original claim says that the issued value can be reused.
# For protection it says that the required value will hold throughout.
# Preserve the two different falsifiers and never supply a missing result.
function role(c)
    c.purpose in (:reuse,:protection) || error("Non-Boolean method obligation")
    c.answer===nothing || c.answer===0 || c.answer===1 || error("Malformed method prediction")
    c.purpose
end

function compare(paid)
    votes=Dict{Symbol,Tuple{Int,Int}}()
    calls=Set{String}()
    for q in paid
        q.call ∉ calls || error("Repeated method comparison")
        push!(calls,q.call)
        q.actual===0 || q.actual===1 || error("Invalid observed claim")
        q.expect===1 && continue
        q.expect===0 && q.purpose in (:reuse,:protection) || error("Missing claim or type")
        wins,losses=get(votes,q.purpose,(0,0))
        votes[q.purpose]=(wins+(q.actual==0),losses+(q.actual==1))
    end
    [(;purpose=k,wins=votes[k][1],losses=votes[k][2]) for k in sort!(collect(keys(votes)))]
end

# The old invocation is intentionally retired on a counterexample. The
# separately registered fact is an observation, never a grant to use that
# invocation again. Its event, input history and source remain retractable.
function evidence(batch,scope,context)
    scores=compare(batch.paid)
    records=[(x.call,x.purpose,x.expect,x.actual) for x in batch.paid]
    fact=(;batch.event,batch.before,batch.at,scope,context...,scores,records)
    id="method-comparison/"*T.response_digest(fact)
    roots=Set{String}((batch.event,batch.before,context.source,context.anchor))
    for x in batch.paid
        union!(roots,x.events)
    end
    (;context...,scores,id),sort!(collect(roots))
end

function observe!(index,batch,scope,anchor,command,source)
    review,reads=evidence(batch,scope,(;anchor,command,source))
    haskey(index.owners,review.id) && error("Repeated method comparison receipt")
    T.register_consumer!(index,review.id,(;kind=:method_comparison,review);reads)
    merge(batch,(;review))
end

function verify(index,batch,scope,source)
    r=batch.review
    r.source==source && !isempty(r.anchor) && T.GeneratedReads.legal(r.command) ||
        error("Changed method comparison scope")
    expected,reads=evidence(batch,scope,(;r.anchor,r.command,source))
    r==expected && r.id in keys(index.owners) || error("Unbound method comparison")
    entry=index.owners[r.id]
    entry.origin==(;kind=:method_comparison,review=r) &&
        T.revision_edges(index,r.id,entry,reads) || error("Lost method comparison evidence")
    true
end

# Score a complete independently settled group once. Extra members cannot
# outweigh an adverse group. Following any loss a corrected generation
# needs its own separate success. A loss on any member blocks the group.
function assess(batches,anchor,command,source,scope,purpose,excluded,through,invalid,reads)
    correct=wrong=good=bad=withdrawn=0
    witness=nothing
    prior=0
    seen=Set{String}()
    proofs=String[]
    for b in batches
        prior<b.at<through && b.event ∉ seen || error("Repeated or late method comparison")
        push!(seen,b.event)
        prior=b.at
        haskey(b,:review) || continue
        r=b.review
        r.anchor==anchor && r.command==command || continue
        i=findfirst(x->x.purpose===purpose,r.scores)
        isnothing(i) && continue
        if r.id in invalid || b.event in invalid || r.source in invalid || b.before in invalid
            withdrawn+=1
            continue
        end
        row=r.scores[i]
        row.wins>=0 && row.losses>=0 && row.wins+row.losses>0 || error("Empty comparison")
        push!(proofs,r.id)
        push!(reads,b.event,b.before)
        correct+=row.wins
        wrong+=row.losses
        if row.losses>0
            bad+=1
            witness=nothing
        else
            good+=1
            if r.source==source && b.event ∉ excluded
                witness=b.event
            end
        end
    end
    reason=good+bad==0 ? (withdrawn>0 ? :withdrawn : :new) :
        isnothing(witness) ? (bad>0 ? :failed : :dependent) :
        good<=bad || correct<=wrong ? :unproven : bad==0 ? :adopt : :recover
    (;scope,purpose,source,correct,wrong,good,bad,withdrawn,witness,proofs,reason)
end

function propose(history,plan,p,invalid)
    # Only genuine disagreements can displace the original claim.
    anchor=segment(history,plan)
    reads=Set{String}()
    cells=NamedTuple[]
    reserved=Dict{Tuple,Int}()
    slots=zeros(Int,length(p.calls))
    for (i,c) in pairs(p.calls)
        purpose=role(c)
        c.answer===0 || continue
        key=(c.scope,purpose)
        slot=get!(reserved,key) do
            push!(cells,(;c.source,c.scope,purpose,excluded=Set{String}([plan.before,anchor]),
                          represented=Set{String}()))
            length(cells)
        end
        cell=cells[slot]
        cell.source==c.source || error("Mixed method generations")
        if c.id ∉ cell.represented
            push!(cell.represented,c.id)
            t=history.active[c.id]
            union!(cell.excluded,t.events,t.groups,t.teaching,t.dependencies)
        end
        slots[i]=slot
    end
    profiles=NamedTuple[]
    for cell in cells
        records=get(history.fibre.batches,(p.source,cell.scope),())
        check=assess(records,anchor,plan.command,cell.source,cell.scope,cell.purpose,
                     cell.excluded,2plan.sequence,invalid,reads)
        push!(profiles,check)
    end
    selected=Union{Int,Nothing}[]
    for (i,c) in pairs(p.calls)
        adopt=slots[i]>0 && profiles[slots[i]].reason in (:adopt,:recover)
        push!(selected,isnothing(c.answer) ? nothing : adopt ? c.answer : 1)
    end
    (;version=VERSION,anchor,slots,profiles,selected,reads=sort!(collect(reads)))
end

function attach(history,plan,p,invalid)
    policy=propose(history,plan,p,invalid)
    merge(p,(;policy,reads=sort!(union(p.reads,policy.reads))))
end

function permission(index,p)
    a=p.policy
    a.version===VERSION && length(a.slots)==length(a.selected)==length(p.calls) &&
        issubset(a.reads,p.reads) || error("Lost method adoption plan")
    for r in a.profiles,proof in r.proofs
        proof ∉ index.invalid && haskey(index.owners,proof) &&
            index.owners[proof].origin.kind===:method_comparison || error("Stale comparison")
    end
    for (i,c) in pairs(p.calls)
        purpose=role(c)
        slot=a.slots[i]
        if c.answer===0
            1<=slot<=length(a.profiles) || error("Missing method comparison")
            r=a.profiles[slot]
            r.scope==c.scope && r.source==c.source && r.purpose===purpose &&
                a.selected[i]===(r.reason in (:adopt,:recover) ? 0 : 1) ||
                error("Wrong adopted method")
        else
            slot==0 && a.selected[i]===c.answer || error("Unlicensed method replacement")
        end
    end
    true
end

# Only the already paid independent slot can settle a selection. Keep the
# rejected raw program's outcomes and the untouched request on that slot.
function settle(p,uses,available)
    q=p.policy
    n=length(p.calls)
    length(uses)==length(q.selected)==n || error("Lost comparison result")
    opened=unknown=correct=wrong=old=generated=switched=better=worse=0
    for (i,c) in pairs(p.calls)
        u=uses[i]
        u.call==c.call && u.answer===c.answer || error("Substituted method query")
        selected=q.selected[i]
        if isnothing(c.answer)
            u.status===:open && isnothing(u.actual) && isnothing(selected) || error("Open claim spent")
            opened+=1
        elseif isnothing(u.actual)
            u.status===:unknown || error("Missing comparison incorrectly scored")
            unknown+=1
        else
            available && u.actual in (0,1) && selected in (c.answer,1) &&
                u.status===(u.actual==c.answer ? :supported : :refuted) || error("Unbound comparison")
            correct+=selected==u.actual
            wrong+=selected!=u.actual
            old+=u.actual==1
            generated+=c.answer==u.actual
            if selected!=c.answer
                switched+=1
                better+=selected==u.actual
                worse+=selected!=u.actual
            end
        end
    end
    n==opened+unknown+correct+wrong && better+worse==switched &&
        correct-generated==better-worse || error("Inconsistent comparison")
    (;opportunities=n,opened,unknown,correct,wrong,old,generated,switched,better,worse,
      net_original=correct-old,net_generated=correct-generated)
end
end
