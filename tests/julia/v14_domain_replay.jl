using TddESCat
const T=TddESCat

function domain_report(path)
    rows=T.recover_run(T.RunStore(path);read_only=true)
    meter=T.MeterContext()
    received=NamedTuple[]
    for (a,b) in zip(rows,Iterators.drop(rows,1))
        b.observation.action["id"]==0 && continue
        T.meter_context!(meter,a.observation)
        effects=T.observed_effects(a,b;meters=meter)
        sample=T.motion_example(a,b)
        push!(received,(;a,b,effects,sample,trial=T.PublicTrial(sample,b.observation.action,effects)))
    end
    source,revision=received[2],received[4]
    live=collect(values(meter.bindings))
    rule=T.observed_joint_model(source.effects,source.sample.before,source.sample.after)
    measured=only(filter(x->x.family==:measurement,rule.effects))
    counter=only(filter(x->x.family==:count && length(x.template)==2,rule.effects))
    count_event=only(filter(x->x.family==:count && length(x.context.prototype)==2,source.effects.effects))
    getpart(m,frame;meters=live)=T.result_model(m,frame,T.public_components(frame),(),source.b.observation.action;meters)
    countpart=getpart(counter,source.sample.before)
    msource=getpart(measured,source.sample.before)
    mbefore=getpart(measured,revision.sample.before)
    refined=T.refine_measurement_scope(rule,[r.trial for r in received[1:4]])
    refinedmeter=only(filter(e->e.family==:measurement,refined.effects))
    mafter=getpart(refinedmeter,revision.sample.before)
    actual=T.model_count(counter,source.sample.after,T.public_components(source.sample.after);meters=live)
    raw=count(g->T.shape_template(g)==counter.template,T.public_components(source.sample.before))
    no_meter=getpart(counter,source.sample.before;meters=())
    input=T.program_input(countpart)
    observed=T.observed_port(count_event,false)
    input==observed || error("Program count input differs from witnessed port")
    read_port=T.program_input(msource)
    function resource(model)
        dynamics=T.MeterDynamics()
        for row in model.readings
            T.record_meter_transition!(dynamics,source.b.observation.action["id"],(),false,true,row.before,row.after,row.event)
        end
        binding=model.measurement
        scope=(id=T.meter_identity(binding),capacity=T.meter_length(binding.face.box),binding,
            reads=[binding.calibrated_at],domains=Dict(),model=T.fit_meter_dynamics(dynamics))
        control=(scopes=[scope],)
        charge=T.resource_readings(control,revision.sample.before)
        projected=T.visual_meter_prediction(nothing,control,source.b.observation.action["id"],(),charge,false)
        return collect(last(only(projected.value)))
    end
    remote = only(g for g in T.public_components(source.sample.before) if first(g)[3] == 9)
    remote_template = T.shape_template(remote)
    unaffected = T.discrete_members(counter.count_domain,remote_template,revision.sample.after,
        T.public_components(revision.sample.after),())
    length(unaffected)==1 && T.count_domain_ref(counter.count_domain,remote_template)==T.count_domain_ref(T.CountDomain(),remote_template) ||
        error("An unrelated object query was revoked along with the instrument reading")
    proposals_before=T.measurement_trials(rule,[mbefore])
    proposals_after=T.measurement_trials(refined,[mafter])
    return Dict("source"=>source.sample.event_id,"revision"=>revision.sample.event_id,"raw_count"=>raw,
        "learning_count"=>count_event.context.before_count,"prediction_count"=>countpart.basis,
        "program_count"=>input.count,"verified_count"=>actual,"missing_meter"=>isnothing(no_meter) ? "unknown" : "known",
        "untouched"=>length(only(unaffected)),"prediction_before"=>sort!(unique([v.value for v in mbefore.images])),
        "prediction_after"=>sort!(unique([v.value for v in mafter.images])),
        "resource_before"=>resource(measured),"resource_after"=>resource(refinedmeter),
        "program_meter"=>read_port.value,"scoped_instances"=>length(unique([x.instance for x in (msource,mbefore,mafter)])),
        "separation_before"=>T.measurement_separation(proposals_before),"separation_after"=>T.measurement_separation(proposals_after))
end

T.atomic_json(ARGS[2],domain_report(ARGS[1]))
