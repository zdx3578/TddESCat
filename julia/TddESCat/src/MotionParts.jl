# Independent member observations survive a rejection of the enclosing
# footprint. Observing the same pigments alone is insufficient to bind them.
function component_shapes(cells,colors)
    all(c->haskey(cells,c),colors) || return nothing
    [[p.-first(cells[c]) for p in cells[c]] for c in colors]
end

include("PartCoordinates.jl")

function decompose(model,cells,commands,invalid,start,mode;refine_parts=true)
    model.seed.kind=="union" || return nothing
    valid=[r for r in model.pieces if r.slot>=start && r.event ∉ invalid]
    isempty(valid) && return nothing
    positive=Int[r.slot for r in valid if allequal(r.parts)]
    negative=Int[r.slot for r in valid if !allequal(r.parts)]
    shapes=component_shapes(cells,model.seed.colors)
    applicable=[r for r in valid if r.shapes==shapes]
    hypotheses=NamedTuple[]
    for command in commands
        peers=[r for r in applicable if r.command==command]
        isempty(peers) && continue
        steps=unique(r.parts for r in peers)
        conditional=allequal(allequal(r.parts) for r in peers) ? allequal(first(peers).parts) : nothing
        parts=length(steps)==1 ? only(steps) : nothing
        if isnothing(parts) && refine_parts && mode ∉ ("no_failure","no_discovery","no_retention")
            updated=part_refinement(model,peers,cells,command,conditional)
            if updated.refinement.ref ∉ invalid && updated.refinement.source ∉ invalid
                push!(hypotheses,updated)
                continue
            end
        end
        push!(hypotheses,(;command,slots=[r.slot for r in peers],conditional,parts))
    end
    unconditional=isempty(negative) || mode=="no_failure"
    (;positive,negative,unconditional,hypotheses)
end

function component_outcome(plan,command,parts)
    isnothing(plan) && return nothing
    call=findfirst(p->p.command==command,plan.hypotheses)
    known=all(!isnothing,parts)
    observed=known ? allequal(parts) : nothing
    same=known && plan.unconditional ? observed : nothing
    p=isnothing(call) ? nothing : plan.hypotheses[call]
    coupled=!known || isnothing(p) || isnothing(p.conditional) ? nothing : p.conditional==observed
    separate=!known || isnothing(p) || isnothing(p.parts) ? nothing : p.parts==parts
    result=(;parts,observed,same,coupled,separate)
    if !isnothing(p) && hasproperty(p,:refinement)
        return merge(result,(;refined=revised_outcome(p,known,parts,coupled,separate)))
    end
    result
end
