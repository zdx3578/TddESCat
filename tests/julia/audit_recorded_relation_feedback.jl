# Read frozen policy obligations from actual runs. Give the current settlement
# function independent public progress and ordered-response observations.
include("audit_partial_public_queries.jl")

function audit_policy_feedback(public,limit)
    game = pinned_source(public)
    counts,examples = Dict{String,Int}(),Dict{String,Any}()
    previous = nothing
    each_receipt(public,limit) do entry
        command = entry.event["command_ref"]
        path = joinpath(public,"decisions",command*".json")
        if previous !== nothing && isfile(path)
            decision = T.read_json(path)
            claim = get(decision,"relation_policy",nothing)
            if !isnothing(claim)
                receipt = joinpath(public,"checks",command*".json")
                if !isfile(receipt)
                    counts["missing_feedback"] = get(counts,"missing_feedback",0)+1
                    previous=entry
                    return
                end
                check = T.read_json(receipt)
                delivered = check["public_relation_feedback"]
                task = decision["public_relation_task"]
                frozen = task["obligation"]
                before,after = previous.observation, entry.observation
                event = entry.event["event_id"]
                task["action"]==after.action && decision["before_ref"]==previous.event["event_id"] &&
                    check["event_ref"]==event || error("Policy evidence was moved")
                advanced = after.levels_completed>before.levels_completed
                unchanged = before.levels_completed==after.levels_completed && before.state==after.state &&
                    Set(before.available_actions)==Set(after.available_actions) &&
                    all(f->f==last(before.frames),after.frames)
                native = Symbol(delivered["feedback"]["result"])
                expected = if get(frozen,"public_outcome",nothing)=="advancement"
                    advanced ? :established : :refuted
                elseif frozen["wait"]
                    unchanged ? :established : :refuted
                elseif native in (:unresolved,:observed) || isempty(task["contracts"]) && !haskey(frozen,"public_available")
                    :unresolved
                else
                    tests=delivered["feedback"]["tests"]
                    isempty(tests) ? native : any(t->t["status"]=="established",tests) ? :established :
                        all(t->t["status"]=="refuted",tests) ? :refuted : :unresolved
                end
                status=T.policy_claim_result(get(frozen,"public_outcome",nothing),frozen["wait"],advanced,unchanged,native)
                status==expected || error("Policy claim disagrees with the original query and receipt")
                label=string(status)
                counts[label]=get(counts,label,0)+1
                note=(;event,command,before=previous.event["event_id"],claim=claim["definition"],
                    original_result=native,after=entry.event["response_blob"],ordered_frames=length(after.frames))
                get!(examples,label,note)
                if status==:unresolved && check["relation_policy_feedback"]["result"]=="withdrawn"
                    counts["historical_unknown_withdrawal"]=get(counts,"historical_unknown_withdrawal",0)+1
                    get!(examples,"historical_unknown_withdrawal",note)
                end
            end
        end
        previous=entry
    end
    return (;game,source=public,counts,examples)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>1 || error("MAX_COMMANDS ORIGINAL_PUBLIC [...]")
    rows=[audit_policy_feedback(abspath(p),parse(Int,first(ARGS))) for p in ARGS[2:end]]
    foreach(r->println(T.JSON.json(r)),rows)
    any(r->!isempty(r.counts),rows) || exit(2)
end
