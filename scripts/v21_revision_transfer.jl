# No environment, controller or mutable solver state is available to this
# offline comparison. The induction steps take the original public receipts.
using TddESCat
const T=TddESCat

function raw_trace(input)
    function decode(entry)
        event=entry["event"]
        bytes=codeunits(entry["response"])
        T.content_hash(bytes)==event["response_blob"] || error("Changed source receipt")
        observation=T.validate_response(bytes,input["game"],nothing,Dict{String,Int}(event["action"]))
        return (;event,observation)
    end
    prior=decode(input["before"])
    after=decode(input["after"])
    prior.event["event_id"]==after.event["before_ref"] || error("Unbound source")
    patterns=Dict{Symbol,NamedTuple}()
    T.receipt_cover_traces!(patterns,T.receipt_pattern(prior,after))
    trace=patterns[Symbol(input["family"])]
    return (;event=after.event["event_id"],trace...)
end

function learn_edit(inputs)
    evidence=[raw_trace(row) for row in inputs]
    roots=[(;id=T.response_digest(m),reader=T.cover_reader(),
        rows=[copy(r.columns) for r in m.proof.requirements]) for m in evidence]
    trial=T.revision_trials(roots)
    trial.status==:observed || error("Unfinished induction")
    method=T.deletion_definition(trial.trials)
    method.status==:generated || error("No supported edit")
    return (;evidence,trial,method)
end

function compare_tasks(inputs,knowledge,targets)
    start=time_ns()
    learned=T.discover_cover_method(raw_trace.(knowledge))
    learned.status==:generated || error("Missing independently bound task knowledge")
    task_ns=Int(time_ns()-start)
    start=time_ns()
    initial=learn_edit(inputs)
    edit_ns=Int(time_ns()-start)
    function task(row,method)
        needs=[(;action=Dict{String,Int}(n["action"])) for n in row["needs"]]
        strategies=[(;event=s["event"],before=s["before"],group=s["group"],action=Dict{String,Int}(s["action"]),
            prior_group=s["prior_group"],menu=Int[s["menu"]...]) for s in row["strategies"]]
        return T.compare_cover_revision(learned,method,needs,strategies)
    end
    answers=[task(row,initial.method) for row in targets]
    # Reparse the original two experiences. Do not pass a method, a previous
    # result or a memo across the removal boundary.
    start=time_ns()
    regenerated=learn_edit(T.parse_json(T.JSON.json(inputs)))
    rebuild_ns=Int(time_ns()-start)
    after=[task(row,regenerated.method) for row in targets]
    return (;initial,task_method=learned.method,task_ns,edit_ns,answers,regenerated,rebuild_ns,after)
end

payload=T.parse_json(read(stdin,String))
println(T.JSON.json(compare_tasks(payload["edits"],payload["knowledge"],payload["problems"])))
