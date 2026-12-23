# Independent source groups for handler generation, observer feature
# discovery, net-price validation and later calls on the frozen program.
include("v21_demand_replay.jl")

function group_record(store,ref)
    event=T.read_json(T.store_path(store,"events",ref*".json"))
    check=T.read_json(T.store_path(store,"checks",event["command_ref"]*".json"))
    @assert check["event_ref"]==ref
    return (;event=ref,group=check["repeat_confirmation"]["group"],order=event["sequence"])
end

function member_case(store,c)
    problem=path_problem(store,c)
    context=problem.setup()
    empty!(context.env.postings)
    return (;problem.compiled,context)
end

# A five-arm exchange under the same observed cold or previously cached
# condition. The coarse arm can read only the shared, constant interface.
function compare_decisions(compiled,env,target,order,known,permits,rotation)
    choices=NamedTuple[]
    arms=(:baseline,:observe,:coarse,:combined,:restored)
    for i in eachindex(arms)
        arm=arms[mod1(i+rotation,length(arms))]
        mode=arm===:coarse ? :combined : arm
        permit=arm===:coarse ? permits.coarse : permits.full
        buf=NamedTuple[]
        e=deepcopy(env)
        host=T.MemberRouter(known,order,[permit];mode)
        t=@timed Base.ScopedValues.with(T.MEMBER_ROUTER=>host,T.RELATION_REQUEST_TRACE=>buf) do
            T.requested_relation_truth(compiled,e,target;caller=:effect_condition)
        end
        rec=only(buf)
        d=rec.work.handler
        @assert d.consumer=="effect_condition"
        first=rec.route===:direct ? rec.work.first : d.physical.first
        push!(choices,(;arm=string(arm),route=string(rec.route),rec.result,d.choice,d.values,d.estimate_ns,
            d.observer,d.definition,d.approval,d.observation_ns,d.execution_ns,rec.checks_ns,rec.total_ns,
            ns=T.compression_ns(t),t.bytes,first))
    end
    @assert all(row->row.result.verdict==choices[1].result.verdict,choices)
    return choices
end

function exchange_observer(public,source,learned,out)
    !ispath(out) || error("Output exists")
    store=T.RunStore(public)
    origin=T.content_hash_file(source)
    trained=T.read_json(learned)
    @assert trained["source"]==origin
    handler=T.restore_row_handler(trained["evidence"]["program"])
    cases=T.read_json(source)["cases"]
    events=sort!([group_record(store,ref) for ref in unique(c["event"] for c in cases)];by=x->x.order)
    history=Dict{String,Union{Nothing,String}}()
    groups=unique(r.group for r in events)
    seeds=[r for r in events if r.group in groups[1:3]]
    @assert Set(r.event for r in seeds)==Set(r["event"] for r in trained["trials"] if r["group"]=="discovery")
    training,validation=NamedTuple[],NamedTuple[]
    calls=NamedTuple[]
    approval=nothing
    permits=nothing
    generation=nothing
    offset=0
    for ev in events
        history[ev.event]=ev.group
        stage=ev.group in groups[1:3] ? "seed" : ev.group in groups[4:6] ? "discovery" :
            ev.group in groups[7:8] ? "validation" : "later"
        if stage=="validation" && isnothing(generation)
            fitted=@timed T.discover_member_observer(training)
            @assert fitted.value.status==:candidate
            generation=(;fitted.value...,ns=T.compression_ns(fitted),fitted.bytes)
        end
        if stage=="later" && isnothing(permits)
            admitted=@timed begin
                full=T.MemberPermit(handler,training,validation;seeds)
                coarse=T.MemberPermit(handler,training,validation;seeds,available=())
                (;full,coarse)
            end
            permits=admitted.value
            @assert generation.program==permits.full.program
            material(p)=(;p.approval,p.program)
            approval=(;full=material(permits.full),coarse=material(permits.coarse),
                ns=T.compression_ns(admitted),admitted.bytes)
        end
        for c in cases
            c["event"]==ev.event || continue
            (;compiled,context)=member_case(store,c)
            target=c["subject"]
            for phase in c["stages"]
                # Intervene on index and term residency separately. Before
                # any arm, pay for the same input condition. A withdrawal
                # can leave an index present but not usable for a shortcut.
                for preparation in ("cold","column","term")
                    read=deepcopy(context)
                    retire!(read,phase["cut"])
                    hot=preparation=="term"
                    setup=@timed if hot
                        T.evaluate_prepared_relation(compiled,read.env,:observation)
                    elseif preparation=="column"
                        T.relation_matching_rows(read.env,read.edge,(target,nothing))
                    end
                    offset+=1
                    decisions=if stage=="later"
                        compare_decisions(compiled,read.env,target,ev.order,history,permits,offset)
                    else
                        nothing
                    end
                    pair=@timed T.compare_member_methods(compiled,deepcopy(read.env),deepcopy(read.env),
                        target,handler;group=ev.group,order=ev.order,demand_first=isodd(div(offset,2)))
                    trial=pair.value
                    @assert trial.status===:measured
                    if !isnothing(decisions)
                        @assert all(d->d.result.verdict==trial.direct.result.verdict,decisions)
                    end
                    stage=="discovery" && push!(training,trial.row)
                    stage=="validation" && push!(validation,trial.row)
                    push!(calls,(;stage,request=c["request"],phase=phase["stage"],hot,preparation,trial,decisions,
                        setup_ns=T.compression_ns(setup),setup_bytes=setup.bytes,paired_ns=T.compression_ns(pair),pair.bytes))
                end
            end
        end
        println("source ",ev.order," ",stage," ",length(calls));flush(stdout)
    end
    @assert !isnothing(approval)
    T.atomic_json(out,(;origin,handler=handler.program.definition,events,generation,approval,calls))
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && exchange_observer(ARGS...)
