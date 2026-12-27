# Replay only the historical candidate menu. Complete this comparison
# before reading the issued command or any subsequent public images.
using TddESCat, Test, Random
import JSON
const T=TddESCat
const Effects=T.AdjacentEffects
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"v22_adjacent_reference.jl"))

function decide(m,k,current,commands)
    T.refresh_adjacent!(m,k,current.event["event_id"])
    screen=last(current.observation.frames)
    forecasts=[Effects.freeze(m,screen,c) for c in commands]
    past=get(m.alternatives,String(copy(vec(screen))),nothing)
    observed=Tuple{Effects.Command,Effects.Edit}[]
    if !isnothing(past)
        append!(observed,((c,e) for (c,changes) in past for change in changes for e in change.endpoint))
    end
    reference=reference_adjacent(m.previous,forecasts,observed)
    menu=current.observation.available_actions
    op=Effects.action_number("public_domain")
    kernel=m.quotient.worker
    before=kernel.traffic[op]
    chosen=Effects.choose(m,screen,commands;menu,equalize=T.action_equalizer(m))
    traffic=kernel.traffic[op].-before
    @assert first(traffic)==1 && chosen.route.scores==reference.scores
    proposal=reference.promotion
    refused=haskey(chosen.route,:quotient_rejection)
    if isnothing(proposal) || refused
        @assert chosen.route.target==reference.target && chosen.index==reference.chosen
        if refused
            rejection=chosen.route.quotient_rejection
            @assert !isnothing(proposal) && !isempty(rejection.missing)
            @assert rejection.proposal==commands[proposal.index] && rejection.targets==proposal.targets
        end
    else
        @assert chosen.index==proposal.index && chosen.route.target==proposal.targets
        @assert chosen.route.quotient==proposal.reason
        @assert chosen.route.without_distinction==proposal.without_distinction
        @assert all(e->e in chosen.prepared.generated.prediction.edits,proposal.targets)
    end
    (;commands=length(commands),distinct=length(unique(commands)),traffic,observations=length(observed),
        changed=chosen.route.changed,refused,proposal=isnothing(proposal) ? nothing : proposal.reason,
        selected=chosen.index,targets=length(chosen.route.target))
end

function replay()
    game=""; step=0; count=0; current=nothing
    k=T.OnlineKnowledge()
    m=Effects.Memory(solve=N.solve)
    pending=false
    for line in eachline(stdin)
        row=JSON.parse(line)
        if haskey(row,"game")
            @assert step==count && !pending
            game=row["game"]; count=row["count"]; step=0
            k=T.OnlineKnowledge(); m=Effects.Memory(solve=N.solve); current=nothing
        elseif haskey(row,"step")
            @assert !pending && !isnothing(current)
            step+=1; @assert row["step"]==step
            pending=true
            commands=Effects.Command[Tuple(x) for x in row["commands"]]
            decision=isempty(commands) ? nothing : decide(m,k,current,commands)
            println(JSON.json((;game,step,decision)))
            flush(stdout)
        else
            id=row["event"]
            a,x,y=row["command"]
            @assert pending==(a!=0)
            pending=false
            parent=isnothing(current) ? nothing : current.event["event_id"]
            frames=[permutedims(reshape(hex2bytes(f),64,64)) for f in row["frames"]]
            action=a==6 ? Dict("id"=>a,"x"=>x,"y"=>y) : Dict("id"=>a)
            obs=T.PublicObservation("public","fixed",frames,"NOT_FINISHED",0,1,action,Int.(row["menu"]),false)
            event=Dict("event_id"=>id,"before_ref"=>parent,"sequence"=>step+1,"action"=>action,
                "command_ref"=>"id-"*id,"response_blob"=>"image-"*id,"completion"=>"confirmed")
            next=(;event,observation=obs)
            if row["boundary"]=="continuous"
                facts=T.observed_effects(current,next)
                push!(k.trials,T.PublicTrial(T.motion_example(current,next),action,facts))
            elseif row["boundary"] in ("frame_domain_changed","level_changed")
                k=T.OnlineKnowledge()
                m=Effects.Memory(solve=N.solve)
            end
            current=next
        end
    end
    @assert step==count>0 && !pending
end
N.with_backend(replay,N.contract())
