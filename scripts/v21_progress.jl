# Search preferences only. No preference here is an object identity, a
# causal qualification or an inferred game goal. The public SDK settles it.
const SiteWrite=NTuple{3,Int}
const Stroke=NTuple{5,Int}
const ScreenPoint=CartesianIndex{2}
include(joinpath(@__DIR__,"v21_relational_goals.jl"))
Base.@kwdef mutable struct Exploration
    relations::RelationalGoals.Evidence=RelationalGoals.Evidence()
    last::Union{Nothing,Command}=nothing
    attempts::Dict{Int,Int}=Dict()
    bindings::Dict{Command,Int}=Dict()
    surface::Dict{Tuple{Command,UInt8},Int}=Dict()
    colors::Dict{UInt8,Int}=Dict()
    useful::Dict{UInt8,Int}=Dict()
    usage::Dict{SiteWrite,Int}=Dict()
    visits::Dict{Tuple{String,Command},Int}=Dict()
    effects::Dict{Int,Int}=Dict()
    idle::Int=0
    age::Int=0
    last_gain::Int=0
    level::Int=0
    archive::AdjacentEffects.EffectArchive=AdjacentEffects.EffectArchive()
end
bump!(table,key)=table[key]=get(table,key,0)+1
point_at(command)=CartesianIndex(command[3]+1,command[2]+1)
site(edit)=(edit[1],edit[2],edit[4])
function learn_control!(track,command,frame,actual)
    action=first(command)
    fresh=count(edit->!haskey(track.usage,site(edit)),actual)
    track.last_gain=fresh
    track.idle=fresh==0 ? track.idle+1 : 0
    track.last=command
    for edit in actual
        bump!(track.usage,site(edit))
    end
    if length(actual)>1
        bump!(track.effects,action)
        action==6 && bump!(track.useful,frame[point_at(command)])
    end
end

# Grow sampling sites from the screen itself. Floods only supply possible
# addresses. Each region remains open to additional probes after its centre.
function click_probes(track,frame)
    size(frame)==(64,64) || error("unknown public screen transform")
    visited=falses(size(frame))
    mass=zeros(Int,256)
    for value in frame
        mass[Int(value)+1]+=1
    end
    options=Tuple{NTuple{6,Int},Command}[]
    group=ScreenPoint[]
    for seed in CartesianIndices(frame)
        visited[seed] && continue
        value=frame[seed]
        empty!(group)
        push!(group,seed)
        visited[seed]=true
        for point in group, delta in (CartesianIndex(1,0),CartesianIndex(-1,0),CartesianIndex(0,1),CartesianIndex(0,-1))
            near=point+delta
            if checkbounds(Bool,frame,near) && !visited[near] && frame[near]==value
                visited[near]=true
                push!(group,near)
            end
        end
        area=length(group)
        vertical=sum(point->point[1],group)
        horizontal=sum(point->point[2],group)
        command_at(point)=(6,point[2]-1,point[1]-1)
        tried(point)=get(track.surface,(command_at(point),value),0)
        distance(point)=(point[1]*area-vertical)^2+(point[2]*area-horizontal)^2
        selected=group[argmin([(tried(point),distance(point)) for point in group])]
        command=command_at(selected)
        exposure=get(track.colors,value,0)
        success=get(track.useful,value,0)
        missed=exposure-success
        pressure=div(1000*(missed+1),success+1)
        # Spread over regions and then within them. A previously ineffective
        # color stays reachable. A changed value starts a new binding.
        key=(sum(tried,group),pressure,tried(selected),mass[Int(value)+1],-area,get(track.bindings,command,0))
        push!(options,(key,command))
    end
    sort!(options)
    probes=Command[last(first(options))]
    # Expose an independent address for causal discrimination, preferably
    # changing a single coordinate, then a previously productive binding.
    initial=first(probes)
    rival=findfirst(entry->count(identity,initial .!= last(entry))==1,options)
    if !isnothing(rival)
        push!(probes,last(options[rival]))
    elseif length(options)>1
        push!(probes,last(options[2]))
    end
    # Continue a parameterized action when the last public outcome
    # still expanded the set of writes. It competes on the same terms.
    if track.last!==nothing && track.last[1]==6 && track.last_gain>1
        push!(probes,track.last)
    end
    unique!(probes)
end

# For every candidate site, compare against all other explicit answers.
# Equalizer membership excludes shared writes. Unknown remains unknown.
function distinguish(forecasts,unchanged,compare,timed)
    lookup=[Dict((column,row)=>value for (phase,column,row,_,value) in proposal.edits if phase==0)
            for proposal in forecasts]
    comparisons=Tuple{Int,Int}[]
    owners=Tuple{Int,Int,Stroke}[]
    common=[Set{Stroke}() for _ in forecasts]
    for (index,proposal) in enumerate(forecasts), edit in proposal.edits
        phase,column,row,prior,value=edit
        phase==0 || continue
        if timed(edit)
            push!(common[index],edit)
            continue
        end
        for other in eachindex(forecasts)
            index==other && continue
            candidate=get(lookup[other],(column,row),unchanged[other][row+1,column+1] ? prior : -1)
            candidate<0 && continue
            timed((phase,column,row,prior,candidate)) && continue
            push!(comparisons,(value,candidate))
            push!(owners,(index,other,edit))
        end
    end
    # Keep the rival that witnessed each comparison. A union of incompatible
    # contrasts cannot be tested by executing a single alternative command.
    witnessed=[Stroke[] for _ in forecasts, _ in forecasts]
    if !isempty(comparisons)
        matches=compare(comparisons)
        length(matches)==length(owners) || error("incomplete comparison")
        for (position,(index,other,edit)) in enumerate(owners)
            push!(matches[position] ? common[index] : witnessed[index,other],edit)
        end
    end
    targets=[Stroke[] for _ in forecasts]
    rivals=collect(eachindex(forecasts))
    for index in eachindex(forecasts), other in eachindex(forecasts)
        index==other && continue
        distinct=filter!(edit->edit ∉ common[index],witnessed[index,other])
        if length(distinct)>length(targets[index])
            targets[index]=distinct
            rivals[index]=other
        end
    end
    common,targets,rivals,length(comparisons)
end

function pursue!(track,memory,frame,allowed,compare)
    available=sort(unique(allowed))
    commands=Command[(action,-1,-1) for action in available if action!=6 && action!=7]
    6 in available && append!(commands,click_probes(track,frame))
    # Probe undo once, in isolation, after observing the other public actions.
    # Thereafter it can be requested only after unproductive exploration.
    if 7 in available && (isempty(commands) || (track.last!==nothing && track.last[1]!=7 &&
       (all(command->haskey(track.attempts,first(command)),commands) && !haskey(track.attempts,7) ||
        track.idle>length(commands))))
        commands=Command[(7,-1,-1)]
    end
    isempty(commands) && error("public menu empty")
    unchanged=[falses(size(frame)) for _ in commands]
    bindings=[AdjacentEffects.context_forecast(track.archive,memory,frame,command,unchanged[index])
              for (index,command) in enumerate(commands)]
    forecasts=[binding.prediction for binding in bindings]
    screen=String(copy(vec(frame)))
    temporal=get(memory.fibers,AdjacentEffects.TemporalKey,nothing)
    timed(edit)=!isnothing(temporal) && AdjacentEffects.time_explains(temporal.sequence,edit)
    common,targets,rivals,comparisons=distinguish(forecasts,unchanged,compare,timed)
    scores=NTuple{7,Int}[]
    for (index,proposal) in enumerate(forecasts)
        command=commands[index]
        action=first(command)
        attempts=get(track.attempts,action,0)
        repeated=get(track.visits,(screen,command),0)
        active=[edit for edit in proposal.edits if edit[1]==0 && edit ∉ common[index]]
        new=count(edit->!haskey(track.usage,site(Base.tail(edit))),active)
        # Use a precommitted local objective only where the competing
        # prediction is known and different. Exploration has no such claim.
        target=targets[index]
        continuing=track.last==command && track.last_gain>1
        useful=get(track.effects,action,0)
        expectancy=div(1000*(useful+1),attempts+2)
        exploration=round(Int,1000*sqrt(log(track.age+2)/(attempts+1)))
        utility=expectancy+exploration+round(Int,300*log1p(new)+100*log1p(count(edit->!haskey(track.usage,site(Base.tail(edit))),target)))
        # Commit to discovery while the observed front expands. A contradiction
        # or a repeated effect immediately releases the command.
        push!(scores,(Int(attempts==0),-repeated,Int(continuing),utility,
                      -get(track.bindings,command,0),-attempts,-index))
    end
    relation=RelationalGoals.rank(track.relations,frame,forecasts,targets,scores)
    index=relation.selected
    selected=forecasts[index]
    target=sort!(targets[index])
    rival=rivals[index]
    unchanged_targets=count(edit->unchanged[rival][edit[3]+1,edit[2]+1],target)
    local_unchanged_targets=forecasts[rival].recurrent ? 0 : unchanged_targets
    command=commands[index]
    clock=[edit for edit in selected.edits if first(edit)==0 && timed(edit)]
    route=(;clock,first_candidate=first(commands),overrode_first=index!=1,baseline=commands[rival],proposal=command,changed=rival!=index,
        commands,target,scores,relation,comparisons,shared=map(length,common),distinct=map(length,targets),
        unchanged_targets,local_unchanged_targets,transfer=bindings[index].transfer,context=bindings[index].context,
        prior_gain=track.last_gain,stalled=track.idle,continues=track.last==command,
        reads=sort!(unique!(reduce(vcat,[row.reads for row in forecasts]))))
    bump!(track.attempts,first(command))
    bump!(track.bindings,command)
    bump!(track.visits,(screen,command))
    if command[1]==6
        value=frame[point_at(command)]
        bump!(track.colors,value)
        bump!(track.surface,(command,value))
    end
    track.age+=1
    (;forecast=selected,route)
end
