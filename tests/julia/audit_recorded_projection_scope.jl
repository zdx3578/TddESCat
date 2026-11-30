# Replay only projection claims actually frozen by the original public runs.
include("audit_partial_public_queries.jl")

function projection_audit(paths,limit)
    memory=T.ProjectionMemory()
    ledger=Dict{String,Vector{NamedTuple}}()
    counts=Dict("frozen"=>0,"local_only"=>0,"sealed_frame"=>0,"known_actions"=>0,"verified_frames"=>0)
    examples=Dict{String,Any}()
    visited=Set{String}()
    for directory in paths
        pinned_source(directory)
        previous=nothing
        each_receipt(directory,limit) do row
            prior=previous;previous=row
            isnothing(prior) && return
            event=row.event["event_id"];pre=prior.event["event_id"]
            event in visited && error("Repeated intervention");push!(visited,event)
            cmd=row.event["command_ref"]
            row.observation.action["id"]==0 && return
            decision=T.read_json(joinpath(directory,"decisions",cmd*".json"))
            claim=get(decision,"projection",nothing)
            isnothing(claim) && return
            decision["before_ref"]==pre || error("Unfrozen predecessor")
            frame=last(prior.observation.frames)
            target=T.projection_frame_from_writes(frame,claim["projected_writes"],claim["projected_sha256"])
            @assert size(target)==size(frame)
            id=claim["contract"]; history=Int.(claim["history"])
            writes=Tuple{Int,Int}.(Tuple.(claim["writes"]))
            action=row.observation.action
            eligible=claim["status"] in ("witnessed_base","conditioned_projection")
            coverage=T.projection_coverage(memory,id,frame,history,action,prior.observation,target,writes,
                claim["rule_training_event"],eligible)
            rows=get!(Vector{NamedTuple},ledger,id)
            expected=filter(rows) do r
                r.input.frames[end]==frame && r.action==action && r.history==history &&
                    r.input.game_id==prior.observation.game_id && r.input.levels_completed==prior.observation.levels_completed &&
                    Set(r.input.available_actions)==Set(prior.observation.available_actions)
            end
            continuity(r)=r.input.guid==r.result.guid && r.input.state=="NOT_FINISHED" &&
                r.result.levels_completed==r.input.levels_completed && r.action["id"]!=0 && r.result.full_reset!==true
            exact=!isempty(expected) && eligible && all(r->continuity(r) && r.result.frames[end]==target,expected)
            actions=!isempty(expected) && all(r->continuity(r) && r.result.state=="NOT_FINISHED",expected) &&
                allequal(sort(r.result.available_actions) for r in expected)
            @assert coverage.frame_complete==exact && coverage.action_complete==actions
            @assert Set(coverage.reads)==Set(ref for r in expected for ref in (r.event,r.prior))
            actions && (@assert coverage.next_actions==sort(first(expected).result.available_actions))
            kind=exact ? "sealed_frame" : "local_only"
            counts["frozen"]+=1;counts[kind]+=1;counts["known_actions"]+=actions
            kind=="local_only" && @assert Set(coverage.known_pixels)==(eligible ? Set(writes) : Set())
            if exact && target==last(row.observation.frames)
                counts["verified_frames"]+=1
            end
            get!(examples,kind,(;event,prior=pre,cmd,reads=coverage.reads,declared_pixels=length(writes),
                after_matches=target==last(row.observation.frames)))
            push!(rows,(;event,prior=pre,action,history,input=prior.observation,result=row.observation))
            # Append this public response only after the pre-action certificate was independently checked.
            public=T.projection_public_transition(action,prior.observation,row.observation,last(row.observation.frames))
            observed=target==last(row.observation.frames) ? "unchanged" : "unresolved"
            trial=T.ProjectionTrial(event,pre,frame,history,Int.(claim["quantities"]),observed,NTuple{5,Int}[],
                nothing,String[],public)
            if haskey(memory.scopes,id)
                push!(memory.scopes[id].trials,trial)
            else
                memory.scopes[id]=T.fit_projection_scope([trial],[1])
            end
        end
    end
    return (;sources=paths,counts,examples)
end

length(ARGS)>=2 || error("Usage: MAX_COMMANDS ORIGINAL_PUBLIC [...]")
row=projection_audit(ARGS[2:end],parse(Int,first(ARGS)))
println(T.JSON.json(row))
row.counts["frozen"]>0 && row.counts["local_only"]>0 || exit(2)
