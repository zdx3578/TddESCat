# No environment, controller or mutable solver state is available to this
# offline comparison. The induction steps take the original public receipts.
using TddESCat
const T=TddESCat

function raw_pair(input)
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
    return prior,after
end

function raw_trace(input)
    prior,after=raw_pair(input)
    patterns=Dict{Symbol,NamedTuple}()
    T.receipt_cover_traces!(patterns,T.receipt_pattern(prior,after))
    trace=patterns[Symbol(input["family"])]
    return (;event=after.event["event_id"],trace...)
end

function support_task(row)
    receipts=NamedTuple[]
    menus=Vector{Int}[]
    rows=map(row["inputs"]) do v
        v["game"]==row["game"] || error("Mixed support games")
        p,a=raw_pair(v)
        T.receipt_query_boundary(p.observation,a.observation).history==:continuous ||
            error("Broken support boundary")
        push!(menus,sort(p.observation.available_actions))
        push!(receipts,(;event=a.event["event_id"],before=p.event["event_id"],action=a.event["action"]))
        return (;event=a.event["event_id"],before=last(p.observation.frames),after=last(a.observation.frames))
    end
    allequal(menus) && length(Set(T.action_key(r.action) for r in receipts))>=2 ||
        error("Missing common menu or competing commands")
    problem=T.support_preservation(rows)
    isnothing(problem) && error("Missing joint visible type")
    return (;problem...,receipts,menu=first(menus),game=row["game"])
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

include("v21_transfer_cost.jl")

function transfer_inputs(row,visible)
    if !isnothing(visible)
        return (;visible.needs,visible.strategies)
    end
    needs=[(;action=Dict{String,Int}(n["action"])) for n in row["needs"]]
    strategies=[(;event=s["event"],before=s["before"],group=s["group"],action=Dict{String,Int}(s["action"]),
        prior_group=s["prior_group"],menu=Int[s["menu"]...]) for s in row["strategies"]]
    return (;needs,strategies)
end

function compare_tasks(inputs,knowledge,targets;costs=false)
    start=time_ns()
    learned=T.discover_cover_method(raw_trace.(knowledge))
    learned.status==:generated || error("Missing independently bound task knowledge")
    task_ns=Int(time_ns()-start)
    start=time_ns()
    initial=learn_edit(inputs)
    edit_ns=Int(time_ns()-start)
    supports=[row["use"]=="support" ? support_task(row) : nothing for row in targets]
    problems=transfer_inputs.(targets,supports)
    task(p,method)=T.compare_cover_revision(learned,method,p.needs,p.strategies)
    answers=[task(p,initial.method) for p in problems]
    # Reparse the original two experiences. Do not pass a method, a previous
    # result or a memo across the removal boundary.
    start=time_ns()
    regenerated=learn_edit(T.parse_json(T.JSON.json(inputs)))
    rebuild_ns=Int(time_ns()-start)
    after=[task(p,regenerated.method) for p in problems]
    result=(;initial,task_method=learned.method,task_ns,edit_ns,answers,regenerated,rebuild_ns,after,
        supports=filter(!isnothing,supports))
    return costs ? merge(result,(;costs=measured_rotations(inputs,knowledge,problems))) : result
end

payload=T.parse_json(read(stdin,String))
println(T.JSON.json(compare_tasks(payload["edits"],payload["knowledge"],payload["problems"];
    costs=get(payload,"costs",false))))
