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

edge_slots(box,edge) = Dict("along-axis-span"=>box_size(box)[isodd(edge) ? 1 : 2],
    "across-axis-span"=>box_size(box)[isodd(edge) ? 2 : 1])

function edge_numeric_state(input,edge,observation)
    state = numeric_state(isnothing(input) ? nothing : input[edge])
    isnothing(input) && return state
    merge!(state.slots,edge_slots(input,edge))
    merge!(state.features,state.slots)
    isnothing(observation) && return state
    counts = zeros(Int,16)
    for (_,color) in observation.facts
        counts[Int(color)+1] += 1
    end
    for (name,count) in zip(RECTANGLE_COUNT_FEATURES,counts)
        state.features[name] = count
    end
    return state
end

function edge_value(rule,input)
    expr=edge_expression(rule)
    return expr isa ScalarProgram ? scalar_value(expr,input[rule.edge],edge_slots(input,rule.edge)) :
        scalar_value(expr,input[rule.edge])
end

function endpoint_expectation(rule::EdgeTransform,input,view,origin)
    v = edge_value(rule,input)
    !isnothing(v) && typemin(Int) <= v <= typemax(Int) || return nothing
    expected = Base.setindex(input,Int(v),rule.edge)
    absolute = offset_box(expected,origin)
    box_in_frame(absolute,view.frame) || return nothing
    return (;kind=:edge_displacement,known=1,total=1,source=offset_box(input,origin),box=absolute,color=Int(rule.color))
end

function endpoint_read(operand,expected,value;known=!isnothing(expected),negative=false,independent=true,
                       observed=!isnothing(value),reason=:observed)
    effect = known && observed ? (negative ? value!=expected : value==expected) : nothing
    status = isnothing(effect) ? :unresolved : effect ? :established : :refuted
    return (;operand,expected,raw_value=value,raw_effect=effect,observable=observed,
        observation_reason=observed ? :observed : reason,independent,agreement=status,status)
end

function endpoint_status(rows)
    any(r->r.status==:refuted,rows) && return :refuted
    return !isempty(rows) && all(r->r.status==:established,rows) ? :established : :unresolved
end

function edge_variable(source,color,edge,phase)
    return ("edge",source,color,edge,phase<0 ? "final" : "indexed",phase)
end

function slot_variable(ports,destination,phase)
    p=ports[destination]
    length(p.sources)==1 && !isnothing(p.expected) || return nothing
    # Explanations can read different sources and predict the same public
    # variable. Keep the source on each operand, not in the comparison key.
    return ("slot",p.box,phase<0 ? "final" : "indexed",phase)
end

pixel_variable(x,y,phase) = ("pixel_color",x,y,phase<0 ? "final" : "indexed",phase)

support_variable(x,y,color,phase) = ("support",x,y,color,phase<0 ? "final" : "indexed",phase)

function support_observation(operand,expected,phase)
    isnothing(expected) && return nothing
    local_operand=first(operand)=="part" ? operand[3] : operand
    first(local_operand)=="pixel" || return nothing
    _,x,y,positive,query_color=local_operand
    # A copied color implies membership in the queried support only if it
    # equals its color. An omission rules out only the declared color.
    color=positive==1 ? query_color : expected
    return (;variable=support_variable(x,y,color,phase),predicted_value=positive==1 && expected==color)
end

function read_endpoint_variable(variable,before,after)
    if first(variable)=="slot"
        target=variable[2]
        color=get(after.rectangles,target,nothing)
        return isnothing(color) ? nothing : Int(color)
    end
    _,source,color,edge=variable
    get(before.rectangles,source,nothing)==color && box_in_frame(source,after.frame) || return nothing
    fixed=mask_edge(source,edge)
    found=nothing
    for (box,ink) in after.rectangles
        ink==color && mask_edge(box,edge)==fixed || continue
        isnothing(found) || return nothing
        found=box
    end
    isnothing(found) && return nothing
    single_boundary_change(before,after,source,found,color) || return nothing
    return found[edge]
end

function endpoint_agreement(rule::EdgeTransform,claim,before,after;phase=-1,
                            observe=variable->read_endpoint_variable(variable,before,after))
    variable=edge_variable(claim.source,claim.color,rule.edge,phase)
    observed_value=observe(variable)
    matches=isnothing(observed_value) ? nothing : observed_value==claim.box[rule.edge]
    row=endpoint_read(("edge",claim.source,claim.box,claim.color),true,matches;
        reason=:incomplete_rectangle)
    color=get(after.rectangles,claim.box,nothing)
    return (;status=row.status,actual=(;color,single_boundary=matches===true),
        queries=[merge(row,(;variable,observed_value))])
end

# A nested rectangle might have swallowed another component of the same color, or
# split in two. Check the entire strip before treating it as one object's boundary.
function single_boundary_change(before,after,old,new,color)
    outer,inner,smaller_frame = if prod(box_size(old)) > prod(box_size(new))
        old,new,after.frame
    else
        new,old,before.frame
    end
    box_in_frame(outer,smaller_frame) || return false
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
            for expr in inverted_programs(left[edge],right[edge],nothing)
                rule = EdgeExpression(color,edge,fixed,expr)
                push!(examples,(;rule,input=left,output=right,
                    identity=("edge-program",color,edge,fixed,string(expr.code),expr.ports)))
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
    program::Union{Nothing,NamedTuple}
end
SlotTransfer(boxes,source,target)=SlotTransfer(boxes,source,target,nothing)

function slot_rebindings(rule::SlotTransfer,view,origin)
    isempty(rule.boxes) && return NamedTuple[]
    by_size = Dict{Tuple{Int,Int},Vector{EndpointBox}}()
    for box in keys(view.rectangles)
        push!(get!(Vector{EndpointBox},by_size,box_size(box)),box)
    end
    reference = argmin(box->length(get(by_size,box_size(box),())),rule.boxes)
    result = NamedTuple[]
    for absolute in sort!(get(by_size,box_size(reference),EndpointBox[]))
        bound = offset_box(absolute,.-origin)
        offset = (bound[1]-reference[1],bound[2]-reference[2])
        boxes = [offset_box(box,offset) for box in rule.boxes]
        all(box->haskey(view.rectangles,offset_box(box,origin)),boxes) || continue
        transformed = SlotTransfer(boxes,rule.source,rule.target,rule.program)
        push!(result,(rule=transformed,shift=0,binding=(boxes,rule.source,rule.target)))
    end
    return result
end

function endpoint_input(rule::SlotTransfer,view,origin)
    input=[get(view.rectangles,offset_box(relative,origin),nothing) for relative in rule.boxes]
    !isnothing(rule.program) && any(isnothing,input) && return nothing
    return input
end

# Intersect source/destination color histories. A bijection exists exactly when
# every class has equal multiplicity on the two sides. No assignment is guessed.
function refine_endpoint(rule::SlotTransfer,input,output)
    (any(isnothing,input) || any(isnothing,output)) && return rule
    if !isnothing(rule.program)
        return input[rule.target]==output ? rule : nothing
    end
    labels = Dict{Tuple{Int,UInt8},Int}()
    classify(classes,colors) = [get!(() -> length(labels)+1,labels,(k,c)) for (k,c) in zip(classes,colors)]
    source = classify(rule.source,input)
    target = classify(rule.target,output)
    sort(source)==sort(target) || return nothing
    source == rule.source && target == rule.target && return rule
    return SlotTransfer(rule.boxes,source,target)
end

function endpoint_expectation(rule::SlotTransfer,input,view,origin)
    if !isnothing(rule.program)
        mapping=landmark_sources(slot_neighbors(rule.boxes),rule.program)
        mapping==rule.target && rule.source==collect(eachindex(input)) ||
            error("Slot program lost its public landmark binding")
    end
    ports = map(eachindex(rule.boxes)) do i
        sources = findall(==(rule.target[i]),rule.source)
        choices = unique(input[sources])
        value = length(choices)==1 ? only(choices) : nothing
        (;box=offset_box(rule.boxes[i],origin),sources,expected=isnothing(value) ? nothing : Int(value))
    end
    return slot_expectation(ports)
end

function slot_expectation(ports)
    ready = filter(p->!isnothing(p.expected),ports)
    return (;kind=:slot_transfer,known=length(ready),boxes=[p.box for p in ready],
        colors=[p.expected for p in ready],ports,total=length(ports))
end

function endpoint_agreement(::SlotTransfer,claim,before,after;phase=-1,
                            observe=variable->read_endpoint_variable(variable,before,after))
    rows = map(enumerate(claim.ports)) do (i,p)
        variable=slot_variable(claim.ports,i,phase)
        observed_value=isnothing(variable) ? get(after.rectangles,p.box,nothing) : observe(variable)
        row=endpoint_read(("slot",i,p.box,Tuple(p.sources)),p.expected,isnothing(observed_value) ? nothing : Int(observed_value);
            independent=length(p.sources)==1,reason=:slot_not_identified)
        return isnothing(variable) ? row : merge(row,(;variable,observed_value))
    end
    return (;status=endpoint_status(rows),actual=[r.raw_value for r in rows],queries=rows)
end

function slot_examples(before,after,origin;slot_work=SLOT_PROGRAM_WORK)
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
        # The open color correspondence is a separate hypothesis. The
        # landmark layer may be incomplete even after finding a first fit.
        example=(;rule,input,output,identity=("slots",relative))
        if allunique(input)
            push!(examples,example)
            continue
        end
        layer=synthesize_slot_programs(relative,input,output;max_work=slot_work)
        push!(examples,(;example...,layer))
        layer.status==:layer_complete || continue
        for candidate in layer.rules
            push!(examples,(;rule=candidate,input,output,
                identity=("slot-program",relative,candidate.program)))
        end
    end
    return examples
end

function refine_endpoint(rule::EdgeTransform,input,output)
    v=edge_value(rule,input)
    isnothing(v) && return nothing
    predicted = Base.setindex(input,v,rule.edge)
    return predicted == output ? rule : nothing
end
endpoint_version(rule::SlotTransfer,key) = semantic_hash([key,rule.source,rule.target])
open_correspondences(rule::SlotTransfer) = !allunique(rule.source)
open_correspondences(::EdgeTransform) = false

# Register observation families here. Each owns its role binding, forecast, refinement and measurement.
endpoint_examples(before,after,origin;slot_work=SLOT_PROGRAM_WORK) =
    Iterators.flatten((edge_examples(before,after,origin),slot_examples(before,after,origin;slot_work)))

"""A scoped pixel relation whose input roles are an executable union of
selectors. Painting or copying from another public coordinate maps that
union to one or more output parts. Each alternative has its own identity.
"""
struct SupportTransform <: EndpointTransform
    input_color::Int
    query_color::Int
    selectors::Vector{NamedTuple}
    operation::Tuple{String,Int,Int,Vararg{Tuple{Vararg{Int}}}}
    total::Bool
end

function support_selector(kind;dx=0,dy=0,shape="")
    return (;kind,dx,dy,shape)
end

include("EffectSynthesis.jl")

function support_role_selector(ref,role,template)
    if hasproperty(role,:members)
        return merge(support_selector("partition_member";shape=template),(;ref,role.members,role.witness))
    end
    return merge(support_selector("definition";shape=template),(;ref,source_reads=copy(role.reads)))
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
        if term.kind=="relative_image"
            atom = relative_support_image(view,rule,term)
        elseif term.kind=="relative_partition"
            atom = partition_image(view,rule,term)
        elseif term.kind=="group_translation"
            atom = translation_atom(view,rule,term)
        elseif term.kind=="coordinate"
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
            elseif term.kind in ("shape","definition","partition_member")
                if isempty(group_shapes)
                    for g in groups
                        push!(get!(Vector{MotionShape},group_shapes,canonical_bytes(shape_template(g))),g)
                    end
                end
                get(group_shapes,term.shape,MotionShape[])
            else
                throw(ArgumentError("Undefined role selector"))
            end
            for g in matched
                if term.kind=="partition_member"
                    origin_x,origin_y=anchor(g)
                    union!(atom,((origin_x+dx,origin_y+dy) for (dx,dy) in term.members))
                else
                    union!(atom,((x,y) for (x,y,_) in g))
                end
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
    rows = Tuple{Int,Int,Int,Union{Int,Nothing}}[]
    for (x,y) in sort!(cohort)
        included = (x,y) in selected
        value = if included && first(rule.operation) in ("copy","lookup","joint_lookup")
            support_output_color(view.frame,rule.operation,(x,y))
        else
            rule.query_color
        end
        push!(rows,(x-origin[1],y-origin[2],Int(included),value))
    end
    return rows
end

function support_output_color(frame,operation,(x,y))
    kind,dx,dy=operation
    value=screen_color(frame,(x+dx,y+dy))
    kind=="copy" && return value
    if kind=="joint_lookup"
        values=map(p->screen_color(frame,(x+p[1],y+p[2])),support_source_offsets(operation))
        for row in Iterators.drop(operation,4)
            values==Base.front(row) && return last(row)
        end
        return nothing
    end
    kind=="lookup" || error("Unknown support output expression")
    for (input,output) in Iterators.drop(operation,3)
        value==input && return output
    end
    return nothing
end

function support_source_offsets(operation)
    kind,dx,dy=operation
    kind in ("copy","lookup") && return ((dx,dy),)
    kind=="joint_lookup" || return ()
    extra=operation[4]
    return ((dx,dy),ntuple(i->(extra[2i-1],extra[2i]),length(extra)÷2)...)
end

function endpoint_expectation(rule::SupportTransform,input,view,origin)
    cells = NTuple{4,Int}[]
    missing = Pixel[]
    for (x,y,positive,value) in something(input,())
        pos=(x+origin[1],y+origin[2])
        isnothing(value) ? push!(missing,pos) : push!(cells,(pos...,positive,value))
    end
    return (;kind=:support_transform,cells,missing,unbound=isnothing(input),query_color=rule.query_color,
        source_color=rule.input_color,known=length(cells),total=length(cells)+length(missing)+Int(isnothing(input)))
end

function endpoint_agreement(rule::SupportTransform,claim,before,after;phase=-1,typed_pixels=false)
    rows = NamedTuple[]; active=Set{Pixel}(); changed=false
    operand(x,y,positive)=("pixel",x,y,positive,rule.query_color)
    for (x,y,positive,color) in claim.cells
        value=screen_color(after.frame,(x,y))
        row=endpoint_read(operand(x,y,positive),color,value;negative=positive==0,reason=:pixel_outside_response)
        typed_pixels && positive==1 && (row=merge(row,(;variable=pixel_variable(x,y,phase),observed_value=value)))
        push!(rows,row)
        if positive==1 && row.observable
            push!(active,(x,y))
            changed |= before.frame[y+1,x+1]!=value
        end
    end
    for (x,y) in claim.missing
        value=screen_color(after.frame,(x,y))
        push!(rows,endpoint_read(operand(x,y,1),nothing,value;independent=false,reason=:pixel_outside_response))
    end
    claim.unbound && push!(rows,endpoint_read(("role",rule.input_color),nothing,nothing;independent=false,reason=:unbound_role))
    function incidence(groups)
        return Dict((x,y)=>i for (i,g) in pairs(groups) for (x,y,_) in g if (x,y) in active)
    end
    left,right = incidence(before.groups),incidence(after.groups)
    ports = sort!(unique([(left[p],right[p]) for p in active]))
    return (;status=endpoint_status(rows),actual=(;changed,ports),queries=rows)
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

function support_changes(before,after,edits)
    changes = Dict{Tuple{Int,Int},Vector{Pixel}}()
    if isnothing(edits)
        for j in CartesianIndices(before.frame)
            checkbounds(Bool,after.frame,j) || continue
            l,r = Int(before.frame[j]),Int(after.frame[j])
            l==r && continue
            push!(get!(Vector{Pixel},changes,(l,r)),(j[2]-1,j[1]-1))
        end
    else
        for i in 1:4:length(edits)
            x,y,l,r = (Int(edits[j]) for j in i:i+3)
            push!(get!(Vector{Pixel},changes,(l,r)),(x,y))
        end
    end
    return changes
end

function support_frontiers(before,after,trigger,phase,origin,event,previous,context;
        language=nothing,dependencies=nothing,reopening=false,residuals=(),edits=nothing,changes=support_changes(before,after,edits))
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
        role_seeds=Vector{Int}[]
        # The encoded shape selector is already owned by this frontier. Match
        # concrete templates first, before encoding any unrelated role history.
        shape_keys = isnothing(language) || isempty(language) ? nothing : Dict{MotionShape,String}()
        ids = Dict{NamedTuple,Int}(atom=>i for (i,atom) in pairs(atoms))
        function atom!(value)
            return get!(ids,value) do
                push!(atoms,value)
                length(atoms)
            end
        end
        for g in before.groups
            first(g)[3]==a && any(p->(p[1],p[2]) in cells,g) || continue
            point = anchor(g)
            members = shape_template(g)
            form = support_selector("shape";shape=canonical_bytes(members))
            isnothing(shape_keys) || (shape_keys[members]=form.shape)
            shapeid=atom!(form)
            push!(shapes,shapeid)
            local_parts,local_coordinates=Int[],Int[]
            for (x,y,_) in g
                (x,y) in cells || continue
                push!(local_parts,atom!(support_selector("part";dx=x-point[1],dy=y-point[2])))
                push!(local_coordinates,atom!(support_selector("coordinate";dx=x-origin[1],dy=y-origin[2])))
            end
            append!(parts,local_parts);append!(coordinates,local_coordinates)
            append!(role_seeds,[Int[shapeid],sort!(local_coordinates),sort!(local_parts)])
        end
        prior=Vector{Int}[]
        if !isnothing(language)
            for ref in sort!(collect(keys(language)))
                role=language[ref]
                # The source-checked parameter contract binds a four-connected
                # input component. Its membership still comes from this frame.
                # On MotionShape the canonical integer encoding is injective.
                # Older or heterogeneous templates keep the original comparison.
                template = if role.template isa MotionShape && !isnothing(shape_keys)
                    get(shape_keys,role.template,nothing)
                else
                    canonical_bytes(role.template)
                end
                isnothing(template) && continue
                candidate=support_selector("shape";shape=template)
                haskey(ids,candidate) || continue
                proof=live_role_occurrence(dependencies,ref,role)
                isnothing(proof) && continue
                atom=support_role_selector(ref,proof,template)
                push!(prior,Int[atom!(atom)])
            end
        end
        reopening && isempty(prior) && continue
        # A heterogeneous role and each changed portion of a component are
        # independent inverse solutions over this actual intervention.
        residual_seeds=Vector{Int}[]
        for problem in residuals
            (problem.old,problem.new)==colors || continue
            seed=[atom!(support_selector("coordinate";dx=x-origin[1],dy=y-origin[2])) for (x,y) in problem.points]
            isempty(seed) || push!(residual_seeds,sort!(unique!(seed)))
        end
        seeds = unique([residual_seeds;prior;Vector{Int}[Int[1],sort!(unique!(coordinates))];role_seeds;
            Vector{Int}[sort!(unique!(shapes)),sort!(unique!(parts))]])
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
    residual_colors=Set((r.old,r.new) for r in residuals)
    isempty(residual_colors) || sort!(result;by=f->(f.source_color,f.target_color) ∉ residual_colors,alg=Base.Sort.MergeSort)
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

include("ComposedSupport.jl")
include("GroupTranslation.jl")
include("RoleScale.jl")

function endpoint_input(rule::JointSupportTransform,view,origin)
    inputs = [endpoint_input(p,view,origin) for p in rule.parts]
    return inputs
end

function endpoint_expectation(rule::JointSupportTransform,inputs,view,origin)
    claims = [endpoint_expectation(p,x,view,origin) for (p,x) in zip(rule.parts,inputs)]
    writers=Dict{Pixel,Vector{Tuple{Int,UInt16}}}()
    readers=Dict{Pixel,Vector{Int}}()
    roles=NamedTuple[]
    pending=Int[]
    for (i,(part,claim)) in enumerate(zip(rule.parts,claims))
        selected,groups=support_selection(part,view,origin)
        # Source memberships constitute the shared assignment. A union of
        # two components is still two public members, even if colors match.
        members=sort!([anchor(g) for g in groups if any(c->(c[1],c[2]) in selected,g)])
        push!(roles,(;definition=semantic_hash([part.input_color,part.selectors]),members))
        claim.unbound && push!(pending,i)
        sources=support_source_offsets(part.operation)
        for (x,y,positive,v) in claim.cells
            mask=UInt16(1)<<v
            push!(get!(Vector{Tuple{Int,UInt16}},writers,(x,y)),(i,positive==0 ? ~mask : mask))
            push!(get!(Vector{Int},readers,(x,y)),i)
            if positive==1
                for offset in sources
                    push!(get!(Vector{Int},readers,(x,y).+offset),i)
                end
            end
        end
        for p in claim.missing
            push!(get!(Vector{Tuple{Int,UInt16}},writers,p),(i,typemax(UInt16)))
            for offset in sources
                source=p.+offset
                isnothing(screen_color(view.frame,source)) || push!(get!(Vector{Int},readers,source),i)
            end
            push!(pending,i)
        end
    end
    conflicts=NamedTuple[]
    overlap=Pixel[]
    known=0
    for (point,rows) in sort!(collect(writers);by=first)
        allowed=reduce(&,(last(r) for r in rows);init=typemax(UInt16))
        iszero(allowed) && push!(conflicts,(;point,parts=first.(rows),masks=Int.(last.(rows))))
        length(rows)>1 && push!(overlap,point)
        any(r->last(r)!=typemax(UInt16),rows) && (known+=1)
    end
    return (;kind=:joint_support,claims,roles,known,total=length(writers)+count(c->c.unbound,claims),
        conflict=!isempty(conflicts),conflicts,overlap,pending=sort!(unique!(pending)),
        read_set=sort!(collect(keys(readers))),write_set=sort!(collect(keys(writers))))
end

function joint_support_rows(rule,claim,outputs)
    rows=NamedTuple[]
    indices=Dict{Tuple,Int}()
    for (i,(part,output)) in enumerate(zip(rule.parts,outputs)),r in output
        pixel=first(r.operand)=="pixel"
        point=pixel ? (r.operand[2],r.operand[3]) : nothing
        missing_overlap=pixel && any(j->j!=i && claim.claims[j].unbound &&
            rule.parts[j].input_color==part.input_color,eachindex(rule.parts))
        independent=r.independent && !missing_overlap && (!pixel || point ∉ claim.overlap)
        # Identical constraints have one physical observation. Keep each
        # contributing part as an alias, including under a failed joint rule.
        identity=pixel ? (r.operand,r.expected) : (i,r.operand,r.expected)
        if haskey(indices,identity)
            push!(rows[indices[identity]].aliases,i)
        else
            push!(rows,merge(r,(;operand=("part",i,r.operand),aliases=[i],independent)))
            indices[identity]=length(rows)
        end
    end
    return rows
end

function endpoint_agreement(rule::JointSupportTransform,claim,before,after)
    outcomes=[endpoint_agreement(p,c,before,after) for (p,c) in zip(rule.parts,claim.claims)]
    rows=joint_support_rows(rule,claim,[r.queries for r in outcomes])
    status=claim.conflict ? :inconsistent : endpoint_status(rows)
    return (;status,actual=(changed=any(r->r.actual.changed,outcomes),parts=[r.actual for r in outcomes],
        conflicts=claim.conflicts,pending=claim.pending),queries=rows)
end

support_syntax(rule::JointSupportTransform) = ("joint",support_syntax.(rule.parts))

# Pure descriptions shared by the action ticket and its later public receipt.
endpoint_port(operand,expected;independent=true) = (;operand,expected,independent)
endpoint_ports(::EdgeTransform,c) =
    [endpoint_port(("edge",c.source,c.box,c.color),true)]
endpoint_ports(::SlotTransfer,c) =
    [endpoint_port(("slot",i,p.box,Tuple(p.sources)),p.expected;independent=length(p.sources)==1) for (i,p) in enumerate(c.ports)]
function endpoint_ports(rule::SupportTransform,c)
    ports=NamedTuple[endpoint_port(("pixel",x,y,pos,rule.query_color),v) for (x,y,pos,v) in c.cells]
    append!(ports,[endpoint_port(("pixel",x,y,1,rule.query_color),nothing;independent=false) for (x,y) in c.missing])
    c.unbound && push!(ports,endpoint_port(("role",rule.input_color),nothing;independent=false))
    return ports
end
function endpoint_ports(rule::JointSupportTransform,c)
    return joint_support_rows(rule,c,[endpoint_ports(p,k) for (p,k) in zip(rule.parts,c.claims)])
end

function recovery_ports(rule::EdgeTransform,input,claim,before)
    return [endpoint_port(("rectangle",claim.source),claim.color)]
end
function recovery_ports(::SlotTransfer,input,claim,before)
    return [endpoint_port(("rectangle",p.box),isnothing(v) ? nothing : Int(v)) for (p,v) in zip(claim.ports,input)]
end
function recovery_ports(rule::SupportTransform,input,claim,before)
    return [p.operand[1]=="pixel" ? endpoint_port(("color",p.operand[2],p.operand[3]),
        Int(before.frame[p.operand[3]+1,p.operand[2]+1]);independent=p.independent) :
        endpoint_port(p.operand,nothing;independent=false) for p in endpoint_ports(rule,claim)]
end
function recovery_ports(rule::JointSupportTransform,inputs,claim,before)
    return [merge(p,(;operand=("part",i,p.operand),independent=p.independent &&
                !any(c->c.unbound,claim.claims) && (p.operand[1]!="color" || (p.operand[2],p.operand[3]) ∉ claim.overlap)))
        for (i,(r,input,c)) in enumerate(zip(rule.parts,inputs,claim.claims)) for p in recovery_ports(r,input,c,before)]
end

function read_recovery_port(port,after)
    op=port.operand[1]=="part" ? port.operand[3] : port.operand
    value = if op[1]=="rectangle"
        get(after.rectangles,op[2],nothing)
    elseif op[1]=="color" && checkbounds(Bool,after.frame,op[3]+1,op[2]+1)
        Int(after.frame[op[3]+1,op[2]+1])
    end
    return endpoint_read(port.operand,port.expected,value;independent=port.independent,reason=:unreadable_recovery)
end
