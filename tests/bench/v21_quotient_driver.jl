# Live stdin protocol used with PublicSDK. No game id, state internals,
# scores, captured predictions or future frames are exposed to the learner.
include(joinpath(@__DIR__,"..","..","julia","TddESCat","src","AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
const Command=Effects.Command
const Edit=Effects.Edit

# Output contains only internal fixed keys, version numbers and integer data.
wire(value::Integer)=string(value)
wire(value::Bool)=value ? "true" : "false"
function wire(value::Union{Symbol,AbstractString})
    occursin(r"^[A-Za-z0-9_.-]+$",string(value)) || error("invalid wire token")
    string('"',value,'"')
end
wire(value::Union{Tuple,AbstractVector})="["*join(wire.(value),",")*"]"
wire(value::Union{NamedTuple,AbstractDict})="{"*join((wire(key)*":"*wire(item) for (key,item) in pairs(value)),",")*"}"

mutable struct Episode
    learner::Effects.Memory
    frame::Matrix{UInt8}
    pending::Union{Nothing,Command}
    menu::Vector{Int}
    attempts::Dict{Command,Int}
    visits::Dict{Int,Int}
    pair_visits::Dict{Tuple{Int,Int},Int}
    sequence::Int
end
Episode(worker)=Episode(Effects.Memory(;quotient=worker),zeros(UInt8,0,0),nothing,Int[],Dict(),Dict(),Dict(),0)

# Pick actual members (never a mean outside the colour class). Retain
# previously tried locations where the screen has changed, permitting
# intervention on the same address after a changed context.
function click_menu(episode)
    frame=episode.frame
    regions=Dict{UInt8,Vector{Command}}()
    for index in CartesianIndices(frame)
        row,column=Tuple(index)
        push!(get!(Vector{Command},regions,frame[index]),(6,column-1,row-1))
    end
    commands=Command[]
    for color in sort!(collect(keys(regions));by=color->(length(regions[color]),color))
        members=regions[color]
        target=members[cld(length(members),2)]
        push!(commands,target)
    end
    append!(commands,sort!([location for location in keys(episode.attempts) if location[1]==6]))
    unique!(commands)
    sort!(commands;by=command->get(episode.attempts,command,0))
    probes=Effects.quotient_click_candidates(episode.learner,frame,episode.attempts)
    previous=episode.learner.previous
    # Preserve the V21 archive's single-site comparison and click prerequisite.
    probe=isnothing(previous) || previous.command[1]!=6 || isempty(probes) ? nothing : first(probes).command
    isnothing(probe) || probe in commands || push!(commands,probe)
    commands
end

function legal_choices(episode)
    menu=sort(episode.menu)
    !isempty(menu) && allunique(menu) && all(action->1<=action<=7,menu) || error("illegal public menu")
    # Undo is an isolated intervention, never a rival or a training example.
    if 7 in menu && (length(menu)==1 || !haskey(episode.visits,7))
        return Command[(7,-1,-1)]
    end
    ordinary=filter(!=(7),menu)
    # Repeating the same round-robin successor can make the previous
    # and current command statistically indistinguishable. First cover
    # legal actions, then vary the successor under the observed predecessor.
    previous=episode.learner.previous
    predecessor=isnothing(previous) ? 0 : previous.command[1]
    sort!(ordinary;by=action->(haskey(episode.visits,action),
        get(episode.pair_visits,(predecessor,action),0),get(episode.visits,action,0),action))
    commands=Command[]
    for action in ordinary
        action==6 ? append!(commands,click_menu(episode)) : push!(commands,(action,-1,-1))
    end
    commands
end

function issue!(episode,menu)
    isempty(episode.frame) && error("absent public input")
    isnothing(episode.pending) || error("unsettled previous action")
    menu==episode.menu || error("changed visible menu")
    commands=legal_choices(episode)
    decision=Effects.choose(episode.learner,episode.frame,commands;menu=episode.menu)
    chosen=decision.forecast
    command=chosen.command
    composed=Edit[]
    if command[1]!=7
        prepared=haskey(decision,:prepared) ? decision.prepared :
            Effects.prepare_quotient(episode.learner,episode.frame,episode.menu,command,Effects.local_equalizer)
        prepared.command==command || error("unissued prepared command")
        append!(composed,(Base.tail(row) for row in prepared.generated.prediction.edits if row[1]==0))
    end
    rejected=haskey(decision.route,:quotient_rejection) ? [decision.route.quotient_rejection] : NamedTuple[]
    previous=episode.learner.previous
    if !isnothing(previous)
        pair=(previous.command[1],command[1])
        episode.pair_visits[pair]=get(episode.pair_visits,pair,0)+1
    end
    episode.pending=command
    episode.visits[command[1]]=get(episode.visits,command[1],0)+1
    episode.attempts[command]=get(episode.attempts,command,0)+1
    effects=Edit[Base.tail(row) for row in chosen.edits if row[1]==0]
    proof=get(chosen,:quotient,nothing)
    lifted=isnothing(proof) ? Edit[] : proof.extra
    targets=Edit[Base.tail(row) for row in decision.route.target]
    reason=get(decision.route,:quotient,command[1]==7 ? :isolated :
        decision.route.changed ? :adjacent : :coverage)
    changed=haskey(decision.route,:quotient)
    (;command,base=first(commands),edits=effects,composed,rejected,held=chosen.expects_empty,
      route=reason,targets,lifted,lift_decision=changed,lift_targets=changed ? targets : Edit[],
      candidates=length(commands),authorized=!isnothing(proof) && proof.enabled,
      signatures=isnothing(proof) ? 0 : proof.candidate_count,
      invented=isnothing(proof) ? Edit[] : proof.invented,
      distinctions=isnothing(proof) ? NamedTuple[] : proof.distinctions,
      without_distinction=get(decision.route,:without_distinction,command),
      eligible=isnothing(proof) ? Edit[] : proof.eligible,
      learned_hold=isnothing(proof) ? 0 : length(proof.held),
      witnesses=chosen.reads,versions=episode.learner.quotient.worker.versions)
end

function receipt!(episode,fields)
    length(fields)>=7 || error("missing public receipt")
    aligned=parse(Int,fields[3])==1
    height=parse(Int,fields[4])
    width=parse(Int,fields[5])
    frames=[permutedims(part) for part in eachslice(reshape(hex2bytes(fields[7]),width,height,:),dims=3)]
    isempty(frames) && error("empty receipt")
    worker=episode.learner.quotient.worker
    prior=Effects.quotient_stats(worker)
    amounts=Dict{Symbol,Int}()
    episode.sequence+=1
    if aligned
        command=episode.pending
        !isnothing(command) && command[1]!=7 || error("isolated input in training")
        change=Effects.concrete(string(episode.sequence),string(episode.sequence-1),command,episode.frame,frames)
        empty!(episode.learner.quotient.counts)
        state=episode.learner.generated
        context=Effects.context_forecast(state.archive,episode.learner,episode.frame,command,falses(size(episode.frame)))
        Effects.remember_generated!(state,episode.learner,episode.frame,change,context.prediction;menu=episode.menu)
        Effects.observe!(episode.learner,change,episode.frame;menu=episode.menu)
        merge!(amounts,episode.learner.quotient.counts)
    else
        Effects.boundary!(episode.learner)
        empty!(episode.attempts)
    end
    episode.pending=nothing
    episode.menu=parse.(Int,fields[8:end])
    episode.frame=last(frames)
    current=Effects.quotient_stats(worker)
    for name in keys(current)
        amounts[name]=current[name]-prior[name]
    end
    (;counters=amounts)
end

function serve(worker)
    episode=Episode(worker)
    println("ready")
    flush(stdout)
    for line in eachline(stdin)
        fields=split(line)
        tag=first(fields)
        if tag=="quit"
            isnothing(episode.pending) || error("unfinished session")
            return
        elseif tag=="reset"
            isnothing(episode.pending) || error("reset before settlement")
            episode=Episode(worker)
            continue
        end
        response=if tag=="issue"
            issue!(episode,parse.(Int,fields[2:end]))
        elseif tag=="receipt"
            receipt!(episode,fields)
        else
            error("invalid public message")
        end
        println(wire(response))
        flush(stdout)
    end
    error("public protocol interrupted")
end
with_test_kernel(serve,only(ARGS))
