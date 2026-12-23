# Compare proof-preserving handler programs on the same original two-hop
# reads as v21_join_replay.jl. No command can be submitted by this file.
include("v21_join_replay.jl")

const PURPOSES=(T.handler_condition(),T.handler_condition(1,1),T.handler_condition(0;numeric=true))

function handler_paths(store,c)
    problem=path_problem(store,c)
    context=problem.setup()
    edge,selected=context.edge.rows,context.selected.rows
    suffix=Dict{String,Vector{Tuple}}()
    terminal=Dict(k[1]=>ref for (k,ref) in selected)
    for ((mid,last),right) in edge
        haskey(terminal,last) || continue
        push!(get!(Vector{Tuple},suffix,mid),(last,right,terminal[last]))
    end
    paths=NamedTuple[]
    for ((first,mid),left) in edge
        for (last,right,paint) in get(suffix,mid,())
            position=(first,mid,last)
            proof=T.handler_proof((first,),T.semantic_hash(position),(left,right,paint))
            push!(paths,(;position,proof))
        end
    end
    sort!(paths;by=p->p.position)
    function revision(phase,limit)
        removed=Set(edge[Tuple(r)] for r in phase["cut"])
        proofs=[p.proof for p in Iterators.take(paths,limit) if isdisjoint(p.proof.roots,removed)]
        complete=isempty(removed) && limit==length(paths)
        return (;phase=phase["stage"],limit,removed=sort!(collect(removed)),proofs,complete)
    end
    states=[revision(x,length(paths)) for x in c["stages"]]
    insert!(states,2,revision(first(c["stages"]),length(paths)÷2))
    return (;request=c["request"],event=c["event"],states)
end

function handler_signature(training)
    # Only reported choices available at the point of a terminal reply.
    # A full table is also checked as a separate baseline.
    calls=NamedTuple[]
    for item in training, s in item.states
        s.complete || continue
        n=length(Set(p.key for p in s.proofs))
        for (i,truth) in enumerate((n>0,n==1))
            push!(calls,T.handler_obligation((n,),PURPOSES[i],(truth ? "yes" : "no",)))
        end
    end
    unique!(calls)
    common=T.discover_request_signature([T.handler_obligation(c.base,c.condition,(c.allowed...,"table")) for c in calls])
    learned=T.discover_request_signature(calls)
    @assert common.category==:shared_reply && learned.category==:expressive && learned.readable
    baseline=(;category=string(common.category),common.old.assignment)
    return (;baseline,calls,learned)
end

function learn_handler(training)
    signatures=handler_signature(training)
    states=NamedTuple[]
    refinement=NamedTuple[]
    for item in training
        proofs=first(item.states).proofs
        # Challenge only deletions recorded for this request.
        sources=unique([r for state in item.states for r in state.removed])
        samples=[T.handler_snapshot(s.proofs;closed=s.complete) for s in item.states]
        append!(states,samples)
        result=T.discover_handler_state(samples,sources)
        @assert result.status==:solved
        push!(refinement,(;item.request,sources,fields=string.(result.fields),
            preserved=length(proofs),classes=length(Set(values(result.classes.partition))),
            first_changes=[(;split.left,split.right,label=split.formula.label)
                for split in result.classes.splits if split.round>0]))
    end
    generated=T.synthesize_row_handler(states,PURPOSES)
    @assert generated.status==:candidate
    restored=T.restore_row_handler(T.parse_json(T.canonical_bytes(generated.program)))
    @assert restored.program===generated.program
    sig=signatures.learned
    details=(;signatures.baseline,signatures.calls,category=string(sig.category),extra=string.(sig.extra),
        initial=string(sig.old.status),sig.derivations,removed=[(;name=string(r.name),cuts=[s.cut for s in r.rounds])
            for r in sig.deletions],operation=T.computation_material(sig.operation))
    evidence=(;signature=details,refinement,generated.updates,generated.rejected,
        generated.program,generated.work,generated.cells)
    numbers=T.discover_request_signature([T.handler_obligation((),last(PURPOSES),("number",))])
    return (;handler=restored,binding=T.HandlerBinding(restored,sig.operation),
        numeric=T.HandlerBinding(restored,numbers.operation),evidence)
end

function handler_trial(learned,item)
    p=learned.handler.program
    phases=NamedTuple[]
    all=first(item.states).proofs
    for s in item.states
        base=T.handler_from_snapshot(T.handler_snapshot(all[1:s.limit];closed=s.limit==length(all)),p.plan)
        for source in s.removed
            T.withdraw_handler_source!(base,p.plan,source)
        end
        # A removed edge may affect closure even when it supports no
        # delivered row. The range watch supplies this obligation.
        isempty(s.removed) || (base.closed=false)
        @assert base.closed==s.complete && T.handler_projection(base)==Set((r.key,r.ref,r.roots) for r in s.proofs)
        calls=map(PURPOSES) do requested
            receiver=requested.numeric ? learned.numeric : learned.binding
            site=T.bind_handler_request(receiver.operation,"visible-paths",(),requested)
            c=T.decode_handler_condition(receiver,site)
            @assert c===requested
            full=T.handler_answer(p,base,c,base.closed ? "end" : "gap")
            running=T.HandlerAccumulator()
            reply=T.handler_answer(p,running,c,"read")
            visited=0
            while reply.reply=="more" && visited<length(s.proofs)
                visited+=1
                T.add_handler_proof!(running,p.plan,s.proofs[visited])
                reply=T.handler_answer(p,running,c,"read")
            end
            if reply.reply=="more"
                @assert T.handler_answer(p,running,c,"wake").reply=="wait"
                running.closed=s.complete
                reply=T.handler_answer(p,running,c,running.closed ? "end" : "gap")
            end
            @assert full==reply
            (;reply...,visited,consumed=[r.ref for r in Iterators.take(s.proofs,visited)])
        end
        push!(phases,(;s.phase,s.limit,s.complete,s.removed,calls))
    end
    return (;item.request,item.event,phases)
end

function run_handlers(public,cases,out)
    !ispath(out) || error("Output exists")
    store=T.RunStore(public)
    inputs=T.read_json(cases)["cases"]
    events=sort!(unique([q["event"] for q in inputs]))
    length(events)>=10 || error("Missing independent event groups")
    discovery=events[1:4]
    # Freeze the selected program before opening later frames.
    training=[handler_paths(store,c) for c in inputs if c["event"] in discovery]
    generated=@timed learn_handler(training)
    learned=generated.value
    # Re-run only the discovery group after compilation. This is an
    # overhead measurement, never another observation or vote.
    warm=@timed learn_handler(training)
    @assert warm.value.handler.program===learned.handler.program
    confirmation=events[5:8]
    subsequent=events[9:end]
    trials=NamedTuple[]
    for (group,records) in (("discovery",training),
            ("confirmation",(handler_paths(store,c) for c in inputs if c["event"] in confirmation)),
            ("later",(handler_paths(store,c) for c in inputs if c["event"] in subsequent)))
        for record in records
            results=handler_trial(learned,record)
            push!(trials,(;group,results...))
        end
    end
    T.atomic_json(out,(;source=T.content_hash_file(cases),learned.evidence,trials,
        generation=(;ns=round(Int,generated.time*1e9),generated.bytes,warm_ns=round(Int,warm.time*1e9),
            warm_bytes=warm.bytes)))
    println((;requests=length(trials),learned.handler.program.definition))
end

if abspath(PROGRAM_FILE)==@__FILE__
    run_handlers(ARGS...)
end
