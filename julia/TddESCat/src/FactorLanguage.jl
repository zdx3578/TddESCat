# An unavailable observation cannot be supplied by another Boolean term.
# For one free member axis our pure operations preserve the member's bit
# vector and the SET of bit vectors in its table. A pair in the same
# fibre with opposite targets is therefore a proof of non-expressibility.
function indistinguishable(examples)
    seen=Dict{Tuple,Tuple{Int,Int,Bool}}()
    classes=Dict{Set{Tuple},Int}()
    for (j,e) in pairs(examples)
        (;view,truth)=e.sample
        all(==(1),view.headers) || error("A different carrier needs a different test")
        members=Tuple[Tuple(v[i] for v in view.inputs) for i in eachindex(truth)]
        domain=get!(classes,Set{Tuple}(members),length(classes)+1)
        for i in eachindex(members)
            a,b,answer=get!(seen,(domain,members[i]),(j,i,truth[i]))
            answer!=truth[i] && return [(a,b),(j,i)]
        end
    end
    Tuple{Int,Int}[]
end

# Positive operands bind to the current producer's observable output ports.
# Negative operands walk consecutive covers of the *public input* prefix.
# The wire contains no addresses, source names, output labels or colours.
function earlier_value(d,slot,offset,k)
    offset<0 && 0<slot+offset<=length(d.samples) || error("Unavailable predecessor")
    value=D.read_at(d,slot,(-offset,k))
    value==D.OMIT && error("Unobserved predecessor")
    value
end

function reading(d,sites,slot,values,port)
    function operand(i)
        i>0 && return values[i]
        Int[earlier_value(d,slot,i,k) for k in sites]
    end
    BitVector(operand(first(port)) .== operand(last(port)))
end

# Stream observed pairs until one projection first ceases to be functional.
# A violation separates the two required labels by a pullback. No Cartesian
# product of earlier frames, programs, colours or addresses is built.
function separating_port(d,examples,sites,core,limit)
    first_seen=(Dict{Int,Tuple{Int,Int}}(),Dict{Int,Tuple{Int,Int}}())
    width=length(first(examples).raw)
    function value(j,i,p)
        e=examples[j]
        p>0 && return Int(e.raw[p][i])
        earlier_value(d,e.at÷2,p,sites[i])
    end
    scanned=0
    for p in Iterators.flatten((1:width,-1:-1:-limit))
        scanned+=1
        a,b=map(pair->value(pair...,p),core)
        for (map_,x,y) in ((first_seen[1],a,b),(first_seen[2],b,a))
            prior,q=get!(map_,x,(y,p))
            prior==y && continue
            return (;port=(q,p),scanned)
        end
    end
    (;port=nothing,scanned)
end

struct ObservationUse
    kind::Symbol
    origin::String
    d::Any
    sites::Vector{Int}
    previous::NamedTuple
end

function T.search_step!(k,s,e::ObservationUse)
    d=e.d
    (;examples,obstruction)=e.previous
    s.phase==:before && s.prefix==e.origin && !isempty(obstruction) &&
        live(e.previous,k.dependencies.invalid) &&
        all(x->0<x.at÷2<length(s.permissions) &&
            first(x.roots)==s.permissions[x.at÷2+1],examples) ||
        error("An unconfirmed operation cannot teach a new reading")
    limit=isnothing(d) ? 0 : minimum(t.at÷2 for t in examples)-1
    result=separating_port(d,examples,e.sites,obstruction,limit)
    isnothing(result.port) && return (;result...,columns=BitVector[])
    columns=BitVector[reading(d,e.sites,t.at÷2,t.raw,result.port) for t in examples]
    split=Int[columns[j][i] for (j,i) in obstruction]
    answers=Int[1+examples[j].sample.truth[i] for (j,i) in obstruction]
    T.goal_authority_active()
    witness=only(N.structure_factors!(N.CHANNEL[],[(;columns=[split],answers,query=[last(split)])]))
    isnothing(witness.conflict) && witness.factor[witness.projection]==answers &&
        witness.support==[2] && split[1]!=split[2] || error("Unverified separating read")
    (;result...,columns)
end

function refine_view(view,extra)
    isempty(extra) && return view
    inputs=BitVector[view.inputs;extra]
    merge(view,(;inputs,headers=ones(Int,length(inputs)),roles=collect(eachindex(inputs))))
end

function language(k,d,x,snap,prior)
    isnothing(prior) && return nothing
    ports=copy(prior.ports)
    if !isnothing(d) && (!isempty(ports) || !isempty(prior.obstruction))
        d.before==snap.prefix && d.anchor==snap.anchor && D.source_ids(d)==snap.permissions ||
            error("Detached observation history")
    end
    isempty(ports) && isempty(prior.obstruction) && return nothing
    proof=nothing
    if !isempty(prior.obstruction) && !prior.blocked
        event=ObservationUse(:before_use,snap.prefix,d,x.sites,prior)
        proof=T.advance_search!(k,snap,event)
        isnothing(proof.port) || push!(ports,proof.port)
    end
    slot=length(snap.permissions)
    maxlag=isempty(ports) ? 0 : maximum(p->max(0,-minimum(p)),ports)
    if maxlag>0
        isnothing(d) && error("Missing public history")
        incidence=T.ExperimentSearch.derive_order(N.CHANNEL[],slot)
        all(i->incidence.input[i]==i-1,2:slot) || error("Unproved predecessor")
    end
    columns=BitVector[reading(d,x.sites,slot,x.images,p) for p in ports]
    (;ports,proof,columns)
end

function refined_examples(examples,extension)
    if isnothing(extension) || isnothing(extension.proof) || isnothing(extension.proof.port)
        return copy(examples)
    end
    columns=extension.proof.columns
    length(columns)==length(examples) || error("Partial reconstruction of paid members")
    NamedTuple[merge(t,(;sample=T.relation_example(refine_view(t.sample.view,[c]),1,t.sample.truth)))
        for (t,c) in zip(examples,columns)]
end
