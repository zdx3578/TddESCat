"""Rebind an image of a public role before reading any outcome. Every member
must be visible and have the required input pigment. Losing one member cannot
silently narrow the output contract. No assertion about object identity."""
function relative_support_image(view,rule,term)
    rule.operation==("copy",-term.dx,-term.dy) && !rule.total && length(rule.selectors)==1 ||
        error("Relative support no longer reads its declared source")
    image=Set{Pixel}()
    for group in view.groups
        first(group)[3]==rule.query_color || continue
        canonical_bytes(shape_template(group))==term.shape || continue
        for (x,y,_) in group
            target=(x+term.dx,y+term.dy)
            screen_color(view.frame,target)==rule.input_color || return Set{Pixel}()
            push!(image,target)
        end
    end
    return image
end

"""Synthesize one finite layer of role → relative image → inverse read.

The requested output constrains the pigment and cardinality of the input
relation. For nonempty finite sets, translation preserves the two coordinate
minima up to its displacement. Their difference is the *only* possible
binding, but is not sufficient: check every member, including unchanged
members of other components of the same form. Keep distinct explanations
and return all unmatched cells to the ordinary search.
"""
function synthesize_effect_programs(before::EndpointView,after::EndpointView,
        changes=support_changes(before,after,nothing);residuals=())
    rules=SupportTransform[]
    pending=Set{Pixel}(p for points in values(changes) for p in points)
    size(before.frame)==size(after.frame) || return (;rules,compositions=JointSupportTransform[],uncovered=pending,aligned=false)
    # The factor index contains only before-state roles. A source with a
    # repeated form denotes the whole group, never a guessed correspondence.
    wanted=Dict{Int,Int}()
    for ((_,new),points) in changes
        wanted[new]=max(get(wanted,new,0),length(points))
    end
    forms=Dict{Tuple{Int,String},Vector{Pixel}}()
    for group in before.groups
        pigment=Int(first(group)[3])
        length(group)<=get(wanted,pigment,0) || continue
        points=get!(Vector{Pixel},forms,(pigment,canonical_bytes(shape_template(group))))
        append!(points,((x,y) for (x,y,_) in group))
    end
    by_output=Dict{Tuple{Int,Int},Vector{String}}()
    for ((color,shape),points) in forms
        push!(get!(Vector{String},by_output,(color,length(points))),shape)
    end
    for alternatives in values(by_output)
        sort!(alternatives)
    end
    function solve!(old,new,points)
        isempty(points) && return
        alternatives=get(by_output,(new,length(points)),nothing)
        isnothing(alternatives) && return
        goal=Set{Pixel}(points)
        length(goal)==length(points) || return
        corner=anchor(points)
        for shape in alternatives
            sources=forms[(new,shape)]
            dx,dy=corner.-anchor(sources)
            all(p->(p.+(dx,dy)) in goal,sources) || continue
            selector=support_selector("relative_image";dx,dy,shape)
            rule=SupportTransform(old,new,[selector],("copy",-dx,-dy),false)
            input=endpoint_input(rule,before,(0,0))
            isnothing(input) && continue
            # Re-run the actual forward reader rather than trusting the inverse.
            all(value==new && screen_color(after.frame,(x,y))==value for (x,y,_,value) in input) || continue
            push!(rules,rule)
            setdiff!(pending,goal)
        end
    end
    for problem in residuals
        solve!(problem.old,problem.new,problem.points)
    end
    for ((old,new),points) in sort!(collect(changes);by=first)
        solve!(old,new,points)
    end
    unique!(support_syntax,rules)
    compositions=synthesize_partition_images(before,after,changes,pending)
    synthesize_group_translations!(compositions,before,after,pending)
    return (;rules,compositions,uncovered=pending,aligned=true)
end

# An additional hypothesis on a public point set: preserve its shortest
# nonzero distance relation. The graph is not assumed to have any particular
# topology. Only equal-size, distinct boxes can supply a shared coordinate.
function slot_neighbors(boxes)
    edges=[Int[] for _ in boxes]
    distance(i,j)=sum(abs2,boxes[i][1:2].-boxes[j][1:2])
    span=minimum(distance(i,j) for i in eachindex(boxes) for j in 1:i-1)
    for i in eachindex(boxes), j in 1:i-1
        distance(i,j)==span || continue
        push!(edges[i],j)
        push!(edges[j],i)
    end
    return edges
end

function graph_depths(edges,start)
    distance=fill(-1,length(edges))
    distance[start]=0
    queue=[start]
    for i in queue, j in edges[i]
        distance[j]<0 || continue
        distance[j]=distance[i]+1
        push!(queue,j)
    end
    return distance
end

# A derived coordinate is the ordered pair of distances to visible roles.
function landmark_coordinates(edges,pair)
    a,b=pair
    b in edges[a] || return nothing
    first=graph_depths(edges,a)
    any(<(0),first) && return nothing
    keys=collect(zip(first,graph_depths(edges,b)))
    return allunique(keys) ? keys : nothing
end

function landmark_sources(edges,program,target=landmark_coordinates(edges,program.target))
    isnothing(target) && return nothing
    source=landmark_coordinates(edges,program.source)
    isnothing(source) && return nothing
    index=Dict(key=>i for (i,key) in pairs(source))
    mapping=[get(index,key,0) for key in target]
    0 in mapping && return nothing
    # A bijection preserving every edge of this finite graph is invertible.
    all(mapping[j] in edges[mapping[i]] for i in eachindex(edges) for j in edges[i]) || return nothing
    return mapping
end

"""Solve the layer of programs with two neighboring landmarks. Reject
incompatible domains before evaluating a program. Failure to bind this
layer leaves the unconstrained color correspondence open."""
function synthesize_slot_programs(boxes,input,output;max_work=100000)
    n=length(boxes)
    rules=SlotTransfer[]
    finish(status)=(;rules,status)
    n==length(input)==length(output) && n>=2 && allunique(boxes) && allequal(box_size.(boxes)) &&
        !any(isnothing,input) && !any(isnothing,output) || return finish(:unbound)
    n*n<=max_work || return finish(:work_limit)
    edges=slot_neighbors(boxes)
    budget=max_work-n*n
    # Once a resolving target pair is found, *all* relation-preserving
    # bijections appear among the possible source images of that one pair.
    for i in eachindex(edges), j in edges[i]
        budget-=n
        budget>=0 || return finish(:work_limit)
        target=landmark_coordinates(edges,(i,j))
        isnothing(target) && continue
        for u in eachindex(edges), v in edges[u]
            (input[u],input[v])==(output[i],output[j]) || continue
            budget-=n
            budget>=0 || return finish(:work_limit)
            program=(;target=(i,j),source=(u,v))
            mapping=landmark_sources(edges,program,target)
            isnothing(mapping) && continue
            input[mapping]==output || continue
            push!(rules,SlotTransfer(boxes,collect(1:n),mapping,program))
        end
        return finish(:layer_complete)
    end
    return finish(:unresolved_coordinate)
end
