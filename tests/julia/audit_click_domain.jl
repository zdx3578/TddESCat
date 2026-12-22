# Same public commands, three independent computations. A masked event
# never disappears from the time line or from the exact-command index.
module ClickWithdrawal
include("audit_partial_public_queries.jl")

function audit(public,limit,targets)
    game=pinned_source(public)
    session=T.read_json(joinpath(public,"learning","session.json"))
    version=session["response_operator_version"]
    (42<=version<=46 || version in (49,T.RESPONSE_OPERATOR_VERSION)) || error("Release outside the shared click-domain contract")
    !isempty(targets) && allunique(targets) || error("Missing or repeated intervention")
    modes=(:recorded,:masked,:restored)
    trials=NamedTuple[]
    seen=Set{String}()
    monitors=[T.OperatorMonitor() for _ in modes]
    prior=previous=nothing
    opened=NamedTuple[]
    function before_action(cmd)
        cmd.action["id"]==0 && return
        empty!(opened)
        inputs=(trials,cmd.before,last(prior.observation.frames),cmd.action)
        read_old=ref->!isnothing(previous) && previous.advance==ref ? previous : nothing
        for (mode,memory) in zip(modes,monitors)
            # Only previously settled examples may be selected. Membership
            # in the current training suffix is tested by the consumer.
            mask=mode==:masked ? Tuple(sort!(collect(seen))) : ()
            work=@timed begin
                predicted=T.freeze_response_operator(inputs...;operator_version=version==49 ? 49 : T.RESPONSE_OPERATOR_VERSION,domain_excluded=mask,protect_order=version>=45,complete_contacts=version>=46,
                    previous_repaint=version>=44 ? read_old : nothing)
                judgment=T.freeze_operator_judgment(memory,predicted)
                (;predicted,judgment)
            end
            push!(opened,(;mode,mask,work.value...,freeze_ns=T.compression_ns(work),allocated=work.bytes))
        end
    end
    each_receipt(public,limit;before_action) do entry
        e=entry.event
        action=e["action"]
        if action["id"]==0
            empty!(trials)
            previous=nothing
            foreach(i->monitors[i]=T.OperatorMonitor(),eachindex(monitors))
        else
            pattern=T.receipt_pattern(prior,entry)
            rows=NamedTuple[]
            for (arm,memory) in zip(opened,monitors)
                verdict=T.settle_response_operator(arm.predicted,prior,entry,pattern;operator_version=arm.predicted.version)
                result=T.settle_operator_judgment(arm.judgment,verdict,pattern,action)
                T.observe_operator!(memory,result)
                push!(rows,(;arm...,verdict,result))
            end
            length(rows)==3 && rows[1].predicted==rows[3].predicted && rows[1].result==rows[3].result ||
                error("Failed to restore the original calculation")
            println(T.JSON.json((;game,version,event=pattern.event,before=pattern.before,rows)))
            if e["event_id"] in targets
                action["id"]==6 && pattern.boundary==:continuous || error("Expected a continuous click")
                push!(seen,e["event_id"])
            end
            if pattern.boundary==:continuous && action["id"]!=7 && entry.observation.state=="NOT_FINISHED"
                sample=(;event_id=pattern.event,before_id=pattern.before,action=action["id"],
                    before=last(prior.observation.frames),after=last(entry.observation.frames))
                push!(trials,(;sample,action,effects=(;pattern)))
            else
                previous=version>=44 ? T.advancing_repaint(e,prior.observation,entry.observation,first(rows).predicted) : nothing
                empty!(trials)
            end
        end
        prior=entry
    end
    seen==Set(targets) || error("Intervention did not name actual paid clicks")
end
if abspath(PROGRAM_FILE)==@__FILE__
    audit(ARGS[1],parse(Int,ARGS[2]),ARGS[3:end])
end
end
