module FiniteFeedback
include("v22_finite_lineage.jl")
const F=FiniteLineage
const T=F.T
const N=F.N

shape(program,key)=T.finite_pattern(program.language,program.sig.inputs,key)

# Each test mutes one subscription after the actual lack of an answer.
# Never infer a missing class from the full truth table or the game name.
function notifications(proof,r)
    ids=Vector{Int}[]
    for key in keys(r.counts)
        isnothing(T.execute_finite(proof.program,key)) || continue
        id=shape(proof.program,key)
        id in ids || push!(ids,id)
    end
    sort!(ids)
end

function consume!(k,r,p)
    requests=[(;reader,selected=collect(ports),arguments=(;r.decision))
        for (reader,ports) in T.PORTFOLIO_CALLERS]
    batch=T.apply_finite_counts!(k,p.definition,F.scope,r.at,r.before,r.command,requests,r.counts;reads=[r.event])
    batch.status==:read && all(u->haskey(k.constructions.capability_uses,u.receipt.id),batch.uses) ||
        error("missing reader")
    totals=T.portfolio_totals(p.program,[u.value.counts for u in batch.uses])
    open=[u.value.missing for u in batch.uses]
    (;p.definition,p.sources,batch.needed,open,totals,closed=iszero.(open))
end

function withhold(k,proof,row,id)
    kept=filter(pair->shape(proof.program,first(pair))!=id,row.counts)
    0<=length(kept)<length(row.counts) || error("nothing was suppressed")
    arm=deepcopy(k)
    isempty(kept) || F.append_observation!(arm,merge(row,(;counts=kept)))
    arm
end

function trace(rows)
    k=T.OnlineKnowledge()
    trials=NamedTuple[]
    tracking=NamedTuple[]
    calls=NamedTuple[]
    for r in rows
        proof=T.portfolio_proof(k,r.at)
        if isnothing(proof.definition)
            release=F.append_observation!(k,r)
            push!(calls,(;r.at,r.event,paid=nothing,after=release.definition))
            continue
        end
        paid=consume!(k,r,proof)
        # The shadow and the original see the same commands and all later
        # responses. The first recurrence teaches the shadow, after payment.
        filter!(tracking) do path
            (;arm,test)=path
            old=T.portfolio_proof(arm,r.at)
            alt=consume!(arm,r,old)
            after=F.append_observation!(arm,r)
            n=sum(v for (key,v) in r.counts if shape(proof.program,key)==test.shape;init=0)
            push!(test.later,(;r.at,r.event,positions=n,paid=alt,after=after.definition))
            n==0
        end
        missing=notifications(proof,r)
        for id in missing
            n=sum(v for (key,v) in r.counts if shape(proof.program,key)==id)
            arm=withhold(k,proof,r,id)
            changed=T.portfolio_proof(arm,r.at+1)
            test=(;r.at,r.event,shape=id,positions=n,muted=changed.definition,later=NamedTuple[])
            push!(trials,test)
            push!(tracking,(;arm,test))
        end
        release=F.append_observation!(k,r)
        push!(calls,(;r.at,r.event,paid,after=release.definition))
    end
    (;calls,trials)
end

function run(dir)
    input=T.parse_json(read(joinpath(dir,"inputs.json"),String))
    input["schema"]===1 && input["binding"]["inputs"]==T.program_digest(input["rows"]) ||
        error("changed notification stream")
    rows=F.packet.(input["rows"])
    all(diff(getproperty.(rows,:at)) .> 0) && allunique(getproperty.(rows,:event)) ||
        error("unordered observations")
    result=trace(rows)
    path=joinpath(dir,"feedback.json")
    ispath(path) && error("output exists")
    open(path,"w") do io
        T.JSON.json(io,(;binding=input["binding"],result...))
    end
    println(path," trials=",length(result.trials))
    flush(stdout)
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        foreach(run,ARGS)
    end
end
end
