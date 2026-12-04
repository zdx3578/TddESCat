# Replay two archived publications and their source/held-out SDK receipts.
# The interface failure and confirmation are deliberately exercised by this
# regression. The archived solver did not dispatch either revision.
include("v14_recorded_click_programs.jl")

function recorded_publication(directory,catalog;interfaces=nothing)
    report=T.read_json(joinpath(directory,"readback.json"))
    events=Set(report["train_events"])
    stop=maximum(parse(Int,last(split(id,"-c"))) for id in events)
    prefixes=[last(confirmed_prefix(path,stop,catalog;through_sequence=stop)) for path in report["sources"]]
    training=prefixes[1:end-1]
    spans=map(training) do entries
        selected=findall(e->e.event["event_id"] in events,entries)
        @assert !isempty(selected) && selected==collect(first(selected):last(selected))
        entries[first(selected)-1:last(selected)]
    end
    observed=Dict{String,T.PublicEffects}()
    T.replay_effects!(observed,training)
    corpus=T.compile_sequence_corpus(spans;observations=observed)
    library=T.read_published_stitch(joinpath(directory,"publication");publication=report["publication"])
    programs=isnothing(interfaces) ? T.read_program_macros(library,corpus) :
        T.read_program_macros(library,corpus;interfaces)
    heldout=last(prefixes)
    i=only(findall(e->e.event["event_id"]==report["before"],heldout))
    @assert heldout[i+1].event["event_id"]==report["event"] && report["event"] ∉ events
    return (;programs,before=heldout[i],after=heldout[i+1],next=heldout[i+2],source=last(report["sources"]))
end

function recorded_interface_item(cursor,before,after)
    observed=T.observed_effects(before,after)
    step=cursor.program.steps[cursor.next_step]
    hits=T.program_click_bindings(step,T.public_components(last(before.observation.frames));cursor)
    command=only(hit for hit in hits if hit.action==observed.action)
    ports=map(step["effects"]) do raw
        e=only(e for e in observed.effects if string(e.family)==raw["family"] &&
            T.recorded_effect_relation(T.sequence_effect_record(e))==T.recorded_effect_relation(raw) &&
            T.local_output_observed(observed,e))
        if e.family==:measurement
            part=(;family=e.family,instance=e.context.instance,basis=e.context.before_value,expected=e.context.after_value)
            model=T.EffectModel(e.family,T.MotionShape(),nothing,collect(Int,e.values),
                T.ColorCell[],false,e.context.binding)
        else
            @assert e.family==:pigment
            part=(;family=e.family,basis=e.before,value=first(e.values),expected=last(e.values))
            model=T.EffectModel(e.family,T.shape_template(e.before),nothing,collect(Int,e.values),T.ColorCell[],false)
        end
        (;model,part,observed=T.local_query_observation(observed,e))
    end
    conditions=T.MotionPredicate[]
    chosen=(model=(rule=(effects=[p.model for p in ports],),condition=(atoms=conditions,)),fragments=[p.part for p in ports])
    item=(;action=observed.action,chosen,program_command=command)
    mapping=only(T.program_port_maps(cursor,item))
    application=T.program_application(cursor,item,mapping)
    @assert !isnothing(application) && mapping==collect(eachindex(ports))
    roles=map(mapping) do i
        model,part=ports[i].model,ports[i].part
        role=model.family==:measurement ? part.instance : T.shape_template(part.basis)
        (i,model.family,role,model.position,model.enclosed,T.program_operands(model,part,item.action))
    end
    return (;item,application,roles,conditions,command,ports)
end

function audit_interface_reuse(first_publication,second_publication,other_public)
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    source=recorded_publication(first_publication,catalog)
    prior=first(source.programs)
    cursor=T.ProgramCursor(prior,1,Any[])
    old=recorded_interface_item(cursor,source.before,source.after)
    decision=(public_observation=source.before.observation,)

    # Exercise the revocation path with a deliberately false assessment
    # placed in the contrasting original public context after the first click.
    failure=(response="effect_refuted",step=1,event=source.next.event["event_id"],
        before=source.after.event["event_id"],interface=old.application.interface,
        checks=[(query="regression-port",result="refuted",raw_effect=false)])
    revision=T.reopen_program_interface!(cursor,source.after.observation,failure,"recorded-interface-regression";programs=[prior])
    @assert revision.origin.publication==prior.publication && revision.origin.event==failure.event
    @assert revision.source_publications==Dict(first(prior.sources)=>prior.publication)

    registry=T.program_interface_registry([prior])
    published=recorded_publication(second_publication,catalog;interfaces=registry)
    current=first(p for p in published.programs if p.definition==prior.definition && p.sources!=prior.sources)
    @assert prior.publication!=current.publication && isempty(intersect(prior.sources,current.sources))
    @assert current.interfaces===prior.interfaces
    next=T.ProgramCursor(current,1,Any[])
    new=recorded_interface_item(next,published.before,published.after)
    @assert new.application.interface==old.application.interface
    visible=T.program_interface_view(next,new.application,decision,new.item)
    @assert visible.revision===revision && visible.ready && !visible.qualified
    refused=T.program_interface_view(next,new.application,(public_observation=source.after.observation,),new.item)
    @assert !refused.ready && !refused.qualified

    # Confirm the positive fixture with the independently read held-out ports.
    # Publication is recorded as provenance; qualification also needs domain.
    facts=T.program_decision_snapshot(decision,old.item)
    event=source.after.event["event_id"]
    @assert event ∉ prior.sources && event ∉ current.sources
    @assert all(p->!isnothing(p.observed),old.ports)
    common=(;event,before=source.before.event["event_id"],publication=prior.publication,facts)
    revision.confirmed[event]=common
    @assert !T.program_interface_view(next,new.application,decision,new.item).qualified
    revision.confirmed[event]=merge(common,(domain=visible.domain,interface=new.application.interface))
    @assert !T.program_interface_view(next,new.application,decision,new.item).qualified
    delete!(revision.confirmed,event)
    admitted=T.program_interface_view(cursor,old.application,decision,old.item)
    trial=merge(old.item,(program_application=old.application,program_interface=admitted,
        program_ports=collect(eachindex(old.ports))))
    measured=Dict(T.program_query(trial,p.part)=>p.observed for p in old.ports)
    assessment=(actual=measured,assessments=Dict(ref=>"supported" for ref in keys(measured)))
    ticket=(before=common.before,decision_sha256="replay-fixture",
        decision_record=Dict("command_id"=>source.after.event["command_ref"],"action"=>trial.action))
    stamp=T.frozen_step_confirmation(source.before,source.after,ticket)
    result=T.program_receipt!(cursor,trial,assessment,T.observed_effects(source.before,source.after);dispatch=stamp)
    note=Dict("purpose"=>"test_program_interface","interface_read"=>T.program_interface_read(admitted))
    proof=T.confirm_program_interface!(cursor,trial,result,stamp,note,source.before.observation;programs=[current])
    @assert proof.event==event && proof.version==revision.version
    @assert T.program_interface_view(next,new.application,decision,new.item).confirmation==(;proof.event,proof.digest)
    _,foreign=confirmed_prefix(other_public,1,catalog)
    other=first(foreign).observation
    @assert T.program_interface_domain(other)!=visible.domain
    # Give the foreign observation the identical public guard valuation so
    # the test isolates the domain check from any differences in scene facts.
    other_decision=(public_observation=merge((game_id=other.game_id,),
        (;frames=source.before.observation.frames,action=source.before.observation.action,
          levels_completed=source.before.observation.levels_completed,available_actions=source.before.observation.available_actions)),)
    outside=T.program_interface_view(next,new.application,other_decision,new.item)
    @assert outside.ready && outside.cell==visible.cell && !outside.qualified

    numeric_inputs=[(i,p.part.basis) for (i,p) in enumerate(new.ports) if p.part.family==:measurement]
    domain_key(roles;inputs=numeric_inputs,conditions=new.conditions)=
        T.program_step_interface(current,1,new.item.action["id"],roles,conditions,new.command;numeric_inputs=inputs)
    @assert domain_key(new.roles)==new.application.interface
    roles=Any[new.roles...]
    i=only(findall(p->p.part.family==:pigment,new.ports))
    port,family,role,_,enclosed,reading=roles[i]
    roles[i]=(port,family,role,T.anchor(new.ports[i].part.basis),enclosed,reading)
    binding=domain_key(roles)
    roles[i]=(port,family,role,nothing,enclosed,[reading[1:end-1];last(reading)+1])
    parameter=domain_key(roles)
    port,input=only(numeric_inputs)
    input_reading=domain_key(new.roles;inputs=[(port,input+1)])
    conditions=T.MotionPredicate[T.RecentAction(0),T.RecentAction(6)]
    guard=domain_key(new.roles;conditions)
    @assert guard==domain_key(new.roles;conditions=reverse(conditions))
    @assert allunique([domain_key(new.roles),binding,parameter,input_reading,guard])
    for key in (binding,parameter,input_reading,guard)
        @assert isnothing(T.program_interface_view(next,(interface=key,),decision,new.item))
    end

    # A saved publication-keyed revision still blocks the same verified
    # application from a different publication and keeps its old provenance.
    legacy_key=T.content_hash(T.JSON.json((prior.publication,prior.definition,1,old.item.action["id"],
        old.roles,T.predicate_record.(old.conditions))))
    legacy=merge(Base.structdiff(revision,NamedTuple{(:origin,:parent,:source_publications)}),
        (interface=legacy_key,confirmed=Dict{String,NamedTuple}(event=>common)))
    empty!(prior.interfaces)
    prior.interfaces[legacy_key]=legacy
    moved=recorded_interface_item(next,published.before,published.after)
    @assert isnothing(T.program_interface_view(next,moved.application,decision,moved.item))
    # An archive containing only a manufactured assessment cannot migrate
    # into production without the original bound counterexample receipt.
    rejected=try
        T.migrate_program_interface!(cursor,old.item,collect(eachindex(old.ports)),source.after,source.next,legacy_key)
        false
    catch err
        err isa ErrorException || rethrow()
        true
    end
    @assert rejected && haskey(prior.interfaces,legacy_key) && !haskey(prior.interfaces,moved.application.interface)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition([prior,current]))))
    @assert restored[1].interfaces===restored[2].interfaces
    return (;definition=prior.definition,publications=[prior.publication,current.publication],
        sources=[prior.sources,current.sources],heldout=source.source,event,response=source.after.event["response_blob"],
        original_ports=[(family=p.part.family,value=p.observed) for p in old.ports],
        interface=revision.interface,version=revision.version,revision.origin,revision.reads,
        refuted_before=source.after.event["event_id"],qualified_domain=visible.domain,excluded_domain=outside.domain,
        distinct_interfaces=(;binding,parameter,input_reading,guard),legacy=(publication=prior.publication,interface=legacy_key,qualified=false),
        scope="interface_revocation_and_confirmation_regression_on_original_publications_and_receipts")
end

length(ARGS)==3 || error("Usage: v14_recorded_program_interface_reuse.jl FIRST_PUBLICATION SECOND_PUBLICATION OTHER_PUBLIC")
println(T.JSON.json(audit_interface_reuse(abspath.(ARGS)...)))
