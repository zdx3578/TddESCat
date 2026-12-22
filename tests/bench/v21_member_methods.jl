# Replay only authenticated public evidence. Each challenge runs before
# loading the next response, without permitting an extra environment action.
include("v21_member_prefix.jl")

function member_answers_only(forecast)
    isnothing(forecast) && return nothing
    studies=[Base.structdiff(s,(;reuse=nothing)) for s in get(forecast,:reopenings,())]
    readings=[(;r.parent,r.partition,r.model,
        proofs=[Base.structdiff(p,(;revision=nothing)) for p in r.proofs]) for r in forecast.readings]
    return merge(forecast,(;readings,reopenings=studies))
end

function member_challenges(public,limit,pairs)
    challenged=NamedTuple[]
    function examine(index,known,obs,before,action,forecast)
        any(s->hasproperty(s,:reuse),forecast.reopenings) || return
        parts=T.color_components(last(obs.frames))
        predict(ix,reuse)=T.member_forecast(ix,known,obs,before,action;revise=true,reuse,parts)
        equivalent(ix)=member_answers_only(predict(ix,true))==member_answers_only(predict(ix,false))
        equivalent(index) || error("Omitted an eligible rule")
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
        predict(restored,true)==forecast || error("Recovery changed method choice")
        unused=deepcopy(index)
        T.invalidate_dependents!(unused,["absent-member-source"])
        predict(unused,true)==forecast || error("Unrelated proof changed method")
        routes=NamedTuple[]
        for study in forecast.reopenings
            hasproperty(study,:reuse) || continue
            r=study.reuse
            owner=index.owners[r.method]
            evidence=sort!(unique!([r.method;collect(owner.reads)]))
            for key in evidence
                cut=deepcopy(index)
                T.invalidate_dependents!(cut,[key])
                r.method in cut.invalid || error("Paid dependency retained")
                revised=predict(cut,true)
                if !isnothing(revised)
                    for s in get(revised,:reopenings,())
                        hasproperty(s,:reuse) && s.reuse.method==r.method && error("Stale method")
                    end
                end
                equivalent(cut) || error("Retraction differs from exhaustive recomputation")
            end
            push!(routes,(;r...,study.status,evidence))
        end
        baseline,cached=NamedTuple[],NamedTuple[]
        for i in 1:pairs
            for use in (isodd(i) ? (false,true) : (true,false))
                t=@timed predict(index,use)
                push!(use ? cached : baseline,(;t.time,t.bytes))
            end
        end
        push!(challenged,(;before,action,routes,baseline,cached,projection=T.semantic_hash(member_answers_only(forecast))))
    end
    replay=member_prefix(public,limit;revise=true,reuse=true,challenge=examine)
    println((game=replay.game,actions=length(replay.rows),challenged=length(challenged)))
    return (;replay.game,events=[r.event for r in replay.rows],challenged)
end

function check_member_methods(args)
    out,limit,pairs,paths=args[1],parse(Int,args[2]),parse(Int,args[3]),args[4:end]
    isfile(out) && error("Preserve original challenge")
    iseven(pairs) && pairs>0 || error("Need an even number of paired trials")
    reports=[member_challenges(public,limit,pairs) for public in paths]
    any(!isempty(r.challenged) for r in reports) || error("No methods were exercised")
    T.atomic_json(out,reports)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && check_member_methods(ARGS)
