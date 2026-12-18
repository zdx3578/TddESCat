"""Offer a single test of an unobserved input of a just witnessed permutation.

This is a request for evidence. The observation of all destinations stays in
the frozen transition ticket. One changed destination represents the request
in arbitration so copying its other ports cannot purchase additional votes.
"""
function endpoint_repetition(candidate,trial,before_ref)
    hasproperty(trial,:slot_program) && !isnothing(before_ref) && candidate.phase==0 &&
        trial.joint_applicable && !candidate.restricted && isnothing(trial.transfer) &&
        trial.scope==:hypothesis && candidate.version==trial.version && !trial.supported_here &&
        trial.signature ∉ candidate.checked && !haskey(candidate.observed,trial.signature) || return nothing
    ports=trial.expected.ports
    n=length(ports)
    # A permutation may have disjoint cycles with a large joint period. Only
    # admit one bounded local experiment for the current member population.
    0<length(candidate.observed)<n && before_ref in values(candidate.observed) || return nothing
    trial.expected.total==trial.expected.known==n &&
        all(p->length(p.sources)==1 && !isnothing(p.expected),ports) || return nothing
    target=Int[only(p.sources) for p in ports]
    isperm(target) || return nothing
    input=Int[ports[i].expected for i in invperm(target)]
    semantic_hash(input)==trial.signature || return nothing
    changed=findfirst(i->input[i]!=ports[i].expected,eachindex(input))
    isnothing(changed) && return nothing
    return (;before=before_ref,definition=trial.key,trial.version,trial.signature,
        program=trial.slot_program,boxes=[p.box for p in ports],target,input,
        observed=sort!([(sig,event) for (sig,event) in candidate.observed]),
        variable=slot_variable(ports,changed,-1))
end

function endpoint_repetitions(memory,trials,before_ref)
    requests=Dict{Tuple,NamedTuple}()
    for t in trials
        hasproperty(t,:slot_program) && isnothing(t.transfer) || continue
        q=endpoint_repetition(memory.candidates[t.key],t,before_ref)
        isnothing(q) && continue
        key=(q.variable,t.key,t.version)
        requests[key]=q
    end
    return requests
end

function repetition_offer(requests,models,variable)
    for m in models
        q=get(requests,(variable,m.definition,m.version),nothing)
        isnothing(q) || return q
    end
    return nothing
end
