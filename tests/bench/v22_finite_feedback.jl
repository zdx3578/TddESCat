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
    # Collapse to visible pairs before planning. Third coordinates become
    # available only after the scope has been decided.
    visible=Dict{Tuple{Int,Int},Int}()
    for ((a,b,_),n) in r.counts
        visible[a,b]=get(visible,(a,b),0)+n
    end
    weights=Dict{Tuple{Int,Int},Int}()
    program=p.program
    for (ab,n) in visible
        prefix=Tuple(T.finite_pattern(program.language,program.sig.inputs[1:2],ab))
        weights[prefix]=get(weights,prefix,0)+n
    end
    groups=NamedTuple[]
    needed=zeros(Int,length(T.PORTFOLIO_CALLERS))
    for key in sort!(collect(keys(weights)))
        plans=[T.finite_read_plan(program,collect(key),collect(ports)) for (_,ports) in T.PORTFOLIO_CALLERS]
        for (i,plan) in pairs(plans)
            isempty(plan.needed) || (needed[i]+=weights[key])
        end
        push!(groups,(;key,weights=weights[key],plans))
    end
    scores=T.portfolio_values(program,groups,r.counts)
    input=T.program_digest(sort!([[key...,n] for (key,n) in r.counts]))
    closed=Bool[]
    for (i,(reader,ports)) in pairs(T.PORTFOLIO_CALLERS)
        args=(;r.decision,positions=needed[i],input)
        use=T.call_finite!(k,p.definition,F.scope,reader,r.at,r.before,r.command,args,collect(ports);reads=[r.event]) do query
            (;counts=scores.totals[query.selected],missing=scores.open[i])
        end
        use.status==:read && haskey(k.constructions.capability_uses,use.receipt.id) || error("missing reader")
        push!(closed,iszero(use.value.missing))
    end
    (;p.definition,p.sources,needed,scores.open,scores.totals,closed)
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
