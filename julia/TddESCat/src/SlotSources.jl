# Only confirmed, explicitly configured prior sessions can supply a route.
# Retain the input windows used for induction (and the stopping witness, if
# needed), not a mutable pointer to another run or a source control grant.
function seal_slot_sources!(store,config,prior)
    result=NamedTuple[]
    advances=[(a,b) for (a,b) in prior.pairs if b.observation.state=="WIN" ||
        b.observation.levels_completed>a.observation.levels_completed]
    isempty(advances) && return result
    archive=Dict(e.event["event_id"]=>e for pair in prior.pairs for e in pair)
    directories=readdir(config.learning["prior_evidence"];join=true)
    for (a,b) in advances
        touched=String[]
        function lookup(ref)
            push!(touched,ref)
            return archive[ref]
        end
        proof=witnessed_slot_progress(a,b,lookup)
        (isnothing(proof) || isnothing(slot_preparation(proof))) && continue
        pushfirst!(touched,a.event["event_id"])
        pushfirst!(touched,b.event["event_id"])
        home=only(d for d in directories if isdir(d) && realpath(d)==d && isdir(joinpath(d,"commands")) &&
            isfile(joinpath(d,"events",first(touched)*".json")))
        source=RunStore(home)
        events=map(reverse!(touched)) do ref
            event=archive[ref].event
            write_blob(store,read_blob(source,event["response_blob"]))
            Dict(k=>event[k] for k in ("event_id","before_ref","action","sequence","intervention_group",
                "completion","request_sha256","response_blob","version_refs"))
        end
        push!(result,(;proof,events))
    end
    return result
end

function slot_source_seal(session,restored)
    sealed=get(session,"slot_progress_sources",())
    digest=isempty(sealed) ? nothing : response_digest(sealed)
    isnothing(restored) || digest==get(restored.state,:slot_seal,nothing) ||
        error("Slot source set changed on resume")
    return digest
end

# An already verified assignment needs a single byte per colour to look
# up its remaining distance. Store only digests, never the source frames.
function slot_distances(proof,entries)
    distances=Dict{String,Int}()
    for i in 1:length(proof.refs)-1
        frame=last(entries[proof.refs[i]].observation.frames)
        # Each input rectangle was checked by witnessed_slot_progress.
        values=UInt8[frame[f.box[2]+1,f.box[1]+1] for f in proof.fields]
        distances[content_hash(values)]=length(proof.refs)-1-i
    end
    return distances
end

function slot_route_sources(store,session)
    sealed=get(session,"slot_progress_sources",())
    isempty(sealed) && return NamedTuple[]
    get(session,"prior_relation_policies_only",false) && error("Policy-only target received slot hypotheses")
    prior=read_json(store_path(store,"prior-events.json"))
    prior_sequence_index(prior)
    original=Dict(e["event_id"]=>e for e in prior)
    order=sort!(collect(keys(original)))
    previous=Dict(order[i]=>order[i-1] for i in 2:length(order))
    seen=Set{String}()
    result=NamedTuple[]
    for item in sealed
        events=item["events"]
        entries=Dict{String,NamedTuple}()
        for (i,e) in pairs(events)
            ref=e["event_id"]
            !haskey(entries,ref) && e["completion"]=="confirmed" &&
                all(e[k]==v for (k,v) in original[ref]) || error("Unverified slot source receipt")
            prefix="e-"*first(content_hash(codeunits(e["intervention_group"])),16)*"-"
            ref==prefix*command_id(e["sequence"]) || error("Mismatched slot source session")
            prev=get(previous,ref,"")
            e["before_ref"]==(startswith(prev,prefix) ? prev : nothing) &&
                (i==1 || e["before_ref"]==events[i-1]["event_id"]) || error("Broken slot source prefix")
            entries[ref]=experiment_entry(store,e)
        end
        before,after=entries[events[end-1]["event_id"]],entries[last(events)["event_id"]]
        proof=witnessed_slot_progress(before,after,ref->entries[ref])
        !isnothing(proof) && !isnothing(slot_preparation(proof)) && response_digest(proof)==response_digest(item["proof"]) &&
            proof.id ∉ seen || error("Changed or repeated slot source")
        push!(seen,proof.id)
        push!(result,(;proof,guid=before.observation.guid,menu=before.observation.available_actions,
            distances=slot_distances(proof,entries)))
    end
    return result
end
