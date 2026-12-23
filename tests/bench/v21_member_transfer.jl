# Apply a frozen observer to earlier untouched games through the actual
# effect guard predicate. These are additional read-only queries on public
# inputs; none of them may claim a live command or a control outcome.
include("../julia/audit_partial_public_queries.jl")

function restored_observer(ledger,learned)
    report=T.read_json(ledger)
    evidence=T.read_json(learned)
    handler=T.restore_row_handler(evidence["evidence"]["program"])
    handler.program.definition==report["handler"] && evidence["source"]==report["origin"] ||
        error("Observer and handler came from different trials")
    training,validation=NamedTuple[],NamedTuple[]
    for offer in report["calls"]
        offer["stage"] in ("discovery","validation") || continue
        r=offer["trial"]["row"]
        sample=T.member_sample(r["family"],r["handler"],r["event"],r["group"],Tuple(r["features"]),
            r["direct_ns"],r["demand_ns"],r["observe_ns"];equivalent=r["equivalent"],order=r["order"])
        push!(offer["stage"]=="discovery" ? training : validation,sample)
    end
    discovered=Set(r["event"] for r in evidence["trials"] if r["group"]=="discovery")
    seeds=[(;event=r["event"],group=r["group"]) for r in report["events"] if r["event"] in discovered]
    permit=T.MemberPermit(handler,training,validation;seeds)
    material=(;permit.program,permit.approval)
    T.canonical_bytes(material)==T.canonical_bytes(report["approval"]["full"]) ||
        error("Unverified observer image")
    groups=Dict{String,Union{Nothing,String}}(r["event"]=>r["group"] for r in report["events"])
    return (;permit,groups,clock=maximum(r["order"] for r in report["events"]))
end

function guarded_path(pigment;count=false)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"bound-condition",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    query=count ? T.relation_condition!(signature,4,pigment;neighbor_count=1) :
        T.path_condition!(signature,4,pigment,2)
    program=T.render_term(query.term)
    compiled=T.prepare_relation_query(program,signature;slots=["SceneBefore"])
    entry=T.relation_definition(compiled)
    record=Dict{String,Any}("entry"=>entry,"connectivity"=>4,"program"=>program)
    proof=Dict{String,Any}("candidates"=>[record])
    predicate=T.RelationPredicate([entry["stable_id"]],[program],signature,proof,T.semantic_hash(proof),
        Dict{String,Any}[],String[])
    return (;compiled,predicate)
end

function transfer_arm(query,roles,frame,ref,snapshot,service;keep_order=false)
    source=T.GuardQueryFrame(ref,frame)
    key=T.semantic_hash(T.relation_binding_identity(only(roles).binding))
    source.bindings[key]=keep_order ?
        merge(snapshot,(;context=T.member_reference_clone(snapshot.context))) : deepcopy(snapshot)
    records=NamedTuple[]
    result=@timed Base.ScopedValues.with(T.MEMBER_ROUTER=>service,T.RELATION_REQUEST_TRACE=>records) do
        T.effect_condition_value(query.predicate,roles,1,frame,(),nothing,nothing,source)
    end
    detail=only(records)
    @assert string(result.value)==detail.result.verdict
    roots=String[]
    if detail.route==:demand
        e=source.bindings[key].context
        function visit(id)
            node=e.witnesses[id]
            isempty(node["parents"]) && push!(roots,id)
            foreach(visit,node["parents"])
        end
        visit(detail.result.witness)
        sort!(unique!(roots))
    end
    return (;verdict=string(result.value),route=string(detail.route),detail.work,detail.result,roots,
        ns=T.compression_ns(result),result.bytes,detail.total_ns,detail.checks_ns,
        compile_ns=round(Int,result.compile_time*1e9),recompile_ns=round(Int,result.recompile_time*1e9))
end

function transfer_case(model,queries,groups,before,frame,order,trial,swap)
    # Select the first smallest component and the first other pigment in
    # palette order, deterministically, without reading the resulting frame.
    parts=T.color_components(frame,4).groups
    shape=parts[argmin(length.(parts))]
    color=Int(last(first(shape)))
    palette=sort!(unique(Int.(vec(frame))))
    pigment=first(filter(!=(color),[palette...,-1]))
    pigment<0 && (pigment=color)
    roles=[T.effect_role((;family=:selection,basis=shape))]
    query=get!(()->guarded_path(pigment),queries,pigment)
    region=only(roles).binding
    observed=T.observed_relation_context(frame,region,before)
    target=observed.subjects[4]
    @assert !isnothing(target)
    offers=NamedTuple[]
    for hot in (false,true)
        if hot
            T.evaluate_prepared_relation(query.compiled,observed.context,:observation)
        end
        host=T.MemberRouter(groups,order,[model.permit])
        active=xor(isodd(trial),hot,swap)
        a,b=active ? (host,nothing) : (nothing,host)
        left=transfer_arm(query,roles,frame,before,observed,a)
        right=transfer_arm(query,roles,frame,before,observed,b)
        routed,direct=active ? (left,right) : (right,left)
        @assert routed.verdict==direct.verdict && direct.route=="direct"
        push!(offers,(;hot,active,routed,direct))
    end
    return (;target,pigment,scope=T.scope_identity(observed.context.scope),offers)
end

function transfer_game(model,public,swap)
    game=pinned_source(public)
    groups=copy(model.groups)
    results=NamedTuple[]
    queries=Dict{Int,NamedTuple}()
    previous=nothing
    function forecast(input)
        input.action["id"]==0 && return
        ref=previous.event["event_id"]
        @assert ref==input.before
        i=length(results)+1
        step=@timed transfer_case(model,queries,groups,ref,last(previous.observation.frames),model.clock+i,i,swap)
        push!(results,(;input...,group=get(groups,ref,nothing),query=step.value,step.bytes,ns=T.compression_ns(step)))
        println(game," ",i," ",step.value.offers[1].routed.route," ",round(step.time;digits=3))
        flush(stdout)
    end
    each_receipt(public,typemax(Int);before_action=forecast) do current
        event=current.event
        ref=event["event_id"]
        @assert !haskey(groups,ref)
        if event["action"]["id"]!=0
            check=T.read_json(joinpath(public,"checks",event["command_ref"]*".json"))
            check["event_ref"]==ref || error("Wrong public check")
            record=get(check,"repeat_confirmation",nothing)
            groups[ref]=isnothing(record) ? nothing : get(record,"group",nothing)
        end
        previous=current
    end
    @assert !isempty(results)
    return (;game,results)
end

function transfer_observer(ledger,learned,out,sources;swap=false)
    !ispath(out) || error("Output exists")
    Base.cumulative_compile_timing(true)
    verified=@timed restored_observer(ledger,learned)
    model=verified.value
    result=[transfer_game(model,public,swap) for public in sources]
    Base.cumulative_compile_timing(false)
    T.atomic_json(out,(;source=T.content_hash_file(ledger),approval=model.permit.approval.definition,
        ns=T.compression_ns(verified),verified.bytes,swap,result))
end
if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    swap=last(ARGS)=="--swap"
    transfer_observer(ARGS[1:3]...,ARGS[4:end-Int(swap)];swap)
end
