"""Public, zero-based inclusive bounds. A rectangle is present only if it is one solid component."""
const EndpointBox = NTuple{4,Int}  # left, top, right, bottom
struct EndpointView
    frame::Matrix{UInt8}
    groups::Vector{MotionShape}
    rectangles::Dict{EndpointBox,UInt8}
    support_masks::Dict{Tuple,Set{Pixel}}
end
EndpointView(frame,groups,rectangles) = EndpointView(frame,groups,rectangles,Dict())

function EndpointView(frame, groups)
    rects = Dict{EndpointBox,UInt8}()
    for shape in groups
        x,u = extrema(first,shape)
        y,v = extrema(c->c[2],shape)
        length(shape) == (u-x+1)*(v-y+1) && (rects[(x,y,u,v)] = first(shape)[3])
    end
    return EndpointView(frame,groups,rects)
end

offset_box(box,point) = box .+ (point...,point...)
box_size(box) = (box[3]-box[1]+1, box[4]-box[2]+1)
inside_box(box,x,y) = box[1]<=x<=box[3] && box[2]<=y<=box[4]
box_in_frame(box,frame) = inside_box((0,0,size(frame,2)-1,size(frame,1)-1),box[1],box[2]) &&
    checkbounds(Bool,frame,box[4]+1,box[3]+1) && all(>(0),box_size(box))

abstract type EndpointTransform end

# Three edges and the pigment bind the affected role relative to the public action.
abstract type EdgeTransform <: EndpointTransform end
struct EdgeExpression <: EdgeTransform
    color::UInt8
    edge::Int
    fixed::EndpointBox
    expression::Union{ScalarEffect,ScalarProgram}
end
struct EdgeDisplacement <: EdgeTransform
    color::UInt8
    edge::Int
    fixed::EndpointBox  # moving edge is masked
    delta::Int
end

mask_edge(box,edge) = Base.setindex(box,0,edge)
function endpoint_input(rule::EdgeTransform,view,origin)
    found = nothing
    for (box,color) in view.rectangles
        color == rule.color || continue
        relative = offset_box(box,.-origin)
        mask_edge(relative,rule.edge) == rule.fixed || continue
        isnothing(found) || return nothing
        found = relative
    end
    return found
end

edge_expression(rule::EdgeDisplacement) = ScalarEffect(1,rule.delta)
edge_expression(rule::EdgeExpression) = rule.expression

function endpoint_expectation(rule::EdgeTransform,input,view,origin)
    v = scalar_value(edge_expression(rule),input[rule.edge])
    typemin(Int) <= v <= typemax(Int) || return nothing
    expected = Base.setindex(input,Int(v),rule.edge)
    absolute = offset_box(expected,origin)
    box_in_frame(absolute,view.frame) || return nothing
    return (;kind=:edge_displacement,known=1,total=1,source=offset_box(input,origin),box=absolute,color=Int(rule.color))
end

function endpoint_agreement(rule::EdgeTransform,claim,before,after)
    matched = get(after.rectangles,claim.box,nothing)==claim.color &&
        single_boundary_change(before,after,claim.source,claim.box,claim.color)
    return (;status=matched ? :established : :refuted,
        actual=(;color=get(after.rectangles,claim.box,nothing),single_boundary=matched))
end

# A nested rectangle might have swallowed another component of the same color, or
# split in two. Check the entire strip before treating it as one object's boundary.
function single_boundary_change(before,after,old,new,color)
    outer,inner,smaller_frame = if prod(box_size(old)) > prod(box_size(new))
        old,new,after.frame
    else
        new,old,before.frame
    end
    return all(inside_box(inner,x,y) || smaller_frame[y+1,x+1]!=color
        for y in outer[2]:outer[4] for x in outer[1]:outer[3])
end

function edge_examples(before,after,origin)
    examples = NamedTuple[]
    index = Dict{Tuple{UInt8,Int,EndpointBox},EndpointBox}()
    for (box,color) in after.rectangles
        get(before.rectangles,box,nothing)==color && continue
        for edge in 1:4
            index[(color,edge,mask_edge(box,edge))] = box
        end
    end
    for (old,color) in before.rectangles
        get(after.rectangles,old,nothing)==color && continue
        for edge in 1:4
            new = get(index,(color,edge,mask_edge(old,edge)),nothing)
            isnothing(new) && continue
            single_boundary_change(before,after,old,new,color) || continue
            left,right = offset_box(old,.-origin),offset_box(new,.-origin)
            fixed = mask_edge(left,edge)
            for expr in inverse_scalar_effects(left[edge],right[edge])
                rule = expr.coefficient == 1 ? EdgeDisplacement(color,edge,fixed,expr.offset) :
                    EdgeExpression(color,edge,fixed,expr)
                push!(examples,(;rule,input=left,output=right,
                    identity=("edge",color,edge,fixed,expr.coefficient,expr.offset)))
            end
        end
    end
    return examples
end

"""A bijection between fixed supports. Equal class labels mean still indistinguishable sources."""
struct SlotTransfer <: EndpointTransform
    boxes::Vector{EndpointBox}
    source::Vector{Int}
    target::Vector{Int}
end

function endpoint_input(rule::SlotTransfer,view,origin)
    colors = UInt8[]
    for relative in rule.boxes
        color = get(view.rectangles,offset_box(relative,origin),nothing)
        isnothing(color) && return nothing
        push!(colors,color)
    end
    return colors
end

# Intersect source/destination color histories. A bijection exists exactly when
# every class has equal multiplicity on the two sides. No assignment is guessed.
function refine_endpoint(rule::SlotTransfer,input,output)
    labels = Dict{Tuple{Int,UInt8},Int}()
    classify(classes,colors) = [get!(() -> length(labels)+1,labels,(k,c)) for (k,c) in zip(classes,colors)]
    source = classify(rule.source,input)
    target = classify(rule.target,output)
    sort(source)==sort(target) || return nothing
    source == rule.source && target == rule.target && return rule
    return SlotTransfer(rule.boxes,source,target)
end

function endpoint_expectation(rule::SlotTransfer,input,view,origin)
    first_color = Dict{Int,UInt8}()
    ambiguous = BitSet()
    for (label,color) in zip(rule.source,input)
        get!(first_color,label,color)==color || push!(ambiguous,label)
    end
    known = findall(label->label ∉ ambiguous,rule.target)
    return (;kind=:slot_transfer,known=length(known),boxes=[offset_box(rule.boxes[i],origin) for i in known],
        colors=[Int(first_color[rule.target[i]]) for i in known],total=length(input))
end

function endpoint_agreement(::SlotTransfer,claim,before,after)
    isempty(claim.boxes) && return (;status=:unresolved,actual=nothing)
    actual = [get(after.rectangles,box,nothing) for box in claim.boxes]
    return (;status=actual==claim.colors ? :established : :refuted,actual)
end

function slot_examples(before,after,origin)
    layouts = Dict{Pixel,Vector{EndpointBox}}()
    for box in keys(before.rectangles)
        push!(get!(Vector{EndpointBox},layouts,box_size(box)),box)
    end
    examples = NamedTuple[]
    for boxes in values(layouts)
        length(boxes)>=2 && all(b->haskey(after.rectangles,b),boxes) || continue
        sort!(boxes)
        input = [before.rectangles[b] for b in boxes]
        output = [after.rectangles[b] for b in boxes]
        input!=output && sort(input)==sort(output) || continue
        relative = [offset_box(b,.-origin) for b in boxes]
        initial = ones(Int,length(boxes))
        rule = SlotTransfer(relative,initial,initial)
        push!(examples,(;rule,input,output,identity=("slots",relative)))
    end
    return examples
end

function refine_endpoint(rule::EdgeTransform,input,output)
    predicted = Base.setindex(input,scalar_value(edge_expression(rule),input[rule.edge]),rule.edge)
    return predicted == output ? rule : nothing
end
endpoint_version(rule::SlotTransfer,key) = semantic_hash([key,rule.source,rule.target])
open_correspondences(rule::SlotTransfer) = !allunique(rule.source)
open_correspondences(::EdgeTransform) = false

# Register observation families here. Each owns its role binding, forecast, refinement and measurement.
endpoint_examples(before,after,origin) =
    Iterators.flatten((edge_examples(before,after,origin),slot_examples(before,after,origin)))

"""A scoped pixel relation whose input roles are an executable union of
selectors. Painting or copying from another public coordinate maps that
union to one or more output parts. Each alternative has its own identity.
"""
struct SupportTransform <: EndpointTransform
    input_color::Int
    query_color::Int
    selectors::Vector{NamedTuple}
    operation::Tuple{String,Int,Int}
    total::Bool
end

function support_selector(kind;dx=0,dy=0,shape="")
    return (;kind,dx,dy,shape)
end

function support_selection(rule,view,origin)
    selected = Set{Pixel}()
    group_shapes = Dict{String,Vector{MotionShape}}()
    groups = filter(g->first(g)[3]==rule.input_color,view.groups)
    for term in rule.selectors
        key = (rule.input_color,term,term.kind in ("clicked","coordinate") ? origin : nothing)
        if haskey(view.support_masks,key)
            union!(selected,view.support_masks[key])
            continue
        end
        atom = Set{Pixel}()
        if term.kind=="coordinate"
            x,y = origin .+ (term.dx,term.dy)
            checkbounds(Bool,view.frame,y+1,x+1) && view.frame[y+1,x+1]==rule.input_color &&
                push!(atom,(x,y))
        elseif term.kind=="part"
            for g in groups
                x,y = anchor(g) .+ (term.dx,term.dy)
                (x,y,UInt8(rule.input_color)) in g && push!(atom,(x,y))
            end
        else
            matched = if term.kind=="color"
                groups
            elseif term.kind=="clicked"
                filter(g->(origin[1],origin[2],UInt8(rule.input_color)) in g,groups)
            elseif term.kind=="shape"
                if isempty(group_shapes)
                    for g in groups
                        push!(get!(Vector{MotionShape},group_shapes,canonical_bytes(shape_template(g))),g)
                    end
                end
                get(group_shapes,term.shape,MotionShape[])
            else
                throw(ArgumentError("Undefined role selector"))
            end
            for g in matched,(x,y,_) in g
                push!(atom,(x,y))
            end
        end
        view.support_masks[key] = atom
        union!(selected,atom)
    end
    return selected,groups
end

function endpoint_input(rule::SupportTransform,view,origin)
    selected,groups = support_selection(rule,view,origin)
    !rule.total && isempty(selected) && return nothing
    cohort = rule.total ? [(x,y) for g in groups for (x,y,_) in g] : collect(selected)
    isempty(cohort) && return nothing
    rows = NTuple{4,Int}[]
    operation,dx,dy = rule.operation
    for (x,y) in sort!(cohort)
        included = (x,y) in selected
        if included && operation=="copy"
            checkbounds(Bool,view.frame,y+dy+1,x+dx+1) || return nothing
            value = Int(view.frame[y+dy+1,x+dx+1])
        else
            value = rule.query_color
        end
        push!(rows,(x-origin[1],y-origin[2],Int(included),value))
    end
    return rows
end

function endpoint_expectation(rule::SupportTransform,input,view,origin)
    # Included cells predict a concrete value. Outside cells in the declared
    # total scope only exclude E; every other color remains possible.
    cells = [(x+origin[1],y+origin[2],positive,value) for (x,y,positive,value) in input]
    return (;kind=:support_transform,cells,query_color=rule.query_color,source_color=rule.input_color,
        known=length(cells),total=length(cells))
end

function endpoint_agreement(rule::SupportTransform,claim,before,after)
    changed = false
    active = Set{Pixel}()
    for (x,y,positive,color) in claim.cells
        checkbounds(Bool,after.frame,y+1,x+1) || return (;status=:unresolved,actual=nothing)
        value = Int(after.frame[y+1,x+1])
        holds = positive==1 ? value==color : value!=color
        holds || return (;status=:refuted,actual=(;x,y,value))
        if positive==1
            changed |= before.frame[y+1,x+1]!=value
            push!(active,(x,y))
        end
    end
    function incidence(groups)
        owners = Dict{Pixel,Int}()
        for (i,g) in pairs(groups),(x,y,_) in g
            (x,y) in active && (owners[(x,y)]=i)
        end
        return owners
    end
    left,right = incidence(before.groups),incidence(after.groups)
    ports = sort!(unique([(left[p],right[p]) for p in active]))
    return (;status=:established,actual=(;changed,ports))
end

mutable struct SupportFrontier
    event::String
    previous::String
    context::String
    trigger::Tuple{Int,Int,String}
    phase::Int
    origin::Pixel
    before::Matrix{UInt8}
    after::Matrix{UInt8}
    source_color::Int
    target_color::Int
    atoms::Vector{NamedTuple}
    seeds::Vector{Vector{Int}}
    operations::Vector{Tuple{String,Int,Int}}
    diagonal::BigInt
    position::BigInt
end

function support_frontiers(before,after,trigger,phase,origin,event,previous,context)
    changes = Dict{Tuple{Int,Int},Vector{Pixel}}()
    for j in CartesianIndices(before.frame)
        l,r = Int(before.frame[j]),Int(after.frame[j])
        l==r && continue
        push!(get!(Vector{Pixel},changes,(l,r)),(j[2]-1,j[1]-1))
    end
    result = SupportFrontier[]
    populations = Dict{Int,Int}()
    for g in before.groups
        color = Int(first(g)[3])
        populations[color] = get(populations,color,0)+length(g)
    end
    for (colors,output) in sort!(collect(changes);by=p->(populations[first(p)[1]],first(p)))
        a,b = colors
        cells = Set(output)
        atoms = NamedTuple[support_selector("color")]
        trigger[2]==6 && push!(atoms,support_selector("clicked"))
        shapes,parts,coordinates = Int[],Int[],Int[]
        ids = Dict(atom=>i for (i,atom) in pairs(atoms))
        function atom!(value)
            return get!(ids,value) do
                push!(atoms,value)
                length(atoms)
            end
        end
        for g in before.groups
            first(g)[3]==a && any(p->(p[1],p[2]) in cells,g) || continue
            point = anchor(g)
            form = support_selector("shape";shape=canonical_bytes(shape_template(g)))
            push!(shapes,atom!(form))
            for (x,y,_) in g
                (x,y) in cells || continue
                push!(parts,atom!(support_selector("part";dx=x-point[1],dy=y-point[2])))
                push!(coordinates,atom!(support_selector("coordinate";dx=x-origin[1],dy=y-origin[2])))
            end
        end
        seeds = unique([Int[1],sort!(unique!(coordinates)),sort!(unique!(shapes)),sort!(unique!(parts))])
        filter!(!isempty,seeds)
        ops = [("constant",0,0)]
        target = first(output)
        for g in before.groups
            first(g)[3]==b || continue
            for (x,y,_) in g
                push!(ops,("copy",x-target[1],y-target[2]))
            end
        end
        push!(result,SupportFrontier(event,previous,context,trigger,phase,origin,before.frame,after.frame,
            a,b,atoms,seeds,unique(ops),0,0))
    end
    return result
end

function support_subset(frontier,index)
    n = length(frontier.atoms)
    index < length(frontier.seeds) && return frontier.seeds[Int(index)+1]
    rank = index-length(frontier.seeds)
    for size in 1:n
        count = binomial(big(n),size)
        if rank >= count
            rank -= count
            continue
        end
        selected = Int[]
        for i in 1:n
            remaining = size-length(selected)-1
            remaining < 0 && break
            ways = binomial(big(n-i),remaining)
            if rank < ways
                push!(selected,i)
            else
                rank -= ways
            end
        end
        return selected
    end
    return nothing
end

"""Fair diagonal product of finite support complexity and expression choices."""
function next_support_rule!(frontier)
    scopes = (big(1)<<length(frontier.atoms))-1+length(frontier.seeds)
    variants = 2*length(frontier.operations)
    while frontier.diagonal <= scopes+variants-2
        lo = max(big(0),frontier.diagonal-scopes+1)
        hi = min(big(variants-1),frontier.diagonal)
        j = lo+frontier.position
        if j>hi
            frontier.diagonal+=1
            frontier.position=0
            continue
        end
        ids = support_subset(frontier,frontier.diagonal-j)
        frontier.position+=1
        rule = SupportTransform(frontier.source_color,frontier.target_color,sort!(copy(frontier.atoms[ids]);by=canonical_bytes),
            frontier.operations[Int(j÷2)+1],isodd(j))
        return rule
    end
    return nothing
end

support_syntax(rule) = (rule.input_color,rule.query_color,rule.selectors,rule.operation,rule.total)

"""Several scoped role effects in one world, at one intervention and phase."""
struct JointSupportTransform <: EndpointTransform
    parts::Vector{SupportTransform}
end

function endpoint_input(rule::JointSupportTransform,view,origin)
    inputs = [endpoint_input(p,view,origin) for p in rule.parts]
    return any(isnothing,inputs) ? nothing : inputs
end

function endpoint_expectation(rule::JointSupportTransform,inputs,view,origin)
    claims = [endpoint_expectation(p,x,view,origin) for (p,x) in zip(rule.parts,inputs)]
    # All writes within this one world share the same physical output pixel.
    domains = Dict{Pixel,UInt16}()
    for claim in claims,(x,y,positive,v) in claim.cells
        allowed = UInt16(1)<<v
        positive==0 && (allowed=~allowed)
        p=(x,y)
        domains[p] = get(domains,p,typemax(UInt16)) & allowed
        iszero(domains[p]) && return nothing
    end
    return (;kind=:joint_support,claims,known=length(domains),total=length(domains))
end

function endpoint_agreement(rule::JointSupportTransform,claim,before,after)
    outcomes=[endpoint_agreement(p,c,before,after) for (p,c) in zip(rule.parts,claim.claims)]
    status = any(r->r.status==:refuted,outcomes) ? :refuted :
        all(r->r.status==:established,outcomes) ? :established : :unresolved
    return (;status,actual=(changed=any(r->hasproperty(r.actual,:changed) && r.actual.changed,outcomes),parts=outcomes))
end

support_syntax(rule::JointSupportTransform) = ("joint",support_syntax.(rule.parts))
