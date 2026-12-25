# Time three different questions. Forward matching asks for one shortest
# word. Inverse search also proves the ties, all earliest arrival states
# and their constrained continuations. No SDK or game I/O is timed here.
include("v21_common_control.jl")

function describe(search)
    relations=search.relations
    free=(;search.states,search.expanded,search.generated,search.blocked,search.state_bytes)
    held=(;states=sum(r->r.work.states,relations;init=0),
        expanded=sum(r->r.work.expanded,relations;init=0),
        generated=sum(r->r.work.generated,relations;init=0),
        blocked=sum(r->r.work.blocked,relations;init=0))
    (;free,held,first_work=sum(r->r.examined,relations;init=0),
        search.distance,search.count,search.path,search.baseline,
        tied_rows=length(search.frontier.rows),tied_edges=sum(r->length(r.edges),search.frontier.rows),
        certificate_bytes=sizeof(JSON.json(search.frontier)))
end

function cost(file,output)
    ispath(output) && error("refuse to replace a measurement")
    prefix=load_history(file,36)
    (;model,frame,history)=prefix
    question=only(G.goals(history,model,frame))
    rich=measure_search(()->G.inverse_search(model,question))
    detail=describe(rich.result)
    inverse=(;result=detail,rich.trials)
    compact=measure_search(()->G.answer_path(model,question))
    full=measure_search(()->full_search(model,question,frame))
    @assert full.result.path==compact.result.path==detail.baseline
    @assert length(detail.path)==length(full.result.path)
    empty=G.Memory()
    function view_measurement(cold)
        if cold
            history.holding=nothing
        end
        view=G.hold_view!(history,model,question)
        view.cache.summary
    end
    cold=measure_search(()->view_measurement(true))
    warm=measure_search(()->view_measurement(false))
    @assert cold.result==warm.result && isnothing(empty.live)
    (;concepts,partition)=cold.result
    holds=(;cold=cold.trials,reused=warm.trials,concepts,partition.rounds,partition.examined)
    record=(;source=bytes2hex(open(sha256,file)),julia=string(VERSION),opt=Base.JLOptions().opt_level,
        prefix=last(history.events).change.event,full,compact,inverse,holds)
    write(output,JSON.json(record))
    println(JSON.json(detail))
end
abspath(PROGRAM_FILE)==(@__FILE__) && cost(ARGS...)
