# Diagnostics never become a sample, authorization or training source.
# Keep at most the first failed gate per acquisition window. Its two
# existing operands suffice to rebind the scalar question independently.
const CARDINALITY_REFUSALS=("unseen","nonpast","ungrouped","invalid","prior","overlap","withdrawn")

function refuse_cardinality!(b,ids,operands,gate,j,k,n,reader,reason,ref)
    b.costs.denied=true
    journal=b.service.learning.journal
    branch=journal.cardinality
    haskey(branch,:refusals) || return nothing
    charge_member!(b.service,"profile_gate_"*reason)
    window=haskey(only(journal.active),:seal) ? "review" : "dispatch"
    any(x->x.window==window,branch.refusals) && return nothing
    d=b.connectivity
    pigment=j-1
    # A lazy context may not have paid for this binding. In particular,
    # never start a new component scan following a failed ancestry check.
    bindings=b.contexts isa Vector ? map(id->cardinality_operand(b.contexts[id],d,pigment),ids) : nothing
    detail=(;window,order=b.service.order,reason,ref,gate,operands,indices=ids,d,pigment,k,n,reader,bindings)
    push!(branch.refusals,(;detail...,seal=semantic_hash(detail)))
    return nothing
end

function check_cardinality_refusals(j,active,early,late)
    v=cardinality_gate_version(j)
    if v===0
        any(x->haskey(x,:gate_version) || haskey(x,:refusals),(early,late)) &&
            error("Unexpected gate evidence")
        return
    end
    v===CARDINALITY_GATE_VERSION===early.gate_version===late.gate_version &&
        length(early.refusals)<=1 && length(early.refusals)<=length(late.refusals)<=2 &&
        early.refusals==late.refusals[1:length(early.refusals)] ||
        error("Lost count refusal across windows")
    seen=Set{String}()
    for (i,r) in enumerate(late.refusals)
        r.seal==semantic_hash(Base.structdiff(r,(;seal=nothing))) &&
            r.order===active.sequence && r.window==(i<=length(early.refusals) ? "dispatch" : "review") &&
            r.window ∉ seen && r.reason in CARDINALITY_REFUSALS ||
            error("Rebound count refusal")
        push!(seen,r.window)
        r.d isa Int && r.d in (4,8) && r.pigment isa Int && 0<=r.pigment<16 &&
            r.n===1 && r.k isa Int && r.k>r.n && r.reader in ("distinct_count","count_guard_pattern") &&
            length(r.indices)==2 && all(positive_integer,r.indices) && allunique(r.indices) &&
            issorted(r.gate) && allunique(r.gate) && !isempty(r.gate) && length(r.operands)==2 &&
            all(t->length(t)==2 && t in r.gate,r.operands) || error("Invalid refused count question")
        if !isnothing(r.bindings)
            length(r.bindings)==2 && all(isnothing(x) || (x.scope[2]==first(e) &&
                x.d===r.d && x.pigment===r.pigment) for (x,e) in zip(r.bindings,r.operands)) ||
                error("Rebound refused count operands")
        end
        if r.reason=="withdrawn"
            r.ref in early.parents || error("Unrelated withdrawn count method")
        else
            any(t->r.ref in t,r.gate) || error("Unrelated count gate source")
            order=get(j.frames,r.ref,0)
            ok=r.reason=="unseen" ? order==0 : r.reason=="nonpast" ? order>=r.order :
                0<order<r.order
            ok || error("Wrong order of refused count source")
        end
    end
    return nothing
end
