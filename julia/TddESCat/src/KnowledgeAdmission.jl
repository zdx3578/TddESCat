# External material can license a narrow computation, a conditional
# consequence, a prior, or a question. No entry can grant a world action.
const KNOWLEDGE_RIGHTS=(theorem=:deduction,program=:computation,experience=:prior,advice=:question)

mutable struct KnowledgeAdmissions
    index::DependencyIndex
    latest::Dict{Tuple{Symbol,String},NamedTuple}
end
KnowledgeAdmissions(index=DependencyIndex())=KnowledgeAdmissions(index,Dict())

knowledge_source(kind,locator,version,acquired,definition;options...)=
    declare_knowledge(kind,locator,version,acquired,response_digest(definition);options...)

function declare_knowledge(kind,locator,version,acquired,definition;
                          premises,inputs,output,effect=:pure,groups=(),distance=nothing,parents=())
    definition isa String && occursin(r"^[0-9a-f]{64}\z",definition) &&
        kind isa Symbol && hasproperty(KNOWLEDGE_RIGHTS,kind) && locator isa String && !isempty(locator) &&
        version isa Int && version>0 && acquired isa Int && acquired>=0 && effect===:pure &&
        output isa Symbol && !isempty(String(output)) && all(x->x isa Symbol,inputs) && allunique(inputs) &&
        !isempty(premises) && allunique(premises) && all(x->x isa Symbol,premises) &&
        all(x->x isa String && !isempty(x),parents) && allunique(parents) &&
        all(x->x isa String && !isempty(x),groups) && allunique(groups) ||
        throw(ArgumentError("Invalid knowledge declaration"))
    kind==:program && isempty(inputs) && throw(ArgumentError("Missing program interface"))
    if kind==:experience
        !isempty(groups) && distance isa Int && distance>=0 || throw(ArgumentError("Missing prior provenance"))
    elseif !isempty(groups) || !isnothing(distance)
        throw(ArgumentError("Unexpected empirical authority"))
    end
    purpose=getproperty(KNOWLEDGE_RIGHTS,kind)
    body=(;kind,locator,version,acquired,definition,purpose,
        premises=Tuple(premises),inputs=Tuple(inputs),output,effect,
        groups=Tuple(sort!(collect(String,groups))),distance,parents=Tuple(sort!(collect(String,parents))))
    return (;body,id="knowledge-source/"*response_digest(body))
end

function install_knowledge!(book,article)
    b=article.body
    canonical=declare_knowledge(b.kind,b.locator,b.version,b.acquired,b.definition;
        b.premises,b.inputs,b.output,b.effect,b.groups,b.distance,b.parents)
    canonical===article || throw(ArgumentError("Changed declaration"))
    key=(b.kind,b.locator)
    old=get(book.latest,key,nothing)
    index=book.index
    deps=String[b.parents...;b.groups...]
    isdisjoint([article.id;deps],index.invalid) || throw(ArgumentError("Withdrawn source or evidence"))
    for p in b.parents
        haskey(index.owners,p) || throw(ArgumentError("Missing source premise"))
        origin=index.owners[p].origin
        if origin.kind===:knowledge_source
            at=origin.article.body.acquired
            purpose=origin.article.body.purpose
        elseif origin.kind===:knowledge_use
            at=origin.body.at
            purpose=origin.body.purpose
        else
            throw(ArgumentError("Undeclared source premise"))
        end
        at<=b.acquired || throw(ArgumentError("Later source premise"))
        purpose===:question && b.kind!==:advice && throw(ArgumentError("Suggestion used as evidence"))
        b.kind===:theorem && purpose!==:deduction && throw(ArgumentError("Unsupported theorem"))
    end
    if !isnothing(old)
        old==article && return article.id
        old.body.version<b.version && old.body.acquired<=b.acquired ||
            throw(ArgumentError("Stale or ambiguous source version"))
        # Reject a replacement resting on a proof it would itself retire.
        stack=copy(deps)
        seen=Set{String}()
        while !isempty(stack)
            p=pop!(stack)
            p in seen && continue
            push!(seen,p)
            p==old.id && throw(ArgumentError("Circular source replacement"))
            haskey(index.owners,p) && append!(stack,index.owners[p].reads)
        end
        invalidate_dependents!(index,(old.id,))
    end
    register_consumer!(index,article.id,(;kind=:knowledge_source,article);reads=deps)
    book.latest[key]=article
    return article.id
end

include("DependencyImpact.jl")

# Only the trusted local adapter supplies the premise checker and consumer.
# Article data never supplies executable code. Validate the entire request
# first, and check liveness again before making its result available.
function read_knowledge!(apply,book,article,definition,query;
                         purpose,reader,at,inputs,output,verify,reads=(),groups=())
    b=article.body
    denied(why)=(;status=why,value=nothing,receipt=nothing)
    b.purpose===purpose && b.inputs===Tuple(inputs) && b.output===output ||
        return denied(:wrong_use)
    at isa Int && at>=b.acquired || return denied(:future_source)
    index=book.index
    current=get(book.latest,(b.kind,b.locator),nothing)
    current==article && b.definition==response_digest(definition) || return denied(:changed_source)
    reader isa String && !isempty(reader) && all(r->r isa String && !isempty(r),reads) ||
        return denied(:missing_reader)
    all(g->g isa String && !isempty(g),groups) && allunique(groups) || return denied(:missing_group)
    b.kind==:experience && (isempty(groups) || !isdisjoint(groups,b.groups)) && return denied(:shared_source)
    live=sort!(unique(String[article.id;collect(reads);collect(groups)]))
    article.id=="knowledge-source/"*response_digest(b) &&
        isdisjoint(live,index.invalid) && knowledge_authorized(index,article,at,live) ||
        return denied(:withdrawn)
    argument=response_digest(query)
    witnesses=verify(query)
    witnesses isa NamedTuple && keys(witnesses)==b.premises && all(x->x===true,values(witnesses)) ||
        return denied(:missing_premise)
    response_digest(query)==argument || error("Premise check changed a frozen request")
    current==get(book.latest,(b.kind,b.locator),nothing) && isdisjoint(live,index.invalid) &&
        knowledge_authorized(index,article,at,live) ||
        return denied(:withdrawn)
    result=apply(query)
    response_digest(query)==argument || error("Knowledge consumer changed a frozen request")
    current==get(book.latest,(b.kind,b.locator),nothing) && isdisjoint(live,index.invalid) &&
        knowledge_authorized(index,article,at,live) ||
        return denied(:withdrawn)
    body=(;source=article.id,b.version,reader,at,purpose,argument,answer=response_digest(result),reads=live)
    id="knowledge-use/"*response_digest(body)
    id in index.invalid && return denied(:withdrawn)
    if haskey(index.owners,id)
        isnothing(knowledge_registration(index,id,at,nothing)) && return denied(:withdrawn)
    else
        register_consumer!(index,id,(;kind=:knowledge_use,body);reads=live)
        id in index.invalid && return denied(:withdrawn)
    end
    # A caller must not be able to mutate the owner's dependency record.
    return (;status=:read,value=result,receipt=(;body...,reads=copy(live),id))
end
