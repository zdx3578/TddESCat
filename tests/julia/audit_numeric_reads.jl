# Read-only replay of already accepted real dispatches. No transitions are
# synthesized. Both evaluators receive the same ordered, frozen scalar inputs.
# julia --project=julia/TddESCat tests/julia/audit_numeric_reads.jl PUBLIC REPORT.json [STEP ...]
module NumericReadsAudit
using TddESCat
const T=TddESCat

# Straight per-expression implementation retained solely as a replay oracle.
function reference(f,state,input;lower=0,upper=nothing,scalar_binding=nothing,instance=nothing)
    images = NamedTuple[]
    for (;term,guard,claim,applicable,value) in T.numeric_successors(f,state,input;lower,upper,scalar_binding,instance)
        syntax = (;code=string(term.code),ports=term.ports,guard)
        refs = unique!(String[r for e in f.order if claim.answers[e] in (:positive,:outside) for r in f.rows[e].reads])
        proof=get(claim,:numeric_cover,nothing)
        if !isnothing(proof) && f.rows[first(f.order)].guard_input.instance==instance
            union!(refs,(r for e in f.order for r in f.rows[e].reads))
            union!(refs,(r for e in f.order for m in f.rows[e].guard_input.meters
                for r in (m.face.source,m.calibrated_at)))
            for (name,_) in proof.literals
                haskey(f.role_language,name) && union!(refs,f.role_language[name].reads)
            end
        end
        definitions=String[]
        for name in (term.ports...,first.(guard)...)
            role=get(f.role_language,name,nothing)
            isnothing(role) && continue
            union!(refs,role.reads)
            role.parent in definitions || push!(definitions,role.parent)
        end
        push!(images,(;expression=syntax,value,applicable,reads=refs,definitions))
    end
    return T.sort_numeric_images(images,isnothing(scalar_binding) ? nothing : scalar_binding.work)
end

function load_inputs(store,event)
    before=event["before_ref"]
    dot=T.read_json(T.store_path(store,"learning","cognitive-journal",before*"-dispatch.json"))
    page=T.parse_json(String(T.read_blob(store,dot["manifest"])))
    @assert page["event"]==before && page["changes"]["phase"]=="dispatch"
    @assert page["response"]==event["dispatch"]["before_response"]
    ticket=T.unpack_epoch_graph(store,page["graph"])["run"].ticket
    T.verify_cognitive_decision(store,ticket;verify_storage=true)
    @assert ticket.decision_sha256==event["dispatch"]["decision_sha256"]
    @assert ticket.item.action==event["action"] && ticket.before==before
    ports=NamedTuple[]
    for forecast in ticket.item.forecasts
        choice=forecast.choice
        for (port,part) in pairs(choice.fragments)
            (isnothing(part) || !hasproperty(part,:images)) && continue
            model=choice.model.effects[port]
            instance=part.family==:count && part.visibility!=model.visibility ? nothing : part.instance
            binding=(;version=string(choice.model.id),port,channel=T.effect_channel(model.family,part.operand.instance),
                action=T.action_key(event["action"]),part.operand.capacity)
            push!(ports,(;f=model.numeric,state=part.numeric_state,input=part.basis,instance,
                         part.images,part.reads,binding))
        end
    end
    return (;before,ports,manifest=dot["manifest"])
end

function replay(evaluate,input)
    work=T.ScalarWork(input.before,2)
    observations=Vector{NamedTuple}[]
    for row in input.ports
        result=evaluate(row.f,row.state,row.input;instance=row.instance,upper=row.binding.capacity,
                        scalar_binding=(;row.binding...,work))
        push!(observations,result)
    end
    return observations
end

function verify(input,observed)
    @assert length(input.ports)==length(observed)
    for (row,images) in zip(input.ports,observed)
        @assert images==row.images
        @assert all(issubset(image.reads,row.reads) for image in images)
    end
end

function compare(input,step)
    trace=T.ExecutionTrace("","study",ReentrantLock(),"","",0,0,Dict(),Dict())
    verify(input,replay(reference,input))
    measured=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        replay(T.numeric_images,input)
    end
    verify(input,measured)
    n=sum(length,measured;init=0)
    @assert n==get(trace.counters,"numeric_read_requests",0)
    costs=NamedTuple[]
    if n>0
        for pair in ((false,true),(true,false),(true,false),(false,true)), shared in pair
            f=shared ? T.numeric_images : reference
            timed=@timed replay(f,input)
            verify(input,timed.value)
            push!(costs,(;shared,timed.time,timed.bytes,timed.compile_time,timed.gctime))
        end
    end
    return (;step,input.before,input.manifest,ports=length(input.ports),images=n,work=trace.counters,costs)
end

function study(public,output,steps)
    ispath(output) && error("Output already exists")
    store=T.RunStore(public)
    history=T.recover_run(store;read_only=true)
    rows=NamedTuple[]
    step=0
    for (;event) in history
        iszero(event["action"]["id"]) && continue
        step+=1
        isempty(steps) || step in steps || continue
        archived=@timed load_inputs(store,event)
        stats=compare(archived.value,step)
        push!(rows,(;stats...,restore=(;archived.time,archived.bytes,archived.compile_time,archived.gctime)))
        println(T.JSON.json((;step,stats.ports,stats.images,stats.work)))
        flush(stdout)
    end
    isempty(steps) || Set(r.step for r in rows)==Set(steps) || error("Missing requested receipt")
    @assert any(r->r.images>0,rows)
    identity=T.read_json(joinpath(dirname(dirname(public)),"identity.json"))
    report=(;capture=identity["git_commit"],julia=string(VERSION),script=T.content_hash_file(@__FILE__),
            measurement=T.content_hash_file(joinpath(dirname(pathof(T)),"Measurement.jl")),rows)
    T.atomic_json(output,report)
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=2 || error("Expected a public directory, fresh report and optional ordinary step indices")
    NumericReadsAudit.study(ARGS[1],ARGS[2],parse.(Int,ARGS[3:end]))
end
