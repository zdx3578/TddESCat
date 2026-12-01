# Measure copy-on-write commits across original public observations and their actual relation updates.
include("v14_recorded_click_programs.jl")

function measured_epochs(public,directory,limit)
    repo = normpath(joinpath(@__DIR__,"../.."))
    game,entries = confirmed_prefix(public,limit,T.read_json(joinpath(repo,"config/official-public25-sources.json")))
    mkdir(directory)
    store,epoch = T.RunStore(directory),T.CognitiveEpoch()
    full_store=T.RunStore(joinpath(directory,"full-owner-reference"))
    build = (;julia=string(VERSION),code=T.content_hash(read(joinpath(repo,"julia/TddESCat/src/CognitiveStore.jl"))))
    agenda,history = T.RelationAgenda(),Any[]
    results = []
    prior = nothing
    for (index,entry) in enumerate(entries)
        if index>1 && entry.observation.action["id"]!=0
            before=entries[index-1]
            T.observe_relations!(agenda,before,entry,T.observed_effects(before,entry),nothing,NamedTuple[],nothing)
        end
        push!(history,entry)
        T.atomic_json(T.store_path(store,"events",entry.event["event_id"]*".json"),entry.event)
        state = (;history,agenda,latest=entry)
        owners = (;run=(;state,jobs=(),ticket=nothing))
        timed = @timed T.checkpoint_cognition!(store,entry.event,owners,build;epoch)
        parts=copy(epoch.metrics)
        disk = @timed T.recover_cognition(store,entries[1:index];build)
        restored = disk.value.owners["run"].state
        @assert disk.value.manifest["parent"] == prior && restored.latest.observation === last(restored.history).observation
        @assert restored.latest.observation.frames === last(restored.history).observation.frames
        @assert T.relation_ref.(restored.agenda.samples) == T.relation_ref.(agenda.samples)
        @assert all(r.observation.frames==s.observation.frames for (r,s) in zip(restored.history,history))
        reference=Dict{String,Int}()
        full=@timed begin
            wire=T.cognitive_duration(()->T.pack_cognition(owners.run;store=full_store),reference,"walk_and_evidence_refs_ns")
            bytes=T.cognitive_duration(()->codeunits(T.JSON.json(wire)),reference,"encode_nodes_ns")
            T.write_cognitive_owner(full_store,bytes;metrics=reference)
        end
        old=@timed T.unpack_cognition(T.parse_json(String(T.read_cognitive_owner(full_store,T.parse_json(T.JSON.json(full.value)))));store=full_store)
        @assert T.relation_ref.(old.value.state.agenda.samples)==T.relation_ref.(restored.agenda.samples)
        prior = timed.value
        repeat = @timed T.checkpoint_cognition!(store,entry.event,owners,build;epoch)
        frozen = T.parse_json(String(T.read_blob(store,repeat.value)))
        @assert isempty(frozen["changes"]["changed_pages"]) && frozen["graph"] == disk.value.manifest["graph"]
        prior = repeat.value
        push!(results,(;event=entry.event["event_id"],incremental=disk.value.manifest["changes"],
            unchanged=frozen["changes"],save_seconds=timed.time,recovery_seconds=disk.time,
            unchanged_seconds=repeat.time,save_allocations_bytes=timed.bytes,restore_allocations_bytes=disk.bytes,
            saving_stages=parts,unchanged_stages=copy(epoch.metrics),
            full_owner_reference=(pack_write_seconds=full.time,restore_seconds=old.time,stages=reference)))
    end
    @assert any(r->r.incremental["reused_pages"]>0,results) && any(r->r.unchanged["sealed"]>0,results)
    state=(;history,agenda,latest=last(history))
    owners=(;run=(;state,jobs=(),ticket=nothing))
    final_event=last(entries).event
    concurrent=T.checkpoint_cognition!(store,final_event,owners,build;epoch=T.CognitiveEpoch())
    decoded=@timed T.recover_cognition(store,entries;build,reuse_epoch=true)
    resumed=decoded.value
    resumed_state=resumed.owners["run"].state
    resumed_write=@timed T.checkpoint_cognition!(store,final_event,(;run=resumed.owners["run"]),build;epoch=resumed.epoch)
    successor=T.recover_cognition(store,entries;build)
    @assert successor.manifest["parent"]==concurrent && successor.digest==resumed_write.value
    duplicate=successor.owners["run"].state
    @assert duplicate.latest.observation === last(duplicate.history).observation
    @assert duplicate.latest.observation.frames === last(duplicate.history).observation.frames
    @assert T.relation_ref.(duplicate.agenda.samples)==T.relation_ref.(resumed_state.agenda.samples)==T.relation_ref.(agenda.samples)
    @assert all(r.observation.frames==s.observation.frames for (r,s) in zip(duplicate.history,history))
    previous=resumed.manifest["graph"]["pages"]
    verified=successor.manifest["graph"]["pages"]
    reused=count(i->previous[i]==verified[i],1:min(length(previous),length(verified)))
    @assert reused>=successor.manifest["changes"]["reused_pages"]>0
    cold=(;reused,original_pages=length(previous),changes=successor.manifest["changes"],
        read_seconds=decoded.time,write_seconds=resumed_write.time,write_stages=resumed.epoch.metrics)
    denied=false
    try
        T.checkpoint_cognition!(store,final_event,owners,build;epoch)
    catch err
        occursin("epoch parent changed",sprint(showerror,err)) || rethrow()
        denied=true
    end
    @assert denied && T.recover_cognition(store,entries;build).digest==resumed_write.value
    T.atomic_json(joinpath(directory,"cognitive-epoch-verification.json"),(;game,public,build,results,cold,stale_writer_denied=denied))
end

if abspath(PROGRAM_FILE) == @__FILE__
    length(ARGS)==3 || error("ORIGINAL_PUBLIC NEW_DIRECTORY PREFIX_LENGTH")
    measured_epochs(abspath(ARGS[1]),abspath(ARGS[2]),parse(Int,ARGS[3]))
end
