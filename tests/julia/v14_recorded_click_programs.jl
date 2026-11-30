# Read an existing original Public25 receipt prefix. This entry has no game,
# transport, synthetic observation, or host dependency installation path.
using TddESCat
const T = TddESCat

function confirmed_prefix(public, limit, catalog;through_sequence=nothing)
    source = T.read_json(joinpath(public,"arc-source.json"))
    game = source["game_id"]
    expected = catalog["games"][game]
    @assert source["environment"] == "official_offline_http"
    @assert source["catalog_sha256"] == catalog["catalog_sha256"]
    @assert source["game_source_sha256"] == expected["source_sha256"]
    @assert source["metadata_sha256"] == expected["metadata_sha256"]
    store = T.RunStore(public)
    entries = NamedTuple[]
    sequence = Dict{String,Int}()
    previous = nothing
    count = 0
    for (i,path) in enumerate(sort!(readdir(joinpath(public,"commands");join=true)))
        !isnothing(through_sequence) && i>through_sequence && break
        c = T.read_json(path)
        @assert basename(path) == T.command_id(i) * ".json" && c["sequence"] == i
        @assert c["command_id"] == T.command_id(i) && c["completion"] == "confirmed"
        @assert T.content_hash(codeunits(c["request_body"])) == c["request_sha256"]
        o = T.checked_receipt(store,c)
        o isa T.PublicObservation || continue
        @assert o.game_id == game
        T.check_frozen_prediction(store,c,o.action,sequence)
        e = T.read_json(joinpath(public,"events",c["event_id"] * ".json"))
        @assert e == T.event_record(c,o) && e["before_ref"] == previous
        push!(entries,(event=e,observation=o))
        previous = e["event_id"]
        sequence[previous] = i
        count += o.action["id"] != 0
        count == limit && break
    end
    @assert !isempty(entries) && first(entries).observation.action["id"] == 0
    return game,entries
end

function read_click_programs(public, limit, catalog)
    game,entries = confirmed_prefix(public,limit,catalog)
    observations = Dict{String,T.PublicEffects}()
    corpus = T.compile_sequence_corpus([entries];observations)
    by_event = Dict(r.event["event_id"]=>r for r in entries)
    registry,_ = T.registry_from(corpus.signature,[])
    clicks = NamedTuple[]
    for (source,scope) in zip(corpus.programs,corpus.scopes)
        steps = T.decode_program_steps(T.decode_program(source,registry),registry)
        T.verify_program_interval(steps,registry,scope,1,length(steps.steps))
        T.verify_program_interval(steps,registry,T.parse_json(T.JSON.json(scope)),1,length(steps.steps))
        for (row,typed) in zip(scope["steps"],steps.steps)
            a = row["action"]
            a["id"]==6 || continue
            before = by_event[row["before_ref"]]
            support = row["command_role"]["support"]
            @assert row["command_role"]["response_blob"] == before.event["response_blob"]
            parts = T.color_components(last(before.observation.frames))
            owner = parts.owner[a["y"]+1,a["x"]+1]
            @assert Set(support) == Set(parts.groups[owner])
            @assert typed.command["kind"] == "Slot" && last(typed.layout["input_ports"]) == "command-target"
            hits = T.program_click_bindings(row,parts.groups)
            @assert count(h->h.action == a && Set(h.support) == Set(support),hits)==1
            query = (contract=typed.layout["command_role"],point=(a["x"],a["y"]),support=T.semantic_hash(support),
                alternatives=sort!([(h.action["x"],h.action["y"]) for h in hits]))
            result = T.program_command_observation(query,before.observation,observations[row["event_ref"]])
            @assert result.status == :command_role_observed && result.support == T.semantic_hash(support)
            @assert result.before == row["before_ref"] && result.alternatives == query.alternatives
            families = [effect["family"] for effect in row["effects"]]
            touched = T.effect_points(support)
            remote = [e["family"] for e in row["effects"] if !isempty(e["changed"]) &&
                isdisjoint(touched,Tuple.(e["changed"]))]
            push!(clicks,(event=row["event_ref"],before=row["before_ref"],action=a,families,remote_effects=remote,
                matched_targets=length(hits),source_blob=by_event[row["event_ref"]].event["response_blob"]))
        end
    end
    obligations = [(event=r["event_ref"],dependencies=get(r,"dependency_events",[r["dependency_event"]]))
        for r in corpus.obligations if r["reason"]=="suffix_read_unresolved"]
    @assert all(r->all(id->by_event[id].event["sequence"]<by_event[r.event].event["sequence"],r.dependencies),obligations)
    return (;game,source=public,records=length(entries),confirmed_clicks=count(r->r.observation.action["id"]==6,entries),
        programs=length(corpus.programs),click_steps=clicks,command_without_selection=count(c->"selection" ∉ c.families,clicks),
        blocked_suffixes=obligations)
end

function publish_click_program(paths,first_command,last_command,destination,catalog)
    first_command < last_command || error("A program needs at least two adjacent commands")
    repo = normpath(joinpath(@__DIR__,"../.."))
    prefixes = [last(confirmed_prefix(path,last_command,catalog;through_sequence=last_command)) for path in paths]
    @assert length(paths)>=3 && allunique(first(events).observation.guid for events in prefixes)
    windows = map(prefixes) do events
        start = something(findfirst(e->e.event["sequence"]==first_command,events))
        stop = something(findfirst(e->e.event["sequence"]==last_command,events))
        @assert start>1 && stop-start==last_command-first_command
        events[start-1:stop]
    end
    trained,heldout = windows[1:end-1],last(windows)
    observations = Dict{String,T.PublicEffects}()
    T.replay_effects!(observations,prefixes[1:end-1])
    corpus = T.compile_sequence_corpus(trained;observations)
    @assert length(corpus.programs)==length(trained)
    refs = [ref for scope in corpus.scopes for ref in scope["events"]]
    @assert allunique(refs) && isdisjoint(refs,[r.event["event_id"] for r in last(prefixes)])
    snapshot = "sequence-" * T.program_corpus_key(corpus)
    input = joinpath(destination,"input")
    library = joinpath(destination,"publication")
    mkdir(destination)
    output = mkdir(joinpath(destination,"output"))
    T.freeze_stitch_job(input,"recorded-click-program",snapshot,T.LibrarySnapshot(),corpus.signature,
        corpus.programs,corpus.origins,corpus.slots;repo_root=repo,config_path=joinpath(repo,"config/stitch.toml"),
        input_scope_complete=isempty(corpus.obligations),intent="program",consumer="program-semantics",obligation_refs=refs)
    worker = joinpath(repo,"target/release/tddesc-stitch")
    open(joinpath(destination,"worker.log"),"w") do log
        run(pipeline(Cmd([worker,"--manifest",joinpath(input,"manifest.json"),"--output",output]);stdout=log,stderr=log))
    end
    verified = T.read_stitch_rounds(input,output)
    id = T.publish_stitch!(library,verified;current_evidence=snapshot,
        validate_consumer=p->!isempty(T.read_program_macros(p,corpus)))
    isnothing(id) && error("No executable two-step macro was published from these authentic windows")
    published = T.read_published_stitch(library;publication=id)
    knowledge = T.OnlineKnowledge()
    append!(knowledge.programs,T.read_program_macros(published,corpus))
    before,after = heldout[1:2]
    actual = after.observation.action
    @assert actual["id"]==6
    observation = before.observation
    groups = T.public_components(last(observation.frames))
    initial = [T.ProgramCursor(p,1,Any[]) for p in knowledge.programs]
    cursors = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(initial))))
    actions = T.program_click_actions(knowledge,nothing,groups,observation.available_actions;include_starts=false,continuations=cursors)
    @assert actual in actions
    history = [e.observation.action["id"] for e in last(prefixes) if e.event["sequence"]<=before.event["sequence"]]
    history = history[findlast(==(0),history):end]
    baseline = T.public_action_candidates(observation,1).actions
    decision = T.ranked_public_actions(knowledge,observation,history,Dict{T.ConcreteAction,Int}(),1;
        programs_pending=true,program_continuations=cursors,include_program_starts=false)
    @assert all(a->any(row->row.action==a,decision.ranked),actions)
    # A cross-session syntax match alone supplies no local control qualification.
    @assert all(c->isnothing(T.current_program_step(c,decision)),cursors)
    judged = NamedTuple[]
    heldout_observations = Dict{String,T.PublicEffects}()
    T.replay_effects!(heldout_observations,[last(prefixes)])
    for c in cursors
        hits = T.program_click_bindings(first(c.program.steps),groups;cursor=c)
        length(hits)>1 && any(h->h.action==actual,hits) || continue
        offers = T.program_binding_offers(c,decision)
        offer = only(o for o in offers if o.item.action==actual)
        @assert offer.note["status"]=="experimental" && isnothing(offer.cursor)
        observed = heldout_observations[after.event["event_id"]]
        frontier = Dict{String,T.ProgramCursor}()
        T.settle_program_binding_observation!(offer.note,frontier,observation,observed,actual,NamedTuple[])
        receipt = offer.note["command_role_receipt"]
        @assert receipt.status==:command_role_observed && length(receipt.alternatives)==length(hits)
        @assert offer.note["observation_receipt"].event == observed.event_id
        T.settle_program_binding_observation!(offer.note,frontier,observation,observed,actual,NamedTuple[])
        @assert offer.note["command_role_receipt"] == receipt
        push!(judged,(definition=c.program.definition,matches=length(hits),receipt))
    end
    result = (;publication=id,worker=T.content_hash(read(worker)),sources=collect(paths),train_events=refs,
        training_guids=[first(events).observation.guid for events in trained],heldout_guid=observation.guid,
        before=before.event["event_id"],event=after.event["event_id"],actual,actions,
        added_by_restored_cursors=setdiff(actions,baseline),experimental=unique(judged),
        native_rounds=length(verified.verified),definitions=unique(p.definition for p in knowledge.programs))
    T.atomic_json(joinpath(destination,"readback.json"),result)
    return result
end

if abspath(PROGRAM_FILE) == @__FILE__
    catalog = T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    if !isempty(ARGS) && first(ARGS)=="publish"
        length(ARGS)>=7 || error("publish FIRST_COMMAND LAST_COMMAND NEW_DIRECTORY TRAIN_PUBLIC... HELDOUT_PUBLIC")
        println(T.JSON.json(publish_click_program(abspath.(ARGS[5:end]),parse(Int,ARGS[2]),parse(Int,ARGS[3]),abspath(ARGS[4]),catalog)))
    else
        length(ARGS)>=2 || error("Usage: v14_recorded_click_programs.jl POSITIVE_PREFIX_LENGTH PUBLIC_DIR...")
        limit = parse(Int,first(ARGS))
        limit>0 || error("The receipt prefix length must be positive")
        reports = [read_click_programs(abspath(p),limit,catalog) for p in ARGS[2:end]]
        println(T.JSON.json(reports))
        any(r->r.command_without_selection>0,reports) || error("No verified non-selection click Step in these original prefixes")
    end
end
