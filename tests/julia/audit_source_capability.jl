# Native, read-only comparison on a committed, already independently audited
# public capture. Restore the original receipt claims to preserve object sharing.
# julia --project=julia/TddESCat tests/julia/audit_source_capability.jl PUBLIC REPORT.json
using TddESCat
const T=TddESCat

function source_dispatch(store,event)
    id=event["event_id"]
    file=event["command_ref"]*".json"
    marker=T.read_json(T.store_path(store,"learning","cognitive-journal",event["before_ref"]*"-dispatch.json"))
    manifest=T.parse_json(String(T.read_blob(store,marker["manifest"])))
    @assert manifest["changes"]["phase"]=="dispatch" && manifest["event"]==event["before_ref"]
    @assert manifest["response"]==event["dispatch"]["before_response"]
    run=T.unpack_epoch_graph(store,manifest["graph"])["run"]
    ticket=run.ticket
    @assert ticket.decision_sha256==event["dispatch"]["decision_sha256"]
    @assert ticket.item.action==event["action"] && ticket.before==event["before_ref"]
    T.verify_cognitive_decision(store,ticket;verify_storage=true)
    check=T.read_json(T.store_path(store,"checks",file))
    decision=T.read_public_decision(store,file)
    declarations=get(decision,"effect_declarations",())
    T.expand_stored_verdicts!(store,file,check,declarations)
    groups=copy(run.state.confirmations.seen)
    origin=check["coverage"]["confirmation_group"]
    observed=get(check,"repeat_confirmation",nothing)
    @assert origin==(isnothing(observed) ? nothing : observed["origin"])
    @assert !haskey(groups,id) && check["event_ref"]==id && check["action"]==event["action"]
    groups[id]=origin
    count=0
    narrowed=0
    old_reads=Vector{String}[]
    new_reads=Vector{String}[]
    for f in ticket.item.forecasts
        direct=hasproperty(f.choice,:count_bases)
        if direct
            effect=only(f.choice.model.effects)
            part=only(f.choice.fragments)
            scope=T.singleton_count_scope(effect,part)
            expressions=Dict(T.semantic_hash(o.expression)=>o for o in part.images)
            bases=Dict(b.predicate=>b.reads for b in f.choice.count_bases)
            alternatives=Dict{Tuple{String,String},Vector{String}}()
        end
        for q in f.claims
            count+=1
            declaration=declarations[count]
            @assert q.query_ref==declaration["query_ref"]==check["effect_query_checks"][count]["query_ref"]
            @assert q.reads==declaration["reads"]
            push!(old_reads,q.reads)
            proposed=q.reads
            if direct && isempty(q.relation_reads)
                key=T.semantic_hash(declaration["expression"])
                img=expressions[key]
                if !any(k->startswith(first(k),"display/"),img.expression.guard)
                    proposed=get!(alternatives,(key,q.predicate)) do
                        direct_reads=T.singleton_count_reads(scope,img.expression,img.reads)
                        union(bases[q.predicate],direct_reads)
                    end
                    @assert issubset(proposed,q.reads)
                    narrowed+=length(proposed)<length(q.reads)
                end
            end
            push!(new_reads,proposed)
        end
    end
    @assert length(declarations)==count==length(check["effect_query_checks"])
    return (;id,origin,groups,old_reads,new_reads,narrowed,dispatch=marker["manifest"])
end

function source_baseline(row,reads)
    return [T.assess_source_independence(row.groups,row.id,r) for r in reads]
end

function source_shared(row,reads)
    batch=T.receipt_sources(row.groups,row.id)
    for r in reads
        T.consume_source_declaration!(batch,r)
    end
    return T.source_independence_record(batch)
end

function verified_totals(shared,baseline,reads)
    totals=Dict{Symbol,Int}()
    i=0
    for (slot,n) in shared.runs
        p=shared.proofs[slot]
        for _ in 1:n
            i+=1
            @assert issetequal(reads[i],p.reads) && baseline[i]==Base.structdiff(p,(;reads=nothing))
        end
        totals[p.status]=get(totals,p.status,0)+n
    end
    @assert i==length(baseline)==shared.requests
    return totals
end

function source_run(public,output)
    ispath(output) && error("Output exists")
    store=T.RunStore(public)
    identity=T.read_json(joinpath(dirname(dirname(public)),"identity.json"))
    rows=NamedTuple[]
    for e in sort!(T.records(store,"events");by=x->x["sequence"])
        get(e,"action",nothing) isa AbstractDict && e["action"]["id"]!=0 || continue
        @assert e["completion"]=="confirmed"
        readback=@timed source_dispatch(store,e)
        row=readback.value
        baseline=@timed source_baseline(row,row.old_reads)
        shared=@timed source_shared(row,row.old_reads)
        verify=@timed verified_totals(shared.value,baseline.value,row.old_reads)
        # Measure once more with the opposite order after initial compilation.
        again=@timed source_shared(row,row.old_reads)
        old=@timed source_baseline(row,row.old_reads)
        @assert verify.value==verified_totals(again.value,old.value,row.old_reads)
        proposed=source_shared(row,row.new_reads)
        changed=verified_totals(proposed,source_baseline(row,row.new_reads),row.new_reads)
        cost(t)=(;t.time,t.bytes,t.compile_time,t.gctime)
        brief=(;step=length(rows)+1,row.id,row.dispatch,row.origin,requests=length(row.old_reads),
                grouped=shared.value.executions,constructions=shared.value.construction_count,
                row.narrowed,warm=(baseline=cost(old),shared=cost(again)),projected_sets=proposed.executions,actual=verify.value,projected=changed,
                restored=cost(readback),baseline=cost(baseline),shared=cost(shared),verify=cost(verify))
        push!(rows,brief)
        println(T.JSON.json(brief))
        flush(stdout)
    end
    isempty(rows) && error("Missing paid dispatches")
    T.atomic_json(output,(;format="source-replay/v1",capture=identity["git_commit"],
        analyst=T.content_hash(read(@__FILE__)),julia=string(VERSION),rows))
end

if abspath(PROGRAM_FILE)==@__FILE__
    source_run(ARGS...)
end
