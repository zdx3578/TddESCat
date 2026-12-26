const FOUR_NEIGHBORS = ((1, 0), (-1, 0), (0, 1), (0, -1))
const EIGHT_NEIGHBORS = (FOUR_NEIGHBORS..., (1, 1), (1, -1), (-1, 1), (-1, -1))

function color_components(frame::AbstractMatrix{UInt8}, connectivity::Int=4)
    steps = connectivity == 4 ? FOUR_NEIGHBORS : connectivity == 8 ? EIGHT_NEIGHBORS :
        throw(ArgumentError("Connectivity must be 4 or 8"))
    owner = zeros(Int, size(frame))
    groups = Vector{ColorCell}[]
    for y in axes(frame, 1), x in axes(frame, 2)
        owner[y, x] == 0 || continue
        color = frame[y, x]
        number = length(groups) + 1
        group, frontier = ColorCell[], [(x, y)]
        owner[y, x] = number
        while !isempty(frontier)
            i, j = pop!(frontier)
            push!(group, (i - 1, j - 1, color))
            for (dx, dy) in steps
                u, v = i + dx, j + dy
                if checkbounds(Bool, frame, v, u) && owner[v, u] == 0 && frame[v, u] == color
                    owner[v, u] = number
                    push!(frontier, (u, v))
                end
            end
        end
        sort!(group)
        push!(groups, group)
    end
    return (groups=groups, owner=owner)
end

struct FrameRegions
    groups::Vector{Vector{ColorCell}}
    owner::Matrix{Int}
    boundaries::Dict{Tuple{Int,Int},Int}
    exterior::Vector{Int}
end

"""Hash the actual component membership and reconstructed color of every public pixel."""
function region_membership_digest(regions::FrameRegions)
    height,width = size(regions.owner)
    bytes = Vector{UInt8}(undef,3*height*width)
    for (number,group) in enumerate(regions.groups)
        root = minimum(y*width+x for (x,y,_) in group)
        for (x,y,color) in group
            regions.owner[y+1,x+1]==number || error("Region owner and member disagree")
            i = 3*(y*width+x)
            bytes[i+1] = UInt8(root >> 8)
            bytes[i+2] = UInt8(root & 255)
            bytes[i+3] = color
        end
    end
    return content_hash(bytes)
end

"""Identify every shared and exterior edge count by canonical public component roots."""
function region_boundary_digest(regions::FrameRegions)
    width = size(regions.owner,2)
    roots = [minimum(y*width+x for (x,y,_) in g) for g in regions.groups]
    edges = Tuple{Int,Int,Int}[]
    for ((a,b),length) in regions.boundaries
        lo,hi = minmax(roots[a],roots[b])
        push!(edges,(lo,hi,length))
    end
    for (i,n) in pairs(regions.exterior)
        n>0 && push!(edges,(-1,roots[i],n))
    end
    return content_hash(join((string(a,",",b,",",n,"\n") for (a,b,n) in sort!(edges))))
end

function frame_regions(frame)
    parts = color_components(frame)
    borders = Dict{Tuple{Int,Int},Int}()
    exterior = zeros(Int,length(parts.groups))
    height,width = size(frame)
    for y in axes(frame,1), x in axes(frame,2)
        region = parts.owner[y,x]
        exterior[region] += (x == 1) + (x == width) + (y == 1) + (y == height)
        for (dx,dy) in ((1,0),(0,1))
            checkbounds(Bool,parts.owner,y+dy,x+dx) || continue
            adjacent = parts.owner[y+dy,x+dx]
            region == adjacent && continue
            key = minmax(region,adjacent)
            borders[key] = get(borders,key,0)+1
        end
    end
    return FrameRegions(parts.groups,parts.owner,borders,exterior)
end

struct ReceiptWindow
    before_size::Union{Nothing,Tuple{Int,Int}}
    after_size::Tuple{Int,Int}
    alignment::Symbol
    edits::Vector{UInt8}
end

"""Adjacent public read windows. Alignment concerns screen coordinates only."""
struct ReceiptPattern
    event::String
    before::Union{Nothing,String}
    before_phase::Union{Nothing,Int}
    boundary::Symbol
    windows::Vector{ReceiptWindow}
    public_before::Union{Nothing,NamedTuple}
    public_after::NamedTuple
end

struct ReceiptRegions
    event::String
    frames::Vector{FrameRegions}
    differences::Vector{Union{Nothing,Int}}
    topology::Vector{Union{Nothing,NamedTuple}}
    transients::Union{Nothing,Set{UInt8}}
    pattern::Union{Nothing,ReceiptPattern}
end

# Older callers provide complete regions but no transient observation witness.
ReceiptRegions(event,frames,differences,topology) =
    ReceiptRegions(event,frames,differences,topology,nothing,nothing)

function region_partition_change(before,after,left::FrameRegions,right::FrameRegions)
    size(before) == size(after) || return (;status="incompatible_frame_domains",splits=[],merges=[])
    removed = BitSet()
    added = BitSet()
    for pixel in eachindex(before,after)
        before[pixel] == after[pixel] && continue
        push!(removed,left.owner[pixel])
        push!(added,right.owner[pixel])
    end
    overlap = Dict{Tuple{Int,Int},Int}()
    for pixel in eachindex(before,after)
        before[pixel] == after[pixel] || continue
        old,new = left.owner[pixel],right.owner[pixel]
        (old in removed || new in added) || continue
        key = (old,new)
        overlap[key] = get(overlap,key,0)+1
    end
    splits, merges = NamedTuple[], NamedTuple[]
    from = Dict{Int,Vector{Tuple{Int,Int}}}()
    to = Dict{Int,Vector{Tuple{Int,Int}}}()
    for ((old,new),count) in sort!(collect(overlap);by=first)
        push!(get!(Vector{Tuple{Int,Int}},from,old),(new,count))
        push!(get!(Vector{Tuple{Int,Int}},to,new),(old,count))
    end
    for (index,targets) in sort!(collect(from);by=first)
        length(targets) > 1 || continue
        push!(splits,(;before=index,after=targets,lost=length(left.groups[index])-sum(last,targets)))
    end
    for (index,sources) in sort!(collect(to);by=first)
        length(sources) > 1 || continue
        push!(merges,(;before=sources,after=index,gained=length(right.groups[index])-sum(last,sources)))
    end
    return (;status="observed_overlap",splits,merges)
end

# Keep a single, usable occurrence on the legacy interface. Each additional
# occurrence is an independent path, never an extra mandatory premise.
role_occurrences(role)=get(role,:occurrences,(role,))
role_signature(role)=(role.template,get(role,:members,nothing),get(role,:parent,nothing),get(role,:port,nothing))

function add_role_occurrences!(language,name,incoming;dependencies=nothing)
    old=get(language,name,nothing)
    if !isnothing(dependencies) && name in dependencies.invalid
        # The same language id cannot restore a directly withdrawn definition
        # while a previous complete path still exists. A different appearance
        # is not a new definition version.
        owner=get(dependencies.owners,name,nothing)
        if !isnothing(owner) && owner.origin.kind==:role_definition &&
                any(path->isdisjoint(path,dependencies.invalid),owner.origin.proof_paths)
            return NamedTuple[]
        end
    end
    previous=isnothing(old) || role_signature(old)!=role_signature(incoming) ? () : role_occurrences(old)
    fresh=NamedTuple[]
    for row in role_occurrences(incoming)
        role_signature(row)==role_signature(incoming) || error("Role occurrence has another definition")
        row in previous || row in fresh || push!(fresh,deepcopy(row))
    end
    isempty(fresh) && return fresh
    rows=NamedTuple[previous...;fresh...]
    if !isnothing(dependencies)
        live=findfirst(row->isdisjoint(row.reads,dependencies.invalid),rows)
        isnothing(live) && return NamedTuple[]
        first_row=rows[live]
        register_consumer!(dependencies,name,(;kind=:role_definition,
            definition=semantic_hash(role_signature(incoming)),proof_paths=[row.reads for row in rows]))
        filter!(row->isdisjoint(row.reads,dependencies.invalid),fresh)
    else
        first_row=first(rows)
    end
    language[name]=length(rows)==1 ? first_row : merge(first_row,(;occurrences=rows))
    return fresh
end

function live_role_occurrence(role,invalid)
    isnothing(role) && return nothing
    for row in role_occurrences(role)
        isdisjoint(row.reads,invalid) && return row
    end
    return nothing
end

# Bind a complete occurrence, never a union of individually usable edges.
# Fresh readers may select another occurrence of the same definition.
# A frozen reader passes its exact binding as the predicate instead.
function live_role_occurrence(index,name,role,select=Returns(true))
    isnothing(role) && return nothing
    isnothing(index) && return role
    name in index.invalid && return nothing
    entry=get(index.owners,name,nothing)
    !isnothing(entry) && entry.origin.kind===:role_definition &&
        entry.origin.definition==semantic_hash(role_signature(role)) || return nothing
    for row in role_occurrences(role)
        select(row) && role_signature(row)==role_signature(role) &&
            isdisjoint(row.reads,index.invalid) && row.reads in entry.origin.proof_paths &&
            all(ref->name in get(index.readers,ref,()),row.reads) && return row
    end
    return nothing
end

"""Recover split and merge witnesses from affected parent labels, with or without a click."""
function partition_role_candidates(prev,next,regions,before_ref;previous_regions=nothing,
        clicked_only=false,prior=nothing,entry=nothing,isolated=false)
    roles=Dict{String,NamedTuple}()
    (isolated || isnothing(regions) || !continuous_scene(prev,next) || next.action["id"]==7) && return roles
    first_frame=last(prev.frames)
    point=next.action["id"]==6 ? (next.action["x"],next.action["y"]) : nothing
    visible=!isnothing(point) && checkbounds(Bool,first_frame,point[2]+1,point[1]+1)
    clicked_only && !visible && return roles
    if !clicked_only
        !isnothing(prior) && !isnothing(entry) && !isnothing(regions.pattern) &&
            prior.event["event_id"]==before_ref && entry.event["event_id"]==regions.event &&
            prior.observation===prev && entry.observation===next || error("Partition needs its real receipt pair")
    end
    for (i,change) in pairs(regions.topology)
        size(next.frames[i])==size(first_frame) || break
        isnothing(change) && continue
        change.status=="observed_overlap" || break
        isempty(change.splits) && isempty(change.merges) && continue
        before=i>1 ? regions.frames[i-1] : isnothing(previous_regions) ? frame_regions(first_frame) :
            last(previous_regions.frames)
        after=regions.frames[i]
        for (side,parent,other,branches) in (("split",before,after,change.splits),("merge",after,before,change.merges))
            for branch in branches
                label=side=="split" ? branch.before : branch.after
                clicked=visible && parent.owner[point[2]+1,point[1]+1]==label
                clicked_only && !clicked && continue
                group=parent.groups[label]
                template=shape_template(group)
                x0,y0=anchor(group)
                portions=Dict{Int,Vector{Pixel}}()
                for (x,y,ink) in group
                    neighbor=other.owner[y+1,x+1]
                    part=first(other.groups[neighbor])[3]==ink ? neighbor : 0
                    push!(get!(Vector{Pixel},portions,part),(x-x0,y-y0))
                end
                count(!=(0),keys(portions))>=2 || error("Partition lost its common members")
                parent_frame=side=="merge" ? next.frames[i] : i==1 ? first_frame : next.frames[i-1]
                source=side=="split" && i==1 ? before_ref : regions.event
                phase=side=="merge" ? i : i-1
                pieces=[[(x+x0,y+y0,first(group)[3]) for (x,y) in part] for part in values(portions)]
                interpretation=member_binding(parent_frame,pieces,source;phase)
                !isnothing(interpretation) && interpretation.support==sort(group) || error("Unbound public partition")
                grouping=semantic_hash(interpretation.grouping)
                witness=(;event=regions.event,before_ref,phase=i-1,side,grouping)
                if clicked
                    witness=merge(witness,(;point))
                end
                if !clicked_only
                    # The changed part, not an invented contact, locates the
                    # parent in a non-click action or a remote response.
                    points=[(x+x0,y+y0) for (x,y) in get(portions,0,Pixel[])]
                    reading=read_effect_support(regions.pattern,prior,entry,points;from_phase=i-2,to_phase=i-1,role=grouping)
                    isempty(reading.unknown) && !isempty(points) && length(reading.changed)==length(points) ||
                        error("Unwitnessed component split or merge")
                    locator=minimum(points)
                    evidence=(;locator,changes=semantic_hash(reading.changed),writes=length(points),
                        origin=clicked ? "contact" : isnothing(point) ? "command" : "remote")
                    witness=merge(witness,(;evidence))
                end
                for members in values(portions)
                    sort!(members)
                    ref="partition-role/"*semantic_hash([template,members])
                    add_role_occurrences!(roles,ref,(;template,members,witness,reads=[before_ref,regions.event]))
                end
            end
        end
    end
    return roles
end

clicked_partition_roles(prev,next,regions,before_ref)=
    partition_role_candidates(prev,next,regions,before_ref;clicked_only=true)

function partition_role_receipt(roles)
    groups=Dict{String,NamedTuple}()
    for ref in sort!(collect(keys(roles))), row in role_occurrences(roles[ref])
        key=semantic_hash(row.witness)
        group=get!(()->(;row.witness,members=String[]),groups,key)
        push!(group.members,ref)
    end
    return [groups[k] for k in sort!(collect(keys(groups)))]
end

# The predecessor link is durable even across a reset or a scene boundary.
# Only a continuous public scene admits an inter-event pixel correspondence.
function continuous_scene(before::PublicObservation, after::PublicObservation)
    return before.game_id == after.game_id && before.guid == after.guid &&
        before.state == "NOT_FINISHED" && after.action["id"] != 0 && after.full_reset !== true &&
        before.levels_completed == after.levels_completed
end

"""Public boundary of one intervention. Frame ordinals are zero based."""
function receipt_query_boundary(before,after)
    reason = before.game_id!=after.game_id ? :different_game :
        before.guid!=after.guid ? :different_session :
        after.action["id"]==0 || getproperty(after,:full_reset)===true ? :reset :
        before.levels_completed!=after.levels_completed ? :level_boundary :
        before.state!="NOT_FINISHED" ? :inactive_predecessor : :continuous
    before_size=size(last(before.frames))
    sizes=size.(after.frames)
    history=reason!=:continuous ? reason : after.action["id"]==7 ? :isolated :
        after.state!="NOT_FINISHED" ? :terminal :
        any(!=(before_size),sizes) ? :frame_domain_changed : :continuous
    return (;reason,history,before_size,sizes,
        levels_before=before.levels_completed,levels_after=after.levels_completed,
        advanced=after.levels_completed>before.levels_completed,state=after.state,
        terminal=after.state in ("GAME_OVER","WIN"))
end

function query_window(boundary,window,phase;public_result=false,global_extent=false)
    index = window in (:final,:recovery) ? length(boundary.sizes)-1 : phase
    public_result && return (;readable=true,reason=:public_receipt,index)
    0<=index<length(boundary.sizes) || return (;readable=false,reason=:missing_phase,index)
    boundary.reason==:continuous || return (;readable=false,
        reason=window==:indexed ? :unknown_scene_at_phase : boundary.reason,index)
    global_extent && boundary.sizes[index+1]!=boundary.before_size &&
        return (;readable=false,reason=:changed_global_extent,index)
    return (;readable=true,reason=:observed,index)
end

function receipt_window(before,after,alignment)
    before_size = isnothing(before) ? nothing : size(before)
    after_size = size(after)
    if alignment == :aligned && before_size != after_size
        alignment = :changed_global_extent
    end
    edits = UInt8[]
    if alignment == :aligned
        for x in axes(after,2), y in axes(after,1)
            old,new = before[y,x],after[y,x]
            old == new && continue
            push!(edits,UInt8(x-1),UInt8(y-1),old,new)
        end
    end
    return ReceiptWindow(before_size,after_size,alignment,edits)
end

function receipt_window_counts(pattern::ReceiptPattern;include_edits=false,endpoint_view=nothing)
    changes=[w.alignment==:aligned ? length(w.edits)÷4 : nothing for w in pattern.windows]
    endpoint=last(receipt_endpoint_edits(pattern,endpoint_view))
    prior,current=pattern.public_before,pattern.public_after
    same_context=!isnothing(prior) && all(k->getproperty(prior,k)==getproperty(current,k),
        (:levels_completed,:state,:available_actions))
    counts=(;pattern.event,pattern.before,pattern.boundary,changes,
        final_changes=isnothing(endpoint) ? nothing : length(endpoint)÷4,same_context)
    include_edits || return counts
    return merge(counts,(;edit_digests=[w.alignment==:aligned ? content_hash(w.edits) : nothing for w in pattern.windows]))
end

receipt_public_reads(obs) = (;obs.state,obs.levels_completed,obs.win_levels,
    available_actions=Tuple(obs.available_actions),obs.full_reset)

function receipt_source_boundary(prior,current)
    isnothing(prior) || return receipt_query_boundary(prior,current).reason
    return current.action["id"]==0 || current.full_reset===true ? :reset : :missing_predecessor
end

# A terminal screen may still answer a previously issued pixel question.
# Only a live successor with every phase aligned can extend training.
function eligible_history(pattern,action,extent)
    pattern.boundary==:continuous && 1<=action<=6 &&
        !isnothing(pattern.public_before) && pattern.public_before.state=="NOT_FINISHED" &&
        pattern.public_after.state=="NOT_FINISHED" && !isempty(pattern.windows) &&
        all(w->w.alignment==:aligned && w.before_size==w.after_size==extent,pattern.windows)
end

function receipt_pattern(previous,entry)
    current = entry.observation
    prior = isnothing(previous) ? nothing : previous.observation
    earlier = isnothing(prior) ? nothing : last(prior.frames)
    boundary = receipt_source_boundary(prior,current)
    alignment = boundary == :continuous ? :aligned : boundary
    windows = ReceiptWindow[]
    for frame in current.frames
        push!(windows,receipt_window(earlier,frame,alignment))
        earlier,alignment = frame,:aligned
    end
    return ReceiptPattern(entry.event["event_id"],entry.event["before_ref"],
        isnothing(prior) ? nothing : length(prior.frames)-1,boundary,windows,
        isnothing(prior) ? nothing : receipt_public_reads(prior),receipt_public_reads(current))
end

"""Compose adjacent screen edits at each phase with the original pre-action read."""
function receipt_endpoint_edits(pattern::ReceiptPattern)
    if length(pattern.windows)==1
        window = only(pattern.windows)
        return [window.alignment==:aligned ? window.edits : nothing]
    end
    composed = Union{Nothing,Vector{UInt8}}[]
    current = Dict{Tuple{UInt8,UInt8},Tuple{UInt8,UInt8}}()
    aligned = true
    for (phase,window) in enumerate(pattern.windows)
        aligned &= window.alignment==:aligned
        if !aligned
            push!(composed,nothing)
            continue
        end
        edits = window.edits
        if phase>1 && isempty(edits)
            push!(composed,last(composed))
            continue
        end
        for i in 1:4:length(edits)
            point = (edits[i],edits[i+1])
            old,new = edits[i+2],edits[i+3]
            original,previous = get(current,point,(old,old))
            previous==old || error("Screen composition reads a different intermediate phase")
            if original==new
                delete!(current,point)
            else
                current[point] = (original,new)
            end
        end
        if phase==1
            push!(composed,edits)
            continue
        end
        data = UInt8[]
        sizehint!(data,4*length(current))
        for (x,y) in sort!(collect(keys(current)))
            old,new = current[(x,y)]
            push!(data,x,y,old,new)
        end
        push!(composed,data)
    end
    return composed
end

"""Pre-action-to-phase edits read within one confirmed receipt."""
mutable struct ReceiptEndpointView
    pattern::ReceiptPattern
    edits::Union{Nothing,Vector{Union{Nothing,Vector{UInt8}}}}
    readers::Union{Nothing,Set{Symbol}}
end

function receipt_endpoint_view(pattern;track_readers=false)
    (isnothing(pattern) || length(pattern.windows)<2) && return nothing
    return ReceiptEndpointView(pattern,nothing,track_readers ? Set{Symbol}() : nothing)
end

receipt_endpoint_edits(pattern,::Nothing;reader=nothing) = receipt_endpoint_edits(pattern)

function receipt_endpoint_edits(pattern,view::ReceiptEndpointView;reader=nothing)
    pattern === view.pattern || throw(ArgumentError("Endpoint edits belong to another receipt pattern"))
    if isnothing(view.edits)
        view.edits = receipt_endpoint_edits(pattern)
    end
    if !isnothing(view.readers) && !isnothing(reader)
        push!(view.readers,reader)
    end
    return view.edits
end

function receipt_regions(entry; previous=nothing,previous_regions=nothing)
    entry.event["completion"] == "confirmed" || error("Only confirmed receipts can publish regions")
    frames = entry.observation.frames
    entry.event["frame_count"] == length(frames) || error("Region receipt lost frames")
    regions = FrameRegions[]
    differences = Union{Nothing,Int}[]
    topology = Union{Nothing,NamedTuple}[]
    comparable = !isnothing(previous) && (!(entry.observation isa PublicObservation) ||
        continuous_scene(previous.observation,entry.observation))
    earlier = comparable ? last(previous.observation.frames) : nothing
    if !isnothing(previous)
        entry.event["before_ref"] == previous.event["event_id"] || error("Region receipt predecessor mismatch")
    end
    pattern = entry.observation isa PublicObservation ? receipt_pattern(previous,entry) : nothing
    transients = receipt_transient_colors(frames;baseline=earlier)
    prior = if !isnothing(previous_regions)
        isnothing(previous) && error("Region predecessor requires a confirmed receipt")
        previous_regions.event == previous.event["event_id"] || error("Cached region predecessor differs")
        last(previous_regions.frames)
    elseif !isnothing(earlier)
        frame_regions(earlier)
    end
    for (i,frame) in enumerate(frames)
        change = if !isnothing(pattern)
            window = pattern.windows[i]
            window.alignment == :aligned ? length(window.edits) ÷ 4 : nothing
        elseif !isnothing(earlier) && size(earlier) == size(frame)
            count(pair -> first(pair) != last(pair),zip(earlier,frame))
        end
        push!(differences,change)
        region = change == 0 ? prior : frame_regions(frame)
        transition = isnothing(earlier) || change == 0 ? nothing :
            region_partition_change(earlier,frame,prior,region)
        push!(regions,region)
        push!(topology,transition)
        earlier = frame
        prior = region
    end
    return ReceiptRegions(entry.event["event_id"],regions,differences,topology,transients,pattern)
end

function support_candidates(frame; max_support_pixels=nothing)
    (isnothing(max_support_pixels) || positive_integer(max_support_pixels)) || throw(ArgumentError("Invalid support limit"))
    parts = color_components(frame)
    capacity=isnothing(max_support_pixels) ? length(frame) : max_support_pixels
    candidates = filter(group -> length(group) <= capacity, parts.groups)
    adjacent = Set{Tuple{Int,Int}}()
    for y in axes(frame, 1), x in axes(frame, 2)
        a = parts.owner[y, x]
        for (dx, dy) in ((1, 0), (0, 1))
            u, v = x + dx, y + dy
            if checkbounds(Bool, frame, v, u)
                b = parts.owner[v, u]
                if a != b && length(parts.groups[a]) + length(parts.groups[b]) <= capacity
                    push!(adjacent, minmax(a, b))
                end
            end
        end
    end
    for (a, b) in sort!(collect(adjacent))
        push!(candidates, sort!(vcat(parts.groups[a], parts.groups[b])))
    end
    return candidates
end

struct SupportCorrespondence
    before::Vector{ColorCell}
    after::Vector{ColorCell}
    delta::Pixel
    source_before::Vector{PixelSource}
    source_after::Vector{PixelSource}
    full_after_candidate::Bool
end

function witnesses(cells, ref)
    return [PixelSource(ref.event_id, ref.frame_index, x, y, ref.interpretation) for (x, y, _) in cells]
end

function correspondence_candidates(before, after, source_before, source_after;
        max_support_pixels=nothing, max_work=250_000, max_witnesses=10_000)
    size(before) == size(after) || return (candidates=SupportCorrespondence[],
        complete=false, reason="frame_shape_changed", work=0)
    all(positive_integer, (max_work, max_witnesses)) || throw(ArgumentError("Invalid grounding budget"))
    supports_before = support_candidates(before; max_support_pixels)
    supports_after = Set(Tuple(support) for support in support_candidates(after; max_support_pixels))
    by_color = [Pixel[] for _ in 1:16]
    for y in axes(after, 1), x in axes(after, 2)
        push!(by_color[Int(after[y, x]) + 1], (x - 1, y - 1))
    end
    candidates = SupportCorrespondence[]
    work = 0
    for shape in supports_before
        px, py, color = argmin(cell -> length(by_color[Int(cell[3]) + 1]), shape)
        for (x, y) in by_color[Int(color) + 1]
            if work + length(shape) > max_work || length(candidates) >= max_witnesses
                return (candidates=candidates, complete=false, reason="grounding_budget", work=work)
            end
            work += length(shape)
            dx, dy = x - px, y - py
            all(shape) do (u, v, pigment)
                q, r = u + dx + 1, v + dy + 1
                checkbounds(Bool, after, r, q) && after[r, q] == pigment
            end || continue
            support = [(u + dx, v + dy, pigment) for (u, v, pigment) in shape]
            push!(candidates, SupportCorrespondence(shape, support, (dx, dy),
                witnesses(shape, source_before), witnesses(support, source_after),
                Tuple(support) in supports_after))
        end
    end
    return (candidates=candidates, complete=true, reason=nothing, work=work)
end

function ground_event(previous, current; interpretation="finite-pixel-v1", kwargs...)
    current.event["before_ref"] == previous.event["event_id"] ||
        throw(ArgumentError("Grounding requires the committed predecessor"))
    before_frames = previous.observation.frames
    after_frames = current.observation.frames
    pre = (event_id=previous.event["event_id"], frame_index=length(before_frames) - 1, interpretation=interpretation)
    post = (event_id=current.event["event_id"], frame_index=length(after_frames) - 1, interpretation=interpretation)
    before, after = last(before_frames), last(after_frames)
    result = correspondence_candidates(before, after, pre, post; kwargs...)
    # A difference indexes evidence. It does not define the support of a role.
    changed = frame_difference(before, after)
    return merge(result, (action=current.observation.action, changed=changed,
        before_event=pre.event_id, after_event=post.event_id, scope="adjacent_components_integer_translation"))
end

function scene_transform_candidates(correspondences)
    grouped = Dict{Pixel,Vector{SupportCorrespondence}}()
    for candidate in correspondences
        candidate.delta == (0, 0) && continue
        push!(get!(Vector{SupportCorrespondence}, grouped, candidate.delta), candidate)
    end
    return filter(collect(grouped)) do (_, witnesses)
        any(isdisjoint(a.before, b.before) for a in witnesses for b in witnesses)
    end
end

"""Separate changes inside the aligned domain from newly visible members.

The source and target lists describe a proposed binding, in their respective
screen coordinates. Occurrence labels keep co-located roles distinct. A
missing source or target is accounted for without inventing a new reading.
"""
function visible_members(source,target,shift,diagram=nothing;block=16)
    A=AdjacentEffects
    function registered(rows,delta)
        A.RegisteredReading[A.RegisteredReading((r.role,r.window,r.occurrence),r.site.+delta,r.value)
                            for r in rows]
    end
    A.registered_section(registered(source,shift),registered(target,(0,0)),diagram;block)
end
