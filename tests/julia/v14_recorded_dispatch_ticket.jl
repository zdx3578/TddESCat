# Replay one real, interrupted dispatch under both settlement-ticket representations.
include("v14_recorded_click_programs.jl")
include("recorded_cognitive_graph.jl")

function source_digest(directory)
    rows = [(relpath(joinpath(base,name),directory),T.content_hash(read(joinpath(base,name))))
            for (base,_,names) in walkdir(directory) for name in names]
    return T.content_hash(T.JSON.json(sort!(rows)))
end

function copy_public_prefix(source,destination,entries)
    mkdir(destination)
    # Blob names are content addresses. Only the original watermark chooses which
    # blobs can be read. Never import a derived index or a decision from the future.
    cp(joinpath(source,"blobs"),joinpath(destination,"blobs"))
    mkpath(joinpath(destination,"learning"))
    cp(joinpath(source,"learning","session.json"),joinpath(destination,"learning","session.json"))
    for directory in ("commands","decisions","predictions","events")
        mkdir(joinpath(destination,directory))
    end
    for seq in 1:last(entries).event["sequence"], directory in ("commands","decisions","predictions")
        name = T.command_id(seq)*".json"
        src = joinpath(source,directory,name)
        isfile(src) && cp(src,joinpath(destination,directory,name))
    end
    for entry in entries
        name = entry.event["event_id"]*".json"
        cp(joinpath(source,"events",name),joinpath(destination,"events",name))
    end
    return T.RunStore(destination)
end

function reject_edited_decision(store,entries,config,frozen,command,original_head)
    path=T.store_path(store,"decisions",command*".json")
    bytes=read(path)
    altered=[bytes;UInt8(' ')]
    T.atomic_write(path,altered)
    try
        @assert T.read_json(path)==T.parse_json(String(copy(bytes)))
        try
            T.recover_cognitive_watermarks!(store,entries,config;frozen)
        catch e
            occursin("Public decision differs from its frozen cognitive ticket",sprint(showerror,e)) || rethrow()
            @assert !isfile(T.store_path(store,"checks",command*".json"))
            @assert T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]==original_head
            return T.content_hash(altered)
        end
        error("Changed decision bytes were accepted")
    finally
        T.atomic_write(path,bytes)
    end
end

function restore_ticket_at(source,historical,origin,entries,config,out;compact)
    build = origin["build"]
    source_before_slot_evidence = :slot_evidence in fieldnames(T.TransitionCandidate) &&
        build["julia_sources"]=="be4c764185b9671439531c020c5dc3f548b4c3d3f6e038600c741a9778cc72cb"
    archived = source_before_slot_evidence ? import_recorded_slot_graph(historical,entries;build) :
        T.recover_cognition(historical,entries;build)
    old = archived.owners["run"]
    before,last_event = entries[end-1].event,entries[end].event
    only(archived.remaining).event == last_event && old.ticket.before == before["event_id"] ||
        error("The historical dispatch is not the single confirmed tail")
    original = old.ticket
    original.kind==:action && hasproperty(original,:prediction) && !hasproperty(original,:decision_sha256) ||
        error("Expected an actual legacy dispatch ticket")
    command = last_event["command_ref"]
    bytes = read(joinpath(source,"decisions",command*".json"))
    T.parse_json(T.JSON.json(original.decision_record)) == T.parse_json(String(copy(bytes))) ||
        error("Archived ticket and original decision differ")
    retained = T.receipt_dispatch_inputs(original.decision_record,bytes,original.before,
                                         original.prediction,original.arbitration.choice)
    @assert retained.decision_sha256 == T.content_hash(bytes)
    @assert retained.decision_record["action"] == last_event["action"]
    @assert length(retained.decision_record) < length(original.decision_record)
    ticket = if compact
        merge(Base.structdiff(original,(;prediction=nothing)),
              (;item=T.receipt_action_item(original.item),
                retained.decision_record,retained.decision_sha256,retained.read_events,
                arbitration=merge(original.arbitration,(;retained.choice))))
    else
        original
    end
    store = copy_public_prefix(source,out,entries)
    check = T.store_path(store,"checks",command*".json")
    frozen = T.read_json(joinpath(source,"learning","session.json"))["frozen"]
    build = T.cognitive_build(store,config)
    @assert T.parse_json(T.JSON.json(build)) != origin["build"]
    return T.with_run(out) do working
        # An explicitly derived, local recovery checkpoint has its own build ID.
        # The historical supervisor's manifest and its original bytes stay intact.
        original_head = T.checkpoint_cognition!(working,before,(;run=merge(old,(;ticket))),build;
                                               response_refs=origin["response_refs"])
        corrupt_hash = compact ? reject_edited_decision(working,entries,config,frozen,command,original_head) : nothing
        restored=T.recover_cognitive_watermarks!(working,entries,config;frozen)
        @assert restored.report.reprocessed==[last_event["event_id"]] && isnothing(restored.ticket)
        data=T.read_json(check)
        original_check=T.read_json(joinpath(source,"checks",command*".json"))
        fields=("event_ref","action","read_events","question_settlement","effect_query_checks","coverage")
        @assert data["event_ref"]==last_event["event_id"] && data["action"]==last_event["action"]
        @assert data["read_events"]==original_check["read_events"]==retained.read_events
        @assert restored.report.pending_questions==sort(original_check["question_settlement"]["after"])
        checked=T.content_hash(read(check))
        again=T.recover_cognitive_watermarks!(working,entries,config;frozen)
        @assert isempty(again.report.reprocessed) && again.report.watermark==restored.report.watermark
        @assert again.report.pending_questions==restored.report.pending_questions && T.content_hash(read(check))==checked
        @assert again.report.ordinary_actions==restored.report.ordinary_actions &&
                again.report.relation_events==restored.report.relation_events
        return (;comparison=Dict(k=>data[k] for k in fields),original_head,compact,corrupt_hash,
                original_fields=length(original.decision_record),retained_fields=length(ticket.decision_record),
                decision_sha256=T.content_hash(bytes),checked_queries=length(data["effect_query_checks"]),
                read_events=data["read_events"],restore=restored.report,second=again.report,build,
                migration=get(archived,:migration,nothing))
    end
end

function original_interruption(source)
    evidence=T.read_json(joinpath(dirname(source),"grade","interruption.json"))
    target=T.read_json(joinpath(source,"events",evidence["watermark"]*".json"))
    repo=normpath(joinpath(@__DIR__,"../.."))
    game,entries=confirmed_prefix(source,typemax(Int),T.read_json(joinpath(repo,"config","official-public25-sources.json"));
                                  through_sequence=target["sequence"])
    @assert last(entries).event == target && target["before_ref"] == evidence["cognitive_event"]
    return (;target,game,entries,digest=evidence["cognitive_manifest"])
end

function verify_dispatch_ticket(source,destination)
    original_digest=source_digest(source)
    (;game,entries,digest,target)=original_interruption(source)
    mkdir(destination)
    historical=copy_public_prefix(source,joinpath(destination,"archive-prefix"),entries)
    origin=T.parse_json(String(T.read_blob(historical,digest)))
    @assert origin["event"]==target["before_ref"] && origin["changes"]["phase"]=="dispatch"
    T.atomic_json(T.store_path(historical,"learning","cognitive-current.json"),(;manifest=digest))
    cfg=T.load_run_config(joinpath(source,"agent.toml"))
    old=restore_ticket_at(source,historical,origin,entries,cfg,joinpath(destination,"legacy");compact=false)
    new=restore_ticket_at(source,historical,origin,entries,cfg,joinpath(destination,"compact");compact=true)
    @assert new.comparison==old.comparison && new.restore==old.restore && new.second==old.second
    @assert original_digest==source_digest(source)
    report=(;game,source,original_digest,original_dispatch=digest,original_build=origin["build"],
            watermark=target["event_id"],legacy=Base.structdiff(old,(;comparison=nothing)),
            compact=Base.structdiff(new,(;comparison=nothing)))
    T.atomic_json(joinpath(destination,"ticket-verification.json"),report)
    println(T.JSON.json((;game,watermark=report.watermark,old.decision_sha256,new.corrupt_hash,
                         new.checked_queries,pending=length(new.restore.pending_questions),new.retained_fields,
                         old.original_fields,original_dispatch=digest,original_digest)))
end

"""Run with the Julia sources of the immutable native build that wrote the compact ticket."""
function verify_live_compact(source,destination)
    original_digest=source_digest(source)
    (;game,entries,digest,target)=original_interruption(source)
    store=copy_public_prefix(source,destination,entries)
    cp(joinpath(source,"supervision.json"),T.store_path(store,"supervision.json"))
    T.atomic_json(T.store_path(store,"learning","cognitive-current.json"),(;manifest=digest))
    config=T.load_run_config(joinpath(source,"agent.toml"))
    frozen=T.read_json(joinpath(source,"learning","session.json"))["frozen"]
    command=target["command_ref"]
    report=T.with_run(destination) do working
        archived=T.recover_cognition(working,entries;build=T.cognitive_build(working,config))
        ticket=archived.owners["run"].ticket
        @assert only(archived.remaining).event==target && ticket.before==target["before_ref"]
        @assert !hasproperty(ticket,:prediction) && hasproperty(ticket,:decision_sha256)
        original=read(joinpath(source,"decisions",command*".json"))
        public_decision=T.parse_json(String(copy(original)))
        @assert ticket.decision_sha256==T.content_hash(original) && ticket.decision_record["action"]==target["action"]
        fields=T.parse_json(T.JSON.json(ticket.decision_record))
        @assert length(fields)<length(public_decision) && all(public_decision[k]==v for (k,v) in fields)
        corrupt_hash=reject_edited_decision(working,entries,config,frozen,command,digest)
        restored=T.recover_cognitive_watermarks!(working,entries,config;frozen)
        checked=T.read_json(T.store_path(working,"checks",command*".json"))
        reference=T.read_json(joinpath(source,"checks",command*".json"))
        keys_checked=("event_ref","action","read_events","question_settlement","effect_query_checks")
        @assert all(checked[k]==reference[k] for k in keys_checked)
        @assert checked["read_events"]==ticket.read_events && restored.report.reprocessed==[target["event_id"]]
        @assert restored.report.pending_questions==sort(reference["question_settlement"]["after"])
        again=T.recover_cognitive_watermarks!(working,entries,config;frozen)
        @assert isempty(again.report.reprocessed) && again.report.pending_questions==restored.report.pending_questions
        return (;game,source,original_digest,original_dispatch=digest,build=restored.build,
                watermark=target["event_id"],decision_sha256=ticket.decision_sha256,corrupt_hash,
                original_fields=length(public_decision),retained_fields=length(fields),
                checked_queries=length(checked["effect_query_checks"]),restore=restored.report,second=again.report)
    end
    @assert original_digest==source_digest(source)
    T.atomic_json(joinpath(destination,"live-compact-verification.json"),report)
    println(T.JSON.json((;game,report.watermark,report.decision_sha256,report.corrupt_hash,report.original_fields,
                         report.retained_fields,report.checked_queries,pending=length(report.restore.pending_questions))))
end

if abspath(PROGRAM_FILE)==@__FILE__
    if length(ARGS)==3 && first(ARGS)=="--native-compact"
        verify_live_compact(abspath(ARGS[2]),abspath(ARGS[3]))
    else
        length(ARGS)==2 || error("[--native-compact] ORIGINAL_RESUMED_PUBLIC NEW_SCRATCH_DIRECTORY")
        verify_dispatch_ticket(abspath(ARGS[1]),abspath(ARGS[2]))
    end
end
