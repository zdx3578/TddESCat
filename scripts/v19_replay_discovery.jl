# A chronological, read-only evaluation on already audited actions. There
# is no policy dispatch or environment connection in this process.
using TddESCat
const T=TddESCat

function measure_window(interventions,groups,source_index,previous,number)
    excluded=[ref for r in interventions for ref in (r.event,r.before)]
    sources=T.available_discovery_sources(source_index,excluded;groups)
    learned=T.discover_cover_method(sources)
    menu=T.menu_transfer(interventions,learned,previous,groups)
    discovery=(;version=4,menu,sources,learning=learned.status,methods=[])
    return (;id=last(interventions).event,phase="settled",start_step=number-length(interventions)+1,
        end_step=number,discovery,interventions,preservation_problems=[])
end

function replay_discovery(task)
    prior=nothing
    samples=NamedTuple[]
    revisions=T.DependencyIndex()
    methods=T.DependencyIndex()
    groups=Dict{String,String}()
    publications=NamedTuple[]
    probes=NamedTuple[]
    windows=NamedTuple[]
    interventions=NamedTuple[]
    previous=nothing
    number=0
    for record in task["records"]
        event=record["event"]
        ref=event["event_id"]
        action=Dict{String,Int}(event["action"])
        reset=action["id"]==0
        if !reset
            !isnothing(prior) && event["before_ref"]==prior.event["event_id"] &&
                action["id"] in prior.observation.available_actions || error("Invalid public transition")
        end
        # Determine the entire proposal before decoding the paid answer.
        key=T.action_key(action)
        trial=!reset && action["id"] in 1:6 && length(samples)>=3 ?
            T.active_context(revisions,samples,key) : (;status=:insufficient_history)
        bytes=codeunits(record["response"])
        T.content_hash(bytes)==event["response_blob"] || error("Public response changed")
        observation=T.validate_response(bytes,task["game"],nothing,action)
        entry=(;event,observation)
        if reset
            empty!(samples)
            prior=entry
            continue
        end
        isnothing(record["group"]) || (groups[ref]=record["group"])
        number+=1
        pattern=T.receipt_pattern(prior,entry)
        observed=T.context_readout(pattern;spatial=task["extended"])
        if isnothing(observed) || action["id"] ∉ 1:6
            empty!(samples)
        else
            push!(samples,(;event=ref,before=pattern.before,command=key,observed...))
            length(samples)>T.CONTEXT_SPAN && popfirst!(samples)
        end
        if trial.status in (:predicted,:probe)
            o=trial.obligation
            actual=isnothing(observed) ? nothing : observed.detail
            outside=T.outside_confirmation_sources(groups,ref,o.material.training)
            reason=isnothing(actual) ? :context_unread : !outside ? :context_training_group :
                isnothing(o.expected) ? :context_measured : actual==o.expected ? :context_supported : :context_refuted
            revision=reason in (:context_measured,:context_refuted) ?
                (;retired=o.definition,cutoff=ref,T.context_revision(samples,key)...) : nothing
            if !task["extended"] && !isnothing(revision) && revision.status==:insufficient_reads
                revision=merge(revision,(;status=:fixed_conflict))
            end
            T.register_context!(revisions,o,reason,ref,revision)
            push!(probes,(;event=ref,query=o,actual,reason,revision))
        end
        traces=Dict{Symbol,NamedTuple}()
        T.receipt_cover_traces!(traces,pattern)
        append!(publications,T.publish_discovery_traces!(methods,traces,ref))
        phases=[(;changed=w.alignment==:aligned ? length(w.edits)÷4 : nothing) for w in pattern.windows]
        menu(x)=Dict("state"=>x.state,"available_actions"=>collect(x.available_actions))
        public_observation=(;before=menu(prior.observation),after=menu(observation),phases)
        source=T.action_object_source(prior,entry,event["dispatch"]["decision_sha256"])
        category=T.classify_intervention(samples,source,T.semantic_hash(source),string(pattern.boundary),length(phases);
            extended=task["extended"])
        push!(interventions,(;event=ref,before=pattern.before,action,public_observation,category))
        if length(interventions)==T.PUBLIC_DIAGNOSIS_INTERVAL
            body=measure_window(interventions,groups,methods,previous,number)
            previous=T.parse_json(T.JSON.json(body))
            push!(windows,body)
            interventions=NamedTuple[]
        end
        prior=entry
    end
    isempty(interventions) || push!(windows,measure_window(interventions,groups,methods,previous,number))
    return (;publications,windows,probes)
end

println(T.JSON.json(replay_discovery(T.parse_json(read(stdin,String)))))
