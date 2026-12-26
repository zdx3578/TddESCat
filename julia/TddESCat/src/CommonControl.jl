"""Purpose-relative control of a learned family of position updates.
All persistent records are ordinary receipt data, never executable closures.
"""
module CommonControl

using ..TddESCat: NativeActionCategory, AdjacentEffects, shortest_slot_path, SLOT_SEARCH_LIMIT, Pixel,
    action_key, click_action, compute_request!, compute_has_value, semantic_hash, color_components, JSON

const A=AdjacentEffects
const Command=A.Command
const Relations=(:center,:same_shape,:aligned,:contact,:same_color,:shape_contact,:shape_alignment)
const Direction8=[(x,y) for x in -1:1 for y in -1:1 if x!=0 || y!=0]

Base.@kwdef mutable struct CommonActionJournal
    live::Union{Nothing,NamedTuple}=nothing
    successes::Dict{Symbol,Vector{String}}=Dict()
    failures::Dict{Any,Vector{String}}=Dict()
    attempted::Set{Any}=Set()
    last::Union{Nothing,NamedTuple}=nothing
    level::Union{Nothing,Int}=nothing
end
const Memory=CommonActionJournal

function center_equal(a,b,axis)
    sum(p->p[axis],a)*length(b)==sum(p->p[axis],b)*length(a)
end

function reference_groups(history,frame,group,moving)
    neighbors=Dict{Int,Set{Pixel}}()
    edges=Set{Int}()
    for p in group,d in Direction8
        q=p.+d
        haskey(history.leader,q) && continue
        checkbounds(Bool,frame,q[2]+1,q[1]+1) || continue
        color=A.pixel(frame,q)
        haskey(moving,color) || continue
        push!(get!(Set{Pixel},neighbors,color),q)
        0 in d && push!(edges,color)
    end
    candidates=NamedTuple[]
    for color in sort!(collect(keys(neighbors)))
        anchors=sort!(collect(neighbors[color]))
        x,y=center_equal(anchors,group,1),center_equal(anchors,group,2)
        same=A.footprint(anchors)==A.footprint(group)
        roles=Symbol[:same_color]
        x && y && push!(roles,:center)
        (x || y) && push!(roles,:aligned)
        color in edges && push!(roles,:contact)
        same && push!(roles,:same_shape)
        push!(candidates,(;color,anchors,roles))
    end
    candidates
end

function occupancy(frame,sites,color)
    findall(p->A.pixel(frame,p)==color,sites)
end

components(q)=get(q,:components,(q,))
role_sizes(q)=hasproperty(q,:components) ? [length(c.start) for c in q.components] : nothing
canonical(q,positions)=A.canonical_roles(positions,role_sizes(q))

function projected_occupancy(q,values)
    [i for c in components(q) for i in eachindex(values) if values[i]==c.color]
end

function reference_present(frame,question)
    all(A.pixel(frame,p)==get(ref,:color,c.color)
        for c in components(question) for ref in c.refs for p in ref.pixels)
end

function site_classes(model,q,positions)
    hasproperty(q,:components) || return nothing
    offset=0
    classes=NamedTuple[]
    for c in q.components
        part=positions[offset+1:offset+length(c.start)]
        push!(classes,(;c.color,start=model.sites[part],targets=model.sites[c.targets]))
        offset+=length(part)
    end
    classes
end

# A counterexample to sufficiency licenses testing one extra relation,
# never treating each constituent as proven. Only a compatible partner
# with independent labelled occupancy can refine the old question.
function refine_goals!(questions,book)
    pending=NamedTuple[]
    for q in questions
        isempty(q.negatives) && continue
        for r in questions
            q.color==r.color && continue
            isdisjoint(q.targets,r.targets) || continue
            q.start==q.targets && r.start==r.targets && continue
            roles=sort!([q,r];by=x->x.color)
            signature=Tuple(c.signature for c in roles)
            isempty(get(book.failures,signature,String[])) || continue
            any(t->t.signature==signature,pending) && break
            start=[i for c in roles for i in c.start]
            targets=[i for c in roles for i in c.targets]
            refs=[ref for c in roles for ref in c.refs]
            reasons=unique!([q.negatives;r.negatives])
            push!(pending,(;color=q.color,components=roles,relation=:joint,relations=[:joint],
                start,targets,refs,signature,rare=q.rare || r.rare,overlap=q.overlap+r.overlap,
                negatives=String[],supported=String[],refined_from=reasons))
            break
        end
    end
    # Already supported independent goals retain precedence.
    at=findfirst(t->isempty(t.supported) || !isempty(t.negatives),questions)
    isempty(pending) || splice!(questions,at:at-1,pending)
    questions
end

include("ShapeQuestions.jl")

# Query templates share the same static neighbours and occupancy. Preserve
# all descriptions, while one actual target never gains several votes.
function goals(history,model,frame;book=Memory())
    moving=Dict{Int,Vector{Int}}()
    for (i,p) in pairs(model.sites)
        push!(get!(Vector{Int},moving,A.pixel(frame,p)),i)
    end
    isempty(moving) && return NamedTuple[]
    classes=Dict{Tuple{Int,Symbol},Vector{Int}}()
    evidence=Dict{Tuple{Int,Int},Vector{Pixel}}()
    for (i,group) in pairs(model.members)
        for (;color,anchors,roles) in reference_groups(history,frame,group,moving)
            evidence[color,i]=anchors
            for role in roles
                push!(get!(Vector{Int},classes,(color,role)),i)
            end
        end
    end
    proposals=NamedTuple[]
    seen=Dict{Tuple{Int,Vector{Int}},Int}()
    rare=minimum(length,values(moving))
    for relation in Relations,color in sort!(collect(keys(moving)))
        targets=get(classes,(color,relation),nothing)
        isnothing(targets) && continue
        start=moving[color]
        length(start)==length(targets) || continue
        key=(color,targets)
        if haskey(seen,key)
            push!(proposals[seen[key]].relations,relation)
            continue
        end
        # The goal is the coincidence of content and bound support.
        # Interchangeable equal-colour contents have no identity label.
        refs=[(;site=i,pixels=evidence[color,i]) for i in targets]
        signature=(color,model.sites[targets])
        negatives=get(book.failures,signature,String[])
        push!(proposals,(;color,start,targets,refs,relation,relations=[relation],
            rare=length(start)==rare,overlap=length(intersect(start,targets)),
            negatives=copy(negatives),signature))
        seen[key]=length(proposals)
    end
    if !any(q->isempty(q.negatives) && q.start!=q.targets,proposals)
        shape_questions!(proposals,history,model,frame,moving,rare,book,seen)
    end
    proposals=map(proposals) do q
        supported=sort!(unique([id for name in q.relations for id in get(book.successes,name,String[])]))
        merge(q,(;supported))
    end
    sort!(proposals;by=q->(!isempty(q.negatives),isempty(q.supported),findfirst(==(q.relation),Relations),
        !q.rare,length(q.start),q.color,first(q.targets)))
    refine_goals!(convert(Vector{NamedTuple},proposals),book)
end

function held_references(frame,question,model)
    reference_present(frame,question) &&
        all(i->all(p->A.pixel(frame,p)==A.pixel(frame,model.sites[i]),model.members[i]),
            eachindex(model.sites))
end

# For a single cycle the destination of just one marked site restricts the
# candidate phases. No intermediate colour configurations need be enumerated.
function phase_solution(start,targets,operation;limit)
    isempty(start) && return nothing
    cycle=findfirst(c->first(start) in c,operation.cycles)
    isnothing(cycle) && return nothing
    order=operation.cycles[cycle]
    all(in(order),start) && all(in(order),targets) || return nothing
    index=Dict(p=>j for (j,p) in pairs(order))
    shifts=sort!([mod(index[t]-index[first(start)],length(order)) for t in targets])
    evaluated=0
    for shift in shifts
        evaluated+=1
        sort!([order[mod1(index[p]+shift,length(order))] for p in start])==sort(targets) || continue
        shift>limit && return nothing
        path=fill(1,shift)
        return (;status="reached",path,paths=isempty(path) ? Vector{Int}[] : [path],states=1,
            expanded=0,generated=0,blocked=0,state_bytes=length(start)*sizeof(Int),evaluated)
    end
    nothing
end

function answer_path(model,question;limit=SLOT_SEARCH_LIMIT,phase=true,context=nothing)
    (;start,targets)=question
    if phase && isnothing(context) && length(model.maps)==1 && !hasproperty(question,:components)
        direct=phase_solution(start,targets,only(model.maps);limit)
        isnothing(direct) || return merge(direct,(method=:phase,))
    end
    laws=[(;model.sites,op.move) for op in model.maps]
    result=shortest_slot_path(model.sites[start],model.sites[targets],laws;limit,measured=true,context,
        classes=site_classes(model,question,start))
    merge(result,(method=:occupancy,))
end

# Determine which extra colour columns are actually required by a guard.
# Transport the queried support backwards under *every* admitted command,
# and only retain values on the resulting invariant subset.
function dependency_projection(history,model,frame,menu,question)
    pixels=Dict(p=>i for (i,group) in pairs(model.members) for p in group)
    required=BitSet()
    external=Pixel[]
    unknown=NamedTuple[]
    fields=BitSet()
    for (i,law) in pairs(model.rules)
        guard=law.guard
        isnothing(guard) && continue
        mask=guard.revision.mask
        dependent=Int[]
        for field in 1:7
            iszero(mask & (1<<(field-1))) && continue
            push!(fields,field)
            if field==4
                push!(dependent,field)
            elseif field>5 && field-5<=length(guard.points)
                p=guard.points[field-5]
                if haskey(pixels,p)
                    push!(required,pixels[p])
                else
                    push!(external,p)
                end
            end
        end
        isempty(dependent) || push!(unknown,(;law=i,fields=dependent))
    end
    for ref in question.refs
        append!(external,ref.pixels)
    end
    inverse=invperm.(getproperty.(model.maps,:move))
    frontier=collect(required)
    for site in frontier,p in inverse
        v=p[site]
        v in required && continue
        push!(required,v)
        push!(frontier,v)
    end
    # Equal colour occupancy is a homomorphism for each full bijection.
    # A changed menu or reference invalidates this proof on execution.
    values=[A.pixel(frame,p) for p in model.sites]
    for (i,op) in pairs(model.maps)
        full=projected_occupancy(question,values[invperm(op.move)])
        full==canonical(question,op.move[question.start]) || error("occupancy does not commute")
        first(model.rules[i].command) in menu || error("unavailable projected action")
    end
    (;occupied=length(question.start),sites=length(model.sites),required=collect(required),fields=collect(fields),
        external=sort!(unique!(external)),menu=sort(collect(menu)),unknown,commutes=true)
end

function prefix_proof(model,question,path;limit=65536)
    evidence=A.path_answers(model.maps,path,question.start,question.targets;limit,sizes=role_sizes(question))
    (;evidence.status,evidence.work,yes=string(evidence.yes),no=string(evidence.no),
        remaining=string(evidence.remaining))
end

include("InverseTiming.jl")
include("GoalPreimages.jl")
include("ControlRelations.jl")
include("ConditionalPlanning.jl")
include("CommonExperiments.jl")
include("CommonCommitments.jl")
include("ContactOffers.jl")
end

const CommonActionJournal=CommonControl.CommonActionJournal
