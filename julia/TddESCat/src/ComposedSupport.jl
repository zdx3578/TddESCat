# One homogeneous source role can overwrite several different pre-existing
# colours. Learn a single displacement first, then partition its image on the
# actual predecessor. No part may survive an incomplete parent binding.
function partition_image(view,rule,term)
    palette=term.palette
    length(palette)>1 && issorted(palette) && allunique(palette) &&
        rule.input_color in palette && rule.query_color ∉ palette &&
        rule.operation==("copy",-term.dx,-term.dy) && !rule.total && length(rule.selectors)==1 ||
        throw(ArgumentError("Invalid image partition"))
    observed=Set{Int}()
    targets=Set{Pixel}()
    for group in view.groups
        first(group)[3]==rule.query_color || continue
        canonical_bytes(shape_template(group))==term.shape || continue
        for (x,y,_) in group
            point=(x+term.dx,y+term.dy)
            color=screen_color(view.frame,point)
            color in palette || return Set{Pixel}()
            push!(observed,color)
            color==rule.input_color && push!(targets,point)
        end
    end
    return length(observed)==length(palette) ? targets : Set{Pixel}()
end

function synthesize_partition_images(before,after,changes,pending)
    composites=JointSupportTransform[]
    isempty(pending) && return composites
    outputs=Dict{Int,Vector{Int}}()
    for ((old,new),points) in changes
        isempty(points) || push!(get!(Vector{Int},outputs,new),old)
    end
    colors=Set(new for (new,old) in outputs if length(old)>1 &&
        any(c->any(p->p in pending,changes[(c,new)]),old))
    isempty(colors) && return composites
    shapes=Dict{Int,Dict{String,Vector{Pixel}}}()
    for group in before.groups
        new=Int(first(group)[3])
        new in colors || continue
        forms=get!(Dict{String,Vector{Pixel}},shapes,new)
        source=get!(Vector{Pixel},forms,canonical_bytes(shape_template(group)))
        append!(source,((x,y) for (x,y,_) in group))
    end
    for new in sort!(collect(keys(shapes)))
        palette=sort!(outputs[new])
        goal=Set(p for old in palette for p in changes[(old,new)])
        corner=anchor(goal)
        for (shape,source) in sort!(collect(shapes[new]);by=first)
            length(source)==length(goal) || continue
            dx,dy=corner.-anchor(source)
            all(p->(p.+(dx,dy)) in goal,source) || continue
            term=(;kind="relative_partition",dx,dy,shape,palette=Tuple(palette))
            parts=[SupportTransform(c,new,[term],("copy",-dx,-dy),false) for c in palette]
            rule=JointSupportTransform(parts)
            inputs=endpoint_input(rule,before,(0,0))
            any(isnothing,inputs) && continue
            all(Set((x,y) for (x,y,_,_) in rows)==Set(changes[(part.input_color,new)])
                for (rows,part) in zip(inputs,parts)) || continue
            expected=endpoint_expectation(rule,inputs,before,(0,0))
            endpoint_agreement(rule,expected,before,after).status==:established || continue
            push!(composites,rule)
            setdiff!(pending,goal)
        end
    end
    return composites
end

# A contract may refer to individual colour pairs only under a complete,
# disjoint binding. Arbitrary joint hypotheses are not decomposable.
function residual_image_cells(rule,expected)
    isnothing(expected) && return nothing
    if rule isa SupportTransform
        return !rule.total && isempty(expected.missing) ? expected.cells : nothing
    end
    rule isa JointSupportTransform && !isempty(rule.parts) && !expected.conflict &&
        isempty(expected.overlap) && isempty(expected.pending) || return nothing
    head=first(rule.parts)
    length(head.selectors)==1 || return nothing
    term=only(head.selectors)
    if term.kind=="group_translation"
        translation_contract(rule,term) || return nothing
        return reduce(vcat,[c.cells for c in expected.claims])
    end
    term.kind=="relative_partition" && Tuple(p.input_color for p in rule.parts)==term.palette || return nothing
    all(p->p.query_color==head.query_color && p.selectors==head.selectors &&
        p.operation==head.operation && !p.total,rule.parts) || return nothing
    return reduce(vcat,[c.cells for c in expected.claims])
end
