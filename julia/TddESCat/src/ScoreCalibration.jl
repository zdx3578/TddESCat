"""Prospective calibration of an existing score, with deterministic replay.
Only the continuous part of the computation enters the reverse pass.
"""
module ScoreCalibration
import ..TddESCat as T
const Command=T.DirectionalConditions.Command
const Weights=Dict{String,Float64}
const Feature=Pair{String,Float64}
const Edge=Pair{Int,Float64}

struct Input
    label::String
    source::String
    score::Float64
    terms::Vector{Feature}
    dependencies::Vector{String}
end

function input(label,source,score;terms=Feature[],dependencies=String[])
    all(x->x isa String && !isempty(x),(label,source)) &&
        all(x->x isa String && !isempty(x),dependencies) ||
        throw(ArgumentError("Unbound score"))
    x=Float64(score)
    edges=sort!(Feature[terms...])
    isfinite(x) && all(p->!isempty(first(p)) && isfinite(last(p)),edges) ||
        throw(ArgumentError("Non-finite or unnamed score"))
    Input(label,source,x,edges,sort!(unique([source;collect(dependencies)])))
end

# Shared parameter and product nodes, distinct uses. At the discrete
# choice of feature, member or label there is deliberately no parent.
struct Tape
    values::Vector{Float64}
    parents::Vector{Vector{Edge}}
    parameters::Dict{String,Int}
    products::Dict{Tuple{String,Float64},Int}
end
Tape()=Tape(Float64[],Vector{Edge}[],Dict(),Dict())

function node!(t,x,parents)
    isfinite(x) || throw(ArgumentError("Score overflow"))
    push!(t.values,x)
    push!(t.parents,parents)
    length(t.values)
end
function product!(t,weights,name,x)
    get!(t.products,(name,x)) do
        i=get!(t.parameters,name) do
            node!(t,get(weights,name,0.0),Edge[])
        end
        node!(t,x*t.values[i],Edge[i=>x])
    end
end

function forward(inputs,weights)
    isempty(inputs) && throw(ArgumentError("No calibrated outcome"))
    t=Tape()
    uses=Dict{String,Vector{Int}}()
    for row in inputs
        edges=Edge[]
        for (name,x) in row.terms
            push!(edges,product!(t,weights,name,x)=>1.0)
        end
        s=row.score+sum(e->t.values[first(e)],edges;init=0.0)
        i=node!(t,s,edges)
        push!(get!(uses,row.label,Int[]),i)
    end
    labels=sort!(collect(keys(uses)))
    outputs=map(labels) do k
        # Mean per distinct source, one softmax class per observable outcome.
        indices=uses[k]
        d=1.0/length(indices)
        node!(t,sum(i->t.values[i]*d,indices),Edge[i=>d for i in indices])
    end
    logits=t.values[outputs]
    logs=T.normalized_log_weights(Dict(zip(labels,logits)))
    logp=Float64[logs[k] for k in labels]
    all(isfinite,logp) || throw(ArgumentError("Invalid log distribution"))
    (;t,labels,outputs,logits,logp,probabilities=exp.(logp))
end

function backward(f,observed)
    index=findfirst(==(observed),f.labels)
    isnothing(index) && throw(ArgumentError("Uncovered result"))
    t=f.t
    seed=copy(f.probabilities)
    seed[index]-=1
    delta=zeros(length(t.values))
    delta[f.outputs].=seed
    for i in reverse(eachindex(delta))
        for (j,d) in t.parents[i]
            delta[j]+=delta[i]*d
        end
    end
    gradient=Weights(k=>delta[i] for (k,i) in t.parameters)
    all(isfinite,values(gradient)) || throw(ArgumentError("Non-finite gradient"))
    (;gradient,seed,loss=-f.logp[index],brier=sum(abs2,seed),
        correct=f.labels[argmax(f.logits)]==observed,confidence=maximum(f.probabilities))
end

struct Update
    event::String
    group::String
    origin::String
    inputs::Vector{Input}
    observed::String
    rate::Float64
    weights::Weights
end

mutable struct Model
    initial::Weights
    parameters::Weights
    rate::Float64
    version::Int
    history::Vector{Update}
    invalid::Set{String}
    events::Set{String}
    owned::Set{String}
    groups::Set{Tuple{String,String}}
    closed::Set{Tuple{String,String}}
end

function Model(;rate=0.125,initial=Weights())
    p=Weights(initial)
    rate=Float64(rate)
    all(k->!isempty(k),keys(p)) && all(isfinite,values(p)) && isfinite(rate) && rate>0 ||
        throw(ArgumentError("Invalid score parameters"))
    Model(p,copy(p),rate,0,Update[],Set(),Set(),Set(),Set(),Set())
end

# Preserve exact Float64 values, input order and provenance in the ticket.
record(row)=(row.label,row.source,bitstring(row.score),
    [(k,bitstring(x)) for (k,x) in row.terms],row.dependencies)
identifier(d)=T.semantic_hash([(k,bitstring(d[k])) for k in sort!(collect(keys(d)))])
seal(data,inputs)=T.semantic_hash((data,record.(inputs)))

function prepare(model,prefix,scope,command,menu,candidates)
    command isa Command && all(x->x isa Command && (T.GeneratedReads.legal(x) || x==(7,-1,-1)),menu) &&
        allunique(menu) && prefix isa String && scope isa String && !isempty(prefix) && !isempty(scope) ||
        throw(ArgumentError("Invalid comparison"))
    eligible=command in menu && T.GeneratedReads.legal(command)
    unique_inputs=Dict{Tuple{String,String},Input}()
    for row in candidates
        eligible || break
        isdisjoint(row.dependencies,model.invalid) || continue
        key=(row.label,row.source)
        existing=get!(unique_inputs,key,row)
        record(existing)==record(row) || throw(ArgumentError("Conflicting source in one forecast"))
    end
    inputs=Input[deepcopy(unique_inputs[k]) for k in sort!(collect(keys(unique_inputs)))]
    status=!eligible ? :unavailable : isempty(inputs) ? :uncovered : :frozen
    f=isempty(inputs) ? nothing : forward(inputs,model.parameters)
    labels=isnothing(f) ? String[] : f.labels
    probabilities=isnothing(f) ? Float64[] : f.probabilities
    data=(;prefix,scope,command,menu=collect(menu),model.version,parameters=identifier(model.parameters),
          rate=bitstring(model.rate),state=String(status),labels,forecast=bitstring.(probabilities))
    (;data,inputs,seal=seal(data,inputs),probabilities,status)
end

function descent(inputs,parameters,observed,rate)
    f=forward(inputs,parameters)
    result=backward(f,observed)
    updated=copy(parameters)
    for (k,v) in result.gradient
        updated[k]=get(parameters,k,0.0)-rate*v
    end
    all(isfinite,values(updated)) || throw(ArgumentError("Non-finite update"))
    (;updated,result)
end

function pullback_scores!(model,ticket,prefix,sent,echo,event::String,group::String,actual;
                          comparable=true,enabled=true)
    (;data,inputs)=ticket
    comparable isa Bool && enabled isa Bool && data.prefix==prefix && !isempty(event) && event!=prefix && !isempty(group) &&
        sent isa Command && echo isa Command && sent==echo &&
        (isnothing(actual) || actual isa String && !isempty(actual)) &&
        seal(data,inputs)==ticket.seal && String(ticket.status)==data.state &&
        bitstring.(ticket.probabilities)==data.forecast || throw(ArgumentError("Invalid score receipt"))
    ticket.status==:unavailable && return (;status=:unavailable)
    sent in data.menu || throw(ArgumentError("Command outside frozen menu"))
    sent==data.command || return (;status=:not_sent)
    event in model.events && return (;status=:repeated_event)
    (data.prefix,data.scope) in model.closed && return (;status=:repeated_use)
    if (data.scope,group) in model.groups
        push!(model.events,event)
        push!(model.closed,(data.prefix,data.scope))
        return (;status=:repeated_group)
    end
    data.version==model.version && data.parameters==identifier(model.parameters) &&
        data.rate==bitstring(model.rate) || throw(ArgumentError("Stale score generation"))
    status=(event in model.invalid || group in model.invalid) ? :withdrawn :
        !comparable ? :incomparable : isnothing(actual) ? :missing :
        any(r->event in r.dependencies || group in r.dependencies,inputs) ? :same_source :
        isempty(inputs) ? :uncovered : actual ∉ data.labels ? :coverage_gap :
        !enabled ? :disabled : :updated
    step=status==:updated ? descent(inputs,model.parameters,actual,model.rate) : nothing
    push!(model.events,event)
    push!(model.closed,(data.prefix,data.scope))
    isnothing(step) && return (;status)
    push!(model.owned,event)
    push!(model.groups,(data.scope,group))
    push!(model.history,Update(event,group,data.scope,deepcopy(inputs),actual,model.rate,model.parameters))
    model.parameters=step.updated
    model.version+=1
    (;status,step.result...,model.version)
end

function withdraw!(model::Model,roots)
    !isempty(roots) && all(r->r isa String && !isempty(r),roots) ||
        throw(ArgumentError("Missing withdrawn scores"))
    bad=union(model.invalid,roots)
    bad==model.invalid && return (;removed=String[],replayed=String[])
    valid(u)=u.event ∉ bad && u.group ∉ bad && all(x->isdisjoint(x.dependencies,bad),u.inputs)
    first_invalid=findfirst(!valid,model.history)
    removed=String[]
    replayed=String[]
    if !isnothing(first_invalid)
        history=model.history[1:first_invalid-1]
        p=model.history[first_invalid].weights
        for u in @view model.history[first_invalid:end]
            if valid(u)
                step=descent(u.inputs,p,u.observed,u.rate)
                push!(history,Update(u.event,u.group,u.origin,u.inputs,u.observed,u.rate,p))
                p=step.updated
                push!(replayed,u.event)
            else
                push!(removed,u.event)
            end
        end
        model.parameters=p
        model.history=history
    end
    model.version+=1
    model.invalid=bad
    (;removed,replayed)
end
end
