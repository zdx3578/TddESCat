# A level-scoped index of independent, settled public transitions. No
# predecessor edge is ever constructed across a break in continuity.
struct EffectCase
    frame::Matrix{UInt8}
    command::Command
    event::String
    before::String
    transferable::Set{Edit}
    outcome::Matrix{UInt8}
    support::Vector{Edit}
    timed::Set{Tuple{Int,Int}}
end

struct EffectArchive
    cases::Dict{Int,Vector{EffectCase}}
    events::Set{String}
    local_index::Dict{Int,FrameFibers}
end
EffectArchive()=EffectArchive(Dict{Int,Vector{EffectCase}}(),Set{String}(),Dict{Int,FrameFibers}())

function remember_effect!(archive,frame,change,clock)
    action=first(change.command)
    1<=action<=6 || error("cannot index an isolated action")
    size(frame)==change.extent || error("incompatible source extent")
    change.event in archive.events && error("duplicate effect event")
    push!(archive.events,change.event)
    edits=setdiff(Set(change.endpoint),Set(Base.tail(edit) for edit in clock))
    outcome=copy(frame)
    for (column,row,prior,value) in change.endpoint
        outcome[row+1,column+1]==prior || error("unaligned observation")
        outcome[row+1,column+1]=value
    end
    timed=Set{Tuple{Int,Int}}((column,row) for (phase,column,row,prior,value) in clock
                             if phase==0 && outcome[row+1,column+1]==value && frame[row+1,column+1]==prior)
    index=get!(FrameFibers,archive.local_index,action)
    patch_scan!(index,frame,outcome,length(archive.events),change.command;timed)
    record=EffectCase(copy(frame),change.command,change.event,change.before,edits,
                      outcome,spatial_support(change,frame,timed),timed)
    push!(get!(Vector{EffectCase},archive.cases,action),record)
    nothing
end

# A provisional binding, not an object identity. A new click must preserve
# the entire rectangle between the old and new arguments on BOTH inputs.
function binding_agrees(source,frame,command)
    size(frame)==size(source.frame) && first(source.command)==first(command) || return false
    first(command)==6 || return source.command==command
    _,column,row=command
    _,old_column,old_row=source.command
    origin=frame[row+1,column+1]
    for horizontal in min(column,old_column)+1:max(column,old_column)+1,
        vertical in min(row,old_row)+1:max(row,old_row)+1
        frame[vertical,horizontal]==source.frame[vertical,horizontal]==origin || return false
    end
    true
end

function input_distance(left,right)
    distance=0
    @inbounds @simd for index in eachindex(left,right)
        distance+=left[index]!=right[index]
    end
    distance
end

# Freeze first, then meet the effects of ALL nearest compatible witnesses.
# A tie with a silent observation removes the corresponding write.
function extend_effect(archive,memory,frame,proposal,unchanged,contested)
    command=proposal.command
    pool=get(archive.cases,first(command),nothing)
    inactive=(;distance=-1,witnesses=String[],candidates=0,inserted=Edit[],disputed=0)
    (isnothing(pool) || proposal.recurrent || first(command)==7) && return proposal,inactive
    nearest=EffectCase[]
    best=typemax(Int)
    dependencies=Set(proposal.reads)
    for source in pool
        push!(dependencies,source.before,source.event)
        binding_agrees(source,frame,command) || continue
        distance=input_distance(source.frame,frame)
        distance>best && continue
        if distance<best
            empty!(nearest)
            best=distance
        end
        push!(nearest,source)
    end
    reviewed=merge(proposal,(;reads=sort!(collect(dependencies))))
    isempty(nearest) && return reviewed,inactive
    shared=copy(first(nearest).transferable)
    for source in @view nearest[2:end]
        intersect!(shared,source.transferable)
    end
    occupied=Set((edit[2],edit[3]) for edit in proposal.edits if first(edit)==0)
    temporal=get(memory.fibers,TemporalKey,nothing)
    additions=Edit[]
    for edit in shared
        column,row,prior,_=edit
        site=(column,row)
        frame[row+1,column+1]==prior || continue
        (site in occupied || site in contested) && continue
        !isnothing(temporal) && haskey(temporal.sequence.forecast,site) && continue
        push!(additions,edit)
    end
    witnesses=[source.event for source in nearest]
    candidates=length(additions)
    # One address is the unit on each side. Demand a strict surplus of
    # reusable new writes over differences in the public input.
    if candidates<=best
        return reviewed,merge(inactive,(;distance=best,witnesses,candidates))
    end
    edits=copy(proposal.edits)
    disputed=0
    for (column,row,prior,value) in sort!(additions)
        disputed+=unchanged[row+1,column+1]
        unchanged[row+1,column+1]=false
        push!(edits,(0,column,row,prior,value))
    end
    # Inferred effects never inherit the control confirmations of a source.
    result=merge(reviewed,(;edits=sort!(edits),predicted=proposal.predicted+candidates,
                           added=proposal.added+candidates,expects_empty=false))
    result,(;distance=best,witnesses,candidates,inserted=additions,disputed)
end

function effect_forecast(archive,memory,frame,command,unchanged)
    contested=Set{Tuple{Int,Int}}()
    base=freeze(memory,frame,command;unchanged,contested)
    prediction,transfer=extend_effect(archive,memory,frame,base,unchanged,contested)
    (;base,prediction,transfer)
end
