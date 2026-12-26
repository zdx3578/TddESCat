# One concrete pattern per public command. A new anchor replaces an
# incomparable image. A level change can still have a comparable first
# *image*, but it never becomes an ordinary training transition.
const Address = NTuple{2,Int}
const PublicImage = Matrix{UInt8}
const ImageDelta = Union{PublicImage,Vector{Edit}}

struct ActionFrameDiff
    event::String
    before::Union{Nothing,String}
    command::Command
    boundary::Symbol
    initial::Union{Nothing,PublicImage}
    windows::Vector{ImageDelta}
    endpoint::Union{Nothing,Vector{Edit}}
    menu::Vector{Int}
    progress::Tuple{Int,Int}
end

function write_edits!(frame,rows)
    seen=Set{Address}()
    for (x,y,prior,value) in rows
        prior!=value && (x,y) ∉ seen && frame[y+1,x+1]==prior ||
            error("duplicate or noncontiguous edit")
        push!(seen,(x,y))
        frame[y+1,x+1]=value
    end
    frame
end

function action_frame_diff(event,before,command,initial,frames;boundary=:continuous,
                           menu=Int[],progress=(-1,-1))
    isempty(frames) && error("absent public frame")
    first(command)==0 && (boundary=:reset)
    first(command)==7 && boundary==:continuous && (boundary=:isolated)
    progress[1]!=progress[2] && boundary==:continuous && (boundary=:level_boundary)
    anchor=isnothing(initial) || boundary in (:reset,:missing_predecessor,:different_game,:different_session)
    previous=anchor ? nothing : initial
    windows=ImageDelta[]
    comparable=!anchor
    for image in frames
        if isnothing(previous) || size(previous)!=size(image)
            push!(windows,copy(image))
            comparable=false
        else
            push!(windows,edits(previous,image))
        end
        previous=image
    end
    if !comparable && boundary==:continuous
        boundary=anchor ? :missing_predecessor : :frame_domain_changed
    end
    net=!comparable ? nothing : length(windows)==1 ? first(windows) : edits(initial,last(frames))
    ActionFrameDiff(event,before,command,boundary,isnothing(initial) ? nothing : copy(initial),
                    windows,net,collect(menu),progress)
end

function replay(pattern::ActionFrameDiff;visit=(phase,image)->nothing)
    image=isnothing(pattern.initial) ? nothing : copy(pattern.initial)
    for (phase,window) in pairs(pattern.windows)
        if window isa PublicImage
            image=copy(window)
        else
            isnothing(image) && error("missing anchor")
            write_edits!(image,window)
        end
        visit(phase,image)
    end
    if !isnothing(pattern.endpoint)
        write_edits!(copy(pattern.initial),pattern.endpoint)==image ||
            error("inconsistent endpoint")
    end
    image
end

function change_view(pattern::ActionFrameDiff)
    pattern.boundary==:continuous && !isnothing(pattern.before) &&
        1<=first(pattern.command)<=6 && !isnothing(pattern.endpoint) ||
        throw(ArgumentError("not an ordinary transition"))
    Change(pattern.event,pattern.before,pattern.command,size(pattern.initial),
           Vector{Edit}[rows for rows in pattern.windows],pattern.endpoint)
end

function pattern_counts(pattern::ActionFrameDiff)
    changed=Set{Address}()
    counts=Union{Int,Nothing}[]
    for window in pattern.windows
        if window isa PublicImage
            push!(counts,nothing)
        else
            push!(counts,length(window))
            union!(changed,(row[1:2] for row in window))
        end
    end
    net=isnothing(pattern.endpoint) ? nothing : length(pattern.endpoint)
    restored=isnothing(net) ? nothing : length(changed)-net
    held=isnothing(net) ? nothing : length(pattern.initial)-length(changed)
    (;pattern.event,pattern.before,pattern.command,pattern.boundary,pattern.progress,
        counts,net,restored,held,incomparable=count(isnothing,counts))
end

# Values of a dimension are interned with equality, not by digest alone.
# Posting lists partition earlier events by the *set* of differing reads.
# No pair of historical pixel tables is materialized in the index.
const HistoryFields = (:action,:column,:row,:count,:windows,:relative,:input,:output,:placement)
struct SimilarityIndex
    postings::Vector{Dict{Any,BitSet}}
    known::Vector{BitSet}
end
SimilarityIndex()=SimilarityIndex([Dict{Any,BitSet}() for _ in HistoryFields],
                                  [BitSet() for _ in HistoryFields])

function edit_features(change)
    rows=change.endpoint
    _,x,y=change.command
    origin=isempty(rows) ? nothing : (minimum(first,rows),minimum(e->e[2],rows))
    relative=isnothing(origin) ? nothing : [row[1:2].-origin for row in rows]
    (first(change.command),x<0 ? nothing : x,y<0 ? nothing : y,length(rows),
        length.(change.windows),relative,[row[3] for row in rows],[row[4] for row in rows],origin)
end

function comparable_frontiers(index::SimilarityIndex,features,sources)
    # Each bucket contains references with exactly the same known and
    # differing fields. Unknown values have their own incomparable scope.
    buckets=Dict((0,0)=>BitSet(sources))
    for (i,value) in pairs(features)
        isnothing(value) && continue
        bit=1<<(i-1)
        known=index.known[i]
        equal=get(index.postings[i],value,BitSet())
        next=Dict{Tuple{Int,Int},BitSet}()
        for ((scope,diff),ids) in buckets
            comparable=intersect(ids,known)
            unknown=setdiff(ids,known)
            same=intersect(comparable,equal)
            other=setdiff(comparable,equal)
            isempty(unknown) || (next[scope,diff]=unknown)
            isempty(same) || (next[scope|bit,diff]=same)
            isempty(other) || (next[scope|bit,diff|bit]=other)
        end
        buckets=next
    end
    result=NamedTuple[]
    for ((scope,diff),ids) in buckets
        isempty(ids) && continue
        any(k->k[1]==scope && k[2]!=diff && k[2]&diff==k[2],keys(buckets)) && continue
        push!(result,(;scope,diff,ids))
    end
    sort!(result;by=r->(count_ones(r.diff),-count_ones(r.scope),-last(r.ids)))
end

function frontiers!(index::SimilarityIndex,change,n)
    features=edit_features(change)
    result=comparable_frontiers(index,features,1:n-1)
    for (i,value) in pairs(features)
        isnothing(value) && continue
        push!(get!(BitSet,index.postings[i],value),n)
        push!(index.known[i],n)
    end
    result
end

# A shared parameter is derived once per group and is substituted into
# every source edit. Both residuals have exact witnesses in the Changes.
function common_program(left,right,phase)
    phase<=min(length(left.windows),length(right.windows)) || return nothing
    earlier,later=rows_at(left,phase),rows_at(right,phase)
    result=compare_changes(earlier,later)
    programs=[(;operation,bindings=result.groups[operation]) for operation in sort!(collect(keys(result.groups)))]
    prior=setdiff(earlier,[row for p in programs for row in p.bindings])
    after=setdiff(later,[apply(row,p.operation) for p in programs for row in p.bindings])
    (;sources=(left.event,right.event),phase,programs,prior,after)
end

function expand_program(program)
    left=copy(program.prior)
    right=copy(program.after)
    for (;operation,bindings) in program.programs
        append!(left,bindings)
        append!(right,(apply(row,operation) for row in bindings))
    end
    (sort!(left),sort!(right))
end

"""Factor one net effect or one ordered step, retaining its raw residual."""
function factor_window(change,initial,phase=0;options...)
    0<=phase<=length(change.windows) || throw(ArgumentError("unknown public window"))
    change isa ActionFrameDiff && change.boundary!=:continuous &&
        throw(ArgumentError("incomparable window"))
    frame=copy(initial)
    for i in 1:phase-1
        write_edits!(frame,change.windows[i])
    end
    rows=phase==0 ? change.endpoint : change.windows[phase]
    diagram=effect_diagram(rows;options...)
    parts=factor_edits(diagram,frame,rows)
    (;event=change.event,command=change.command,phase,diagram,parts...)
end
