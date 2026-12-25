# An input-independent trajectory is a rival explanation for a predicted
# write. It can support a forecast but not a claim of command ownership.
# Reserve a non-command index for the prefix aggregate. It is cleared together
# with the other indices on every undo, reset or break in continuity.
const TemporalKey=(-2,-2,-2)
const Occurrences=Vector{NTuple{3,Int}}
mutable struct EditSequence
    steps::Int
    occurrences::Dict{NTuple{4,Int},Occurrences}
    forecast::Dict{Tuple{Int,Int},Tuple{Int,Int}}
end
EditSequence()=EditSequence(0,Dict{NTuple{4,Int},Occurrences}(),
                            Dict{Tuple{Int,Int},Tuple{Int,Int}}())

# Discrete observations of a constant rate with unknown phase. For every
# pair of prefixes the count discrepancy must lie strictly between -1 and 1.
# Midpoints select one feasible hypothesis. A later violation retires only
# this projection. The original observations and all other views remain.
function fitted_increment(counts)
    isempty(counts) && return nothing
    accumulated=cumsum([0;counts])
    lower=0.0
    upper=Inf
    for finish in 2:length(accumulated), start in 1:finish-1
        variation=accumulated[finish]-accumulated[start]
        span=finish-start
        lower=max(lower,(variation-1)/span)
        upper=min(upper,(variation+1)/span)
        upper>lower || return nothing
    end
    slope=(lower+upper)/2
    residual=accumulated.-slope.*(0:length(counts))
    phase=(maximum(residual)+minimum(residual)+1)/2
    (;slope,phase)
end
function inferred_increment(counts)
    fit=fitted_increment(counts)
    isnothing(fit) && return nothing
    floor(Int,fit.slope*(length(counts)+1)+fit.phase)-sum(counts)
end

function predict_sequence!(series,key,events)
    prior,observed,fixed_column,fixed_row=key
    length(events)>=4 || return
    if fixed_column>=0 || fixed_row>=0
        length(events)<length(series.occurrences[(prior,observed,-1,-1)]) || return
    end
    # Two occurrences propose a displacement. Require two more nonempty
    # events to reproduce it. Every silent step enters the rate calculation.
    count_events=1
    for index in 2:length(events)
        count_events+=Int(first(events[index])!=first(events[index-1]))
        count_events>=4 && break
    end
    count_events>=4 || return
    counts=zeros(Int,series.steps)
    for (moment,_,_) in events
        counts[moment]+=1
    end
    stride=reduce(gcd,counts)
    positions=[(column,row) for (_,column,row) in events]
    initial=first(events)[1]
    if positions[1]>positions[1+counts[initial]]
        start=1
        for frequency in counts
            frequency>1 && reverse!(positions,start,start+frequency-1)
            start+=frequency
        end
    end
    displacement=positions[stride+1].-positions[1]
    displacement==(0,0) && return
    all(index->positions[index].-positions[index-stride]==displacement,
        (stride+1):length(positions)) || return
    expected=inferred_increment(counts.÷stride)
    isnothing(expected) && return
    # A predicted pause covers only the next translated block.
    for epoch in 1:max(expected,1), point in @view positions[end-stride+1:end]
        address=point.+displacement.*epoch
        outcome=(prior,expected==0 ? prior : observed)
        old=get(series.forecast,address,outcome)
        series.forecast[address]=old==outcome ? outcome : (-1,-1)
    end
end

function update_sequence!(series,change)
    series.steps+=1
    for (column,row,prior,observed) in change.endpoint
        for grouping in ((-1,-1),(column,-1),(-1,row))
            events=get!(Occurrences,series.occurrences,(prior,observed,grouping...))
            push!(events,(series.steps,column,row))
        end
    end
    empty!(series.forecast)
    for (key,events) in series.occurrences
        predict_sequence!(series,key,events)
    end
end
function time_explains(series,edit)
    _,column,row,prior,observed=edit
    get(series.forecast,(column,row),nothing)==(prior,observed)
end
function apply_sequence!(values,series,frame)
    for ((column,row),(prior,observed)) in series.forecast
        checkbounds(Bool,frame,row+1,column+1) || continue
        prior>=0 && frame[row+1,column+1]==prior || continue
        values[row+1,column+1]=observed
    end
end

# Unequal cardinality, an empty predecessor, or no one-to-one alignment
# must not block new writes. Index the response to the actual command at
# each public preimage, including unchanged pixels as counterevidence.
const LocalPatch=NTuple{9,UInt32}
struct LocalResult
    identity::UInt32
    result::Int16       # -1 after a disagreement, otherwise the actual color
    first_event::Int32  # zero once at least two different actions support this key
end
const PatchScale=Dict{LocalPatch,LocalResult}
mutable struct FrameFibers
    scales::Vector{PatchScale}
    reads::Set{String}
    predecessor_counts::Dict{String,Int}
    sequence::EditSequence
end
FrameFibers()=FrameFibers(PatchScale[],Set{String}(),Dict{String,Int}(),EditSequence())

# A missing predecessor is not an observed empty change.
previous_count(memory)=isnothing(memory.previous) ? -1 : length(memory.previous.endpoint)

# Group exact small neighborhoods into labels. Expand only with public labels.
# Per-action identity zero denotes a border and never an in-bounds context.
function patch(frame,column,row,distance)
    ntuple(Val(9)) do index
        horizontal=column+((index-1)÷3-1)*distance
        vertical=row+((index-1)%3-1)*distance
        checkbounds(Bool,frame,vertical,horizontal) ?
            (@inbounds frame[vertical,horizontal]) : UInt32(0)
    end
end
# Doubling the offset yields nested, overlapping neighborhoods of radii
# 1, 3, 7 and 15. Outside labels are 0, unmatched labels never interned.
# The innermost abstraction alone needs replication across action events.
const LAST_LOCAL_OFFSET=8
function patch_scan!(fibers,frame,observed,event,command;require_repeated=false,timed=nothing)
    codes=UInt32.(frame).+UInt32(1)
    # A bound point is a second channel on the public input, not a color.
    # UInt8 + 1 lies in 1..256. Marked values lie in 257..512.
    _,column,row=command
    if checkbounds(Bool,codes,row+1,column+1)
        codes[row+1,column+1]+=UInt32(256)
    end
    expanded=similar(codes)
    learning=!isnothing(observed)
    result=learning ? nothing : fill(-1,size(frame))
    distance=1
    layer=0
    while distance<=LAST_LOCAL_OFFSET
        layer+=1
        if layer>length(fibers.scales)
            learning || break
            push!(fibers.scales,PatchScale())
        end
        scale=fibers.scales[layer]
        for column in axes(frame,2),row in axes(frame,1)
            key=patch(codes,column,row,distance)
            record=get(scale,key,nothing)
            if learning
                # A known clock write has an observed value but carries no
                # evidence of the command-specific value, including a hold.
                value=!isnothing(timed) && (column-1,row-1) in timed ? -1 : Int(observed[row,column])
                if isnothing(record)
                    length(scale)<typemax(UInt32)-1 || error("local label space exhausted")
                    record=LocalResult(length(scale)+1,value,event)
                    scale[key]=record
                else
                    outcome=record.result==value ? value : -1
                    witness=record.first_event==event ? event : 0
                    updated=LocalResult(record.identity,outcome,witness)
                    record==updated || (scale[key]=updated)
                end
            elseif !isnothing(record) && record.result>=0 && ((layer>1 && !require_repeated) || record.first_event==0)
                result[row,column]=record.result
            end
            expanded[row,column]=isnothing(record) ? typemax(UInt32) : record.identity
        end
        codes,expanded=expanded,codes
        distance*=2
    end
    result
end
# Local patches share parameters. Exact histories still require the full command.
command_key(command)=(first(command),-1,-1)
function learn_sites!(memory,change,frame)
    fibers=get!(FrameFibers,memory.fibers,command_key(change.command))
    push!(fibers.reads,change.before,change.event)
    if !isnothing(memory.previous)
        push!(fibers.reads,memory.previous.before,memory.previous.event)
    end
    fibers.predecessor_counts[change.event]=previous_count(memory)
    result=copy(frame)
    for (column,row,prior,observed) in change.endpoint
        result[row+1,column+1]==prior || error("invalid preimage")
        result[row+1,column+1]=observed
    end
    patch_scan!(fibers,frame,result,length(fibers.predecessor_counts),change.command)
    series=get!(FrameFibers,memory.fibers,TemporalKey)
    update_sequence!(series.sequence,change)
    push!(series.reads,change.before,change.event)
    nothing
end

function complete_endpoint!(output,confirmed,reads,memory,command,frame,expects_empty,contested;
                            unchanged=nothing)
    # A missing edit alone never proves a hold. Reused masks must also be
    # empty on a boundary, before any observation, and on isolated undo.
    if !isnothing(unchanged)
        axes(unchanged)==axes(frame) || throw(DimensionMismatch("hold mask and public frame"))
        fill!(unchanged,false)
    end
    first(command)==7 && return (expects_empty,0,false)
    fibers=get(memory.fibers,command_key(command),nothing)
    series=get(memory.fibers,TemporalKey,nothing)
    isnothing(series) && return (expects_empty,0,false)
    union!(reads,series.reads)
    filter!(edit->!time_explains(series.sequence,edit),confirmed)
    isnothing(fibers) || union!(reads,fibers.reads)
    if !isnothing(memory.previous)
        push!(reads,memory.previous.before,memory.previous.event)
    end
    function exclude_ambiguous!()
        for (column,row) in contested
            unchanged[row+1,column+1]=false
        end
        # A clock pause cannot establish an action-specific contrast.
        for ((column,row),(prior,_)) in series.sequence.forecast
            checkbounds(Bool,frame,row+1,column+1) || continue
            if prior<0 || frame[row+1,column+1]==prior
                unchanged[row+1,column+1]=false
            end
        end
    end
    exact=get(memory.alternatives,String(copy(vec(frame))),nothing)
    if !isnothing(fibers) && !isnothing(exact) && haskey(exact,command)
        sources=exact[command]
        # Exact temporal supports take precedence. Eliminate this one
        # distinction only after distinct actual bindings agree. A known
        # disagreement stays local to that screen, command and count.
        count_before=previous_count(memory)
        prior_counts=[fibers.predecessor_counts[source.event] for source in sources]
        matching=findall(==(count_before),prior_counts)
        supports=isempty(matching) ? sources : sources[matching]
        can_bind=!isempty(matching) || length(unique(prior_counts))>1
        endpoint=first(supports).endpoint
        if can_bind && all(source->source.endpoint==endpoint,supports)
            filter!(entry->first(entry)!=0,output)
            append!(output,((0,edit...) for edit in endpoint))
            intersection=Set(output)
            filter!(in(intersection),confirmed)
            if !isnothing(unchanged)
                fill!(unchanged,true)
                for (column,row,_,_) in endpoint
                    unchanged[row+1,column+1]=false
                end
                exclude_ambiguous!()
            end
            return (isempty(endpoint),0,true)
        end
    end
    # A learned unchanged value is evidence against a projected write. Remove
    # stale control targets too. Intermediate window claims stay separate.
    added=0
    values=isnothing(fibers) ? fill(-1,size(frame)) : patch_scan!(fibers,frame,nothing,nothing,command)
    if !isnothing(unchanged)
        unchanged .= values .== frame
        exclude_ambiguous!()
    end
    apply_sequence!(values,series.sequence,frame)
    filter!(output) do edit
        phase,column,row,_,observed=edit
        phase!=0 && return true
        value=values[row+1,column+1]
        value<0 || value==observed
    end
    updated=Set(output)
    filter!(in(updated),confirmed)
    present=Set((entry[2],entry[3]) for entry in output if first(entry)==0)
    for column in axes(frame,2),row in axes(frame,1)
        ((column-1,row-1) in present || (column-1,row-1) in contested) && continue
        value=values[row,column]
        prior=Int(frame[row,column])
        if value>=0 && value!=prior
            push!(output,(0,column-1,row-1,prior,value))
            added+=1
        end
    end
    # New local writes get no control right merely from this analogy.
    (expects_empty && isempty(present) && added==0,added,false)
end
