# Unequal cardinality, an empty predecessor, or no one-to-one alignment
# must not block new writes. Index the response to the actual command at
# each public preimage, including unchanged pixels as counterevidence.
mutable struct SiteEvidence
    result::Int
    first_event::String
    repeated::Bool
end
mutable struct FrameFibers
    contexts::Dict{UInt128,SiteEvidence}
    reads::Set{String}
    predecessor_counts::Dict{String,Int}
end
FrameFibers()=FrameFibers(Dict{UInt128,SiteEvidence}(),Set{String}(),Dict{String,Int}())

# A missing predecessor is not an observed empty change.
previous_count(memory)=isnothing(memory.previous) ? -1 : length(memory.previous.endpoint)

# Collision-free base-257 encoding of the local public 3 x 3 readings.
# No direction of movement, color role, or object partition is prescribed.
@inline function neighborhood(frame,column,row)
    code=zero(UInt128)
    for horizontal in (column-1):(column+1), vertical in (row-1):(row+1)
        value=checkbounds(Bool,frame,vertical,horizontal) ?
            Int(@inbounds frame[vertical,horizontal]) : 256
        code=code*257+UInt128(value)
    end
    code
end

function learn_sites!(memory,change,frame)
    fibers=get!(FrameFibers,memory.fibers,change.command)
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
    for column in axes(frame,2), row in axes(frame,1)
        key=neighborhood(frame,column,row)
        value=Int(result[row,column])
        record=get(fibers.contexts,key,nothing)
        if isnothing(record)
            fibers.contexts[key]=SiteEvidence(value,change.event,false)
        else
            record.result==value || (record.result=-1)
            record.repeated |= record.first_event!=change.event
        end
    end
end

function complete_endpoint!(output,confirmed,reads,memory,command,frame,expects_empty,contested)
    first(command)==7 && return (expects_empty,0,false)
    fibers=get(memory.fibers,command,nothing)
    isnothing(fibers) && return (expects_empty,0,false)
    union!(reads,fibers.reads)
    if !isnothing(memory.previous)
        push!(reads,memory.previous.before,memory.previous.event)
    end
    exact=get(memory.alternatives,String(copy(vec(frame))),nothing)
    if !isnothing(exact) && haskey(exact,command)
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
            return (isempty(endpoint),0,true)
        end
    end
    present=Set((entry[2],entry[3]) for entry in output if first(entry)==0)
    added=0
    for column in axes(frame,2),row in axes(frame,1)
        ((column-1,row-1) in present || (column-1,row-1) in contested) && continue
        record=get(fibers.contexts,neighborhood(frame,column,row),nothing)
        prior=Int(frame[row,column])
        if !isnothing(record) && record.repeated && record.result>=0 && record.result!=prior
            push!(output,(0,column-1,row-1,prior,record.result))
            added+=1
        end
    end
    # New local writes get no control right merely from this analogy.
    (expects_empty && isempty(present) && added==0,added,false)
end
