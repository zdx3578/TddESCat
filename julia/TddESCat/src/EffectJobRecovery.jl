# An effect job is prepared after settlement. Its source construction may
# therefore have more owners than the last settled receipt. Rebuild the
# construction before accepting a later worker assessment. Never restore
# a queue, qualification or rule by copying the worker's claimed results.
effect_job_name(n)="job-"*lpad(n,6,'0')

function checked_effect_batch(state,entry,batch,n;sources=nothing)
    0<n<=length(state.pairs) || error("Truncated pending effect batch")
    pairs=state.pairs[1:n]
    check_effect_sources(pairs,entry,batch,state.knowledge;sources)
    return pairs
end

function check_effect_sources(pairs,entry,batch,knowledge;sources=nothing)
    !isempty(pairs) && learning_batch(pairs)==batch ||
        error("Effect job does not own the pending observation prefix")
    cutoff=entry.event["sequence"]
    invalid=knowledge.dependencies.invalid
    if !isnothing(sources)
        wanted=Set(s.event["event_id"] for pair in pairs for s in pair)
        prefix=Dict(s.event["event_id"]=>s for s in sources if s.event["event_id"] in wanted)
        for pair in pairs, s in pair
            actual=get(prefix,s.event["event_id"],nothing)
            !isnothing(actual) && isequal(s.event,actual.event) &&
                all(f->isequal(getfield(s.observation,f),getfield(actual.observation,f)),fieldnames(PublicObservation)) ||
                error("Frozen effect differs from its original receipt")
        end
    end
    previous=0
    for (pre,post) in pairs
        before=pre.event
        result=post.event
        result["completion"]=="confirmed" && before["completion"]=="confirmed" &&
            result["action"]["id"]>0 && result["before_ref"]==before["event_id"] &&
            previous<=before["sequence"]<result["sequence"]<=cutoff ||
            error("Effect job crosses the confirmed watermark")
        live_effect_pair(invalid,pre,post) ||
            error("Effect job consumed withdrawn evidence")
        previous=result["sequence"]
    end
    return pairs
end

function check_effect_worker(job,batch,manifest,status,engine,policy)
    digest=content_hash(read(joinpath(job,"input","manifest.json")))
    manifest["job_id"]==basename(job) && manifest["evidence_snapshot_id"]==batch["evidence_snapshot_id"] &&
        all(k->manifest["engine_pin"][k]==engine[k],("binary_sha256","build_sha256")) &&
        status["binary_sha256"]==engine["binary_sha256"] &&
        status["policy_sha256"]==manifest["config_file"]["sha256"]==policy &&
        get(status["frozen_search"],"manifest",nothing)==digest ||
        error("Changed effect worker or frozen input")
    return digest
end

function check_effect_preparation(job,prepared,batch)
    frozen=job.prepared
    job.kind===:effect && prepared.job==job.job && frozen.batch==prepared.batch==batch &&
        frozen.evidence==prepared.evidence==batch["evidence_snapshot_id"] &&
        learning_batch(frozen.pairs)==batch && frozen.manifest==prepared.manifest &&
        frozen.corpus.programs==prepared.corpus.programs && frozen.corpus.origins==prepared.corpus.origins &&
        frozen.corpus.signature==prepared.corpus.signature || error("Changed effect consumer")
    return nothing
end

# Only look at the current frozen slot or its immediate successor. A
# background process may have durable output but no committed assessment.
# Such a job remains in flight, exactly as it would between online steps.
function resume_effect_job!(commit,store,config,entry,state,jobs;sources=nothing)
    !isnothing(config.learning) && get(config.learning,"background_search",false) || return nothing
    knowledge=state.knowledge
    prepared_already=!isnothing(jobs.inflight)
    number=knowledge.learning_jobs+Int(!prepared_already)
    name=effect_job_name(number)
    prepared_already && name!=jobs.inflight && error("Pending learning job changed slot")
    path=store_path(store,"learning",name)
    batchfile=joinpath(path,"batch.json")
    if !isfile(batchfile)
        if prepared_already && restore_online_job(store,name).kind===:effect
            error("Missing committed effect batch")
        end
        return nothing
    end
    assessed=isfile(joinpath(path,"assessment.json"))
    # The moment before freezing an input is not a worker result. Leave
    # these obligations on the normal unpublished-input recovery path.
    manifestfile=joinpath(path,"input","manifest.json")
    prepared_on_disk=isfile(manifestfile)
    frozen=isfile(joinpath(path,"frozen-consumer.json"))
    !prepared_already && !assessed && !frozen && return nothing
    frozen==prepared_on_disk && (frozen || !prepared_already) ||
        error("Missing frozen effect job input")
    batch=read_json(batchfile)
    observed=read_json(joinpath(path,"observations.json"))
    publication=store_path(store,"publication")
    prior=read_json(joinpath(path,"construction-input.json"))
    job=frozen ? restore_online_job(store,name) : nothing
    if frozen
        job.kind===:effect || error("Pending batch belongs to another learning consumer")
        manifest=read_json(manifestfile)
        manifest==job.prepared.manifest && manifest["job_id"]==name &&
            job.prepared.batch==batch && job.prepared.evidence==batch["evidence_snapshot_id"] &&
            length(job.prepared.pairs)==config.learning["batch_confirmed_events"] ||
            error("Changed stored effect input")
        check_effect_sources(job.prepared.pairs,entry,batch,knowledge;sources)
        prepared_already && !assessed && return nothing
    end
    if frozen && assessed
        status=read_json(joinpath(path,"worker-status.json"))
        launch=read_json(store_path(store,"supervision.json"))
        check_effect_worker(path,batch,manifest,status,launch["engine_identity"],launch["policy_sha256"])
    end
    if !prepared_already
        n=config.learning["batch_confirmed_events"]
        pairs=checked_effect_batch(state,entry,batch,n;sources)
        learning_head(publication)==prior || error("Changed library before pending effect construction")
        # Recompute from the restored scientific owners and the paid pairs.
        # existing_job uses the frozen manifest and starts no search.
        prepared=prepare_effect_learning!(knowledge,config,store,pairs,nothing;
            existing_job=path,verify_only=true)
        isnothing(prepared)==!frozen || error("Changed effect search eligibility")
        frozen && check_effect_preparation(job,prepared,batch)
        knowledge.learning_jobs=number
        deleteat!(state.pairs,1:n)
        jobs=merge(jobs,(;last_job=:effect,inflight=frozen ? name : nothing))
        commit(jobs)
    else
        prepared=job.prepared
    end
    if !frozen || !assessed
        return (;job=name,status=frozen ? "inflight" : "no_terms",prepared=!prepared_already,publication=nothing)
    end
    live=learning_head(publication)
    get(live,"construction",nothing)==observed["construction_head"] &&
        get(live,"publication",nothing)==get(prior,"publication",nothing) ||
        error("Pending effect assessment has a different parent")
    published=collect_effect_learning!(knowledge,config,store,prepared,status;verify_only=true)
    if !isnothing(published)
        published in jobs.publications || push!(jobs.publications,published)
    end
    commit(merge(jobs,(;inflight=nothing)))
    return (;job=name,status="assessed",prepared=!prepared_already,publication=published)
end
