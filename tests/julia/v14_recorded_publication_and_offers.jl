# Reattach a real E-Stitch result to the cognitive state that preceded publication.
using TddESCat
import TOML
const T = TddESCat

function check_recorded_publication(source, output)
    original = T.RunStore(source)
    supervision = T.read_json(joinpath(source,"supervision.json"))
    catalog = T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    arc = T.read_json(joinpath(source,"arc-source.json"))
    game = arc["game_id"]
    @assert arc["environment"]=="official_offline_http" && arc["catalog_sha256"]==catalog["catalog_sha256"]
    @assert arc["game_source_sha256"]==catalog["games"][game]["source_sha256"]
    entries = T.recover_run(original;read_only=true)
    cp(source, output)
    store = T.RunStore(output)
    ref = T.read_json(joinpath(output,"learning","cognitive-current.json"))["manifest"]
    manifest = T.parse_json(String(T.read_blob(store,ref)))
    @assert manifest["build"]["build"] == supervision["learning_build"]
    restored = T.recover_cognition(store,entries;build=manifest["build"])
    @assert isempty(restored.remaining) && restored.manifest["event"]==last(entries).event["event_id"]
    run = restored.owners["run"]
    jobs = [T.restore_online_job(store,basename(path)) for path in T.learning_jobs(store)
            if isfile(joinpath(path,"frozen-consumer.json")) && isfile(joinpath(path,"worker-status.json"))]
    effect = only(filter(job->job.kind==:effect,jobs))
    status = T.read_json(joinpath(effect.job,"worker-status.json"))
    profile = normpath(joinpath(@__DIR__,"../../config/v14_public25.toml"))
    archived,local_profile = TOML.parsefile(joinpath(output,"agent.toml")),TOML.parsefile(profile)
    @assert all(k->archived[k]==local_profile[k],("execution","search","planning"))
    cfg = T.load_run_config(profile)
    @assert T.content_hash(read(cfg.learning["policy_file"]))==status["policy_sha256"]
    saved = T.read_json(joinpath(effect.job,"observations.json"))
    activated = T.activate_constructed_schemas!(run.state.knowledge,effect.prepared.corpus,effect.prepared.pairs,
        T.mechanism_limits(cfg))
    @assert sort(activated)==sort(saved["activated"])
    original_lengths = sort!(unique(length(rule.references) for rule in run.state.knowledge.rules))
    @assert length(original_lengths)==1
    publication = T.collect_effect_learning!(run.state.knowledge,cfg,store,effect.prepared,status)
    @assert !isnothing(publication)
    rules = run.state.knowledge.rules
    resulting_lengths = sort!(unique(length(rule.references) for rule in rules))
    @assert length(resulting_lengths)>1 && issubset(original_lengths,resulting_lengths)
    key(rule) = (T.mechanism_key(rule),Tuple(sort(rule.references)))
    @assert length(unique(key.(rules)))==length(rules)
    @assert T.collect_effect_learning!(run.state.knowledge,cfg,store,effect.prepared,status)==publication
    @assert key.(rules)==key.(run.state.knowledge.rules)
    report = (;game,receipts=length(entries),watermark=manifest["event"],worker=status["frozen_search"]["manifest"],
        publication,prior_reference_lengths=original_lengths,reference_lengths=resulting_lengths,
        confirmed_rules=length(rules),idempotent=true)
    T.atomic_json(joinpath(output,"recorded-publication-verification.json"),report)
    println(T.JSON.json(report))
end

function check_recorded_offers(source, output)
    store = T.RunStore(source)
    entries = T.recover_run(store;read_only=true)
    ref = T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
    manifest = T.parse_json(String(T.read_blob(store,ref)))
    restored = T.recover_cognition(store,entries;build=manifest["build"])
    @assert isempty(restored.remaining) && restored.manifest["event"]==last(entries).event["event_id"]
    state = restored.owners["run"].state
    obs = last(entries).observation
    scene = T.relation_context(obs)
    cell = haskey(state.relations.history_scopes,scene) ?
        T.public_history_cell(state.relations,scene,state.relations.previous) : nothing
    offers = T.mixed_prefix_experiments(state.experiments,obs.levels_completed,obs.available_actions,state.history;cell)
    @assert !isempty(offers) && all(row->hasproperty(row,:independent),offers)
    ranked = [(;action) for action in T.public_action_candidates(obs,512).actions]
    scheduled = T.scheduled_experiments(state.experiments,ranked,obs.available_actions,manifest["event"];
        level=obs.levels_completed,history=state.history,cell)
    @assert !isempty(scheduled) && hasproperty(last(scheduled),:preview)
    mixed_count = length(offers)
    append!(offers,scheduled)
    @assert length(offers)==mixed_count+length(scheduled)
    out = (;game=obs.game_id,watermark=manifest["event"],mixed_count,scheduled=length(scheduled),offers=length(offers))
    T.atomic_json(output,out)
    println(T.JSON.json(out))
end

if abspath(PROGRAM_FILE)==@__FILE__
    publication = first(ARGS)=="publication"
    (publication ? check_recorded_publication : check_recorded_offers)(abspath(ARGS[2]),abspath(ARGS[3]))
end
