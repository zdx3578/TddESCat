# Replay a verified program publication against its recorded original SDK sources.
include("v14_recorded_click_programs.jl")

# Read the observed component directly from the public frame in a separate traversal.
function recorded_click_support(frame,x,y)
    color=frame[y+1,x+1]
    seen=Set([(x,y)])
    waiting=[(x,y)]
    while !isempty(waiting)
        i,j=pop!(waiting)
        for (u,v) in ((i-1,j),(i+1,j),(i,j-1),(i,j+1))
            checkbounds(Bool,frame,v+1,u+1) && frame[v+1,u+1]==color || continue
            (u,v) in seen && continue
            push!(seen,(u,v))
            push!(waiting,(u,v))
        end
    end
    return Set((u,v,color) for (u,v) in seen)
end

function audit_command_role_offer(cursor,decision,before,after,observed,other_session,hits,store,revisit,misplaced)
    action=after.observation.action
    decision=merge(decision,(program_binding_history=(;store,cutoff=after.event["sequence"]),))
    offers=T.program_binding_offers(cursor,decision)
    @assert length(offers)==length(hits) && all(o->o.note["status"]=="experimental",offers)
    @assert Set(T.action_key(o.item.action) for o in offers)==Set(T.action_key(h.action) for h in hits)
    offer=only(o for o in offers if o.item.action==action)
    note=offer.note
    @assert note["publication"]==cursor.program.publication && note["program"]==cursor.program.definition
    @assert isnothing(offer.cursor) && isempty(note["definitions"])
    @assert note["command_role_query"].parameter==cursor.program.parameters[cursor.next_step].command
    @assert before.observation.guid==after.observation.guid && before.observation.guid!=other_session.guid
    @assert observed.before_id==before.event["event_id"] && observed.event_id==after.event["event_id"]

    # Service just the offer for the observed request. Other legal bindings are
    # retained above without inventing results for their unissued commands.
    service=T.ServiceRound()
    arbitration=T.task_arbitration(offer.item,nothing,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,goal_offers=[offer],service)
    @assert arbitration.choice.action==action && arbitration.goal_offer===offer
    candidate=only(p for p in arbitration.candidates if p.source==:public_goal)
    @assert candidate.reason=="observe_program_binding" && !candidate.control && candidate.contrast
    @assert isempty(T.adopted_control_proofs(arbitration.choice,offer.item,observed.before_id,note,nothing))
    contracts=T.freeze_question_contracts(arbitration,offer.item,observed.before_id,NamedTuple[],nothing)
    contract=only(c for c in contracts if c.source==:public_goal)
    @assert contract.question==candidate.question && isempty(contract.queries)
    @assert contract.before_ref==before.event["event_id"] && contract.action==after.event["action"]
    scope=note["command_role_query"].scope

    frontier=Dict{String,T.ProgramCursor}()
    wrong=copy(note)
    T.settle_program_binding_observation!(wrong,frontier,other_session,observed,action,NamedTuple[];store)
    @assert wrong["command_role_receipt"].status==:unknown
    @assert isnothing(T.program_role_receipt(store,scope))
    @assert T.question_result(contract,Dict(),(goal=wrong["public_goal_feedback"],);
        event=observed.event_id)[1]==:pending
    T.settle_program_binding_observation!(note,frontier,before.observation,observed,action,NamedTuple[];store)
    checked=note["public_goal_feedback"]
    @assert checked.query_status==:command_role_observed && checked.window==:before_dispatch
    @assert note["status"]=="experimental" && isempty(frontier) &&
        isempty(cursor.receipts) && isempty(cursor.substitution) && cursor.next_step==1
    @assert T.question_result(contract,Dict(),(goal=checked,);event=observed.before_id)[1]==:pending
    @assert T.question_result(contract,Dict(),(goal=merge(checked,(query_status=:preparation_observed,)),);
        event=observed.event_id)[1]==:pending
    service_ticket=merge(arbitration,(;contracts))
    # Confirm the observation dismisses its own obligation and a replay cannot
    # consume the outcome a second time.
    service.pending[contract.question]=(;status=:pending)
    settled=T.settle_service!(service,service_ticket,after.event;observations=(goal=checked,))
    answer=only(q for q in settled.questions if q.question==contract.question)
    @assert answer.status==:resolved && answer.reason==:command_role_observed
    @assert contract.question ∉ settled.after
    @assert isempty(T.settle_service!(service,service_ticket,after.event;observations=(goal=checked,)).questions)
    proof=T.program_role_receipt(store,scope)
    @assert proof["response"]==after.event["response_blob"] && proof["event"]==after.event["event_id"]
    @assert (proof["binding"]["publication"],proof["binding"]["definition"],proof["binding"]["step"])==
        (cursor.program.publication,cursor.program.definition,cursor.next_step)
    # The receipt is unavailable at the earlier cutoff even once saved.
    @assert length(T.program_binding_offers(cursor,decision))==length(offers)
    revisit_check=if !isnothing(revisit)
        @assert revisit.entry.observation.guid==before.observation.guid
        @assert last(revisit.entry.observation.frames)==last(before.observation.frames)
        returned=merge(revisit.decision,(program_binding_history=(;store,cutoff=revisit.entry.event["sequence"]+1),))
        open=T.program_binding_offers(cursor,returned)
        @assert Set(T.action_key(o.item.action) for o in open)==
            setdiff(Set(T.action_key(o.item.action) for o in offers),[T.action_key(action)])
        (;event=revisit.entry.event["event_id"],offers=length(open))
    end
    path=T.program_role_receipt_path(store,scope)
    other_binding=merge(proof["binding"],Dict("step"=>cursor.next_step+1))
    T.atomic_json(path,merge(proof,Dict("binding"=>other_binding)))
    @assert isnothing(T.program_role_receipt(store,scope))
    misplaced_check=if !isnothing(misplaced)
        row=misplaced.entry.event
        @assert row["action"]==action && row["before_ref"]!=before.event["event_id"]
        T.atomic_json(path,merge(proof,Dict("before"=>row["before_ref"],"event"=>row["event_id"],
            "action"=>row["action"],"sequence"=>row["sequence"],"response"=>row["response_blob"])))
        @assert isnothing(T.program_role_receipt(store,scope))
        @assert misplaced.revisit.event["sequence"]>row["sequence"]
        @assert T.program_command_scene(misplaced.revisit.observation)==T.program_command_scene(before.observation)
        reopened=merge(decision,(public_observation=misplaced.revisit.observation,
            program_binding_history=(;store,cutoff=misplaced.revisit.event["sequence"]+1)))
        @assert length(T.program_binding_offers(cursor,reopened))==length(offers)
        (;before=row["before_ref"],event=row["event_id"],revisit=misplaced.revisit.event["event_id"])
    end
    T.atomic_json(path,proof)
    return (;status=note["status"],offers=length(offers),publication=note["publication"],
        before=contract.before_ref,event=after.event["event_id"],response=after.event["response_blob"],
        question=contract.question,service=answer.reason,window=checked.window,control=candidate.control,
        reuse_scope=scope,revisit=revisit_check,misplaced=misplaced_check)
end

function audit_program_scope(directory;store=nothing)
    report=T.read_json(joinpath(directory,"readback.json"))
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    public=report["sources"]
    wanted=Set(report["train_events"])
    finish=maximum(parse(Int,last(split(id,"-c"))) for id in wanted)
    prefixes=[last(confirmed_prefix(path,finish,catalog;through_sequence=finish)) for path in public]
    spans=map(prefixes[1:end-1]) do entries
        selected=findall(e->e.event["event_id"] in wanted,entries)
        !isempty(selected) && selected==collect(first(selected):last(selected)) || error("Noncontiguous program source")
        entries[first(selected)-1:last(selected)]
    end
    training=Dict{String,T.PublicEffects}()
    T.replay_effects!(training,prefixes[1:end-1])
    corpus=T.compile_sequence_corpus(spans;observations=training)
    library=T.read_published_stitch(joinpath(directory,"publication");publication=report["publication"])
    programs=T.read_program_macros(library,corpus)
    @assert !isempty(programs)
    if !isnothing(store)
        # Republish both independently frozen, original search results against
        # the current library. These read-only links retain the acquisition bytes.
        job=T.store_path(store,"learning","job-"*library.publication)
        mkpath(job)
        for key in ("input","output")
            symlink(abspath(joinpath(directory,key)),joinpath(job,key))
        end
        checked=T.read_stitch_rounds(abspath(joinpath(directory,"input")),abspath(joinpath(directory,"output")))
        capture=T.OperationReceipts((;store,before_ref=report["before"]),ReentrantLock(),Dict(),Set())
        Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            id=T.publish_stitch!(T.store_path(store,"publication"),checked;
                current_evidence=checked.manifest["evidence_snapshot_id"],
                validate_consumer=released->!isempty(T.read_program_macros(released,corpus)))
            @assert !isnothing(id)
        end
    end
    @assert all(s->haskey(s,"interface_observation") && s["event_ref"] in wanted,Iterators.flatten(p.steps for p in programs))
    key=report["before"]
    hold=last(prefixes)
    i=only(findall(e->e.event["event_id"]==key,hold))
    before,after=hold[i],hold[i+1]
    @assert isempty(intersect(wanted,[before.event["event_id"],after.event["event_id"]]))
    roles=T.public_components(last(before.observation.frames))
    actual=after.observation.action
    observed=Dict{String,T.PublicEffects}()
    T.replay_effects!(observed,[hold])
    knowledge=T.OnlineKnowledge()
    append!(knowledge.programs,programs)
    history=[row.observation.action["id"] for row in hold[1:i]]
    decision=Base.invokelatest(T.ranked_public_actions,knowledge,before.observation,history,
        Dict{T.ConcreteAction,Int}(),1;programs_pending=true)
    extended=last(confirmed_prefix(last(public),typemax(Int),catalog;through_sequence=finish+124))
    by_event=Dict(row.event["event_id"]=>row for row in extended)
    scene=T.program_command_scene(before.observation)
    repeated=findfirst(extended) do row
        row.event["sequence"]>after.event["sequence"] && T.program_command_scene(row.observation)==scene
    end
    revisit=if !isnothing(repeated)
        entry=extended[repeated]
        recent=[row.observation.action["id"] for row in extended[1:repeated]]
        ranked=Base.invokelatest(T.ranked_public_actions,knowledge,entry.observation,recent,
            Dict{T.ConcreteAction,Int}(),1;programs_pending=true)
        (;entry,decision=ranked)
    end
    misplaced_index=findfirst(extended) do row
        row.event["sequence"]>after.event["sequence"] && row.observation.action==actual &&
            last(by_event[row.event["before_ref"]].observation.frames)!=last(before.observation.frames)
    end
    misplaced=if !isnothing(misplaced_index)
        again=findfirst(row->row.event["sequence"]>extended[misplaced_index].event["sequence"] &&
            T.program_command_scene(row.observation)==scene,extended)
        isnothing(again) ? nothing : (;entry=extended[misplaced_index],revisit=extended[again])
    end
    if key=="e-ab5533ea0952f256-c000000002"
        @assert !isnothing(misplaced) && misplaced.entry.event["sequence"]==69 &&
            misplaced.revisit.event["sequence"]==126
    end
    result=NamedTuple[]
    for program in programs
        p=program.parameters[1]
        isnothing(p.command) && continue
        c=T.ProgramCursor(program,1,Any[])
        d=T.ProgramCursor(program,1,Any[])
        @assert c.substitution!==d.substitution
        hits=T.program_click_bindings(first(program.steps),roles;cursor=c)
        hit=findfirst(h->h.action==actual,hits)
        isnothing(hit) && continue
        chosen=hits[hit]
        @assert chosen.parameter==p.command
        x,y=actual["x"],actual["y"]
        expected=recorded_click_support(last(before.observation.frames),x,y)
        @assert expected==Set(chosen.support)
        prepared=(contract=chosen.contract,point=(x,y),parameter=chosen.parameter,
            support=T.semantic_hash(chosen.support),alternatives=[(h.action["x"],h.action["y"]) for h in hits])
        @assert isempty(c.substitution) && isempty(d.substitution)
        check=T.program_command_observation(prepared,before.observation,observed[after.event["event_id"]])
        @assert check.status==:command_role_observed
        @assert isnothing(T.current_program_step(c,decision))
        offered=mktempdir() do path
            # Link the immutable original receipts, leaving only the derived
            # reusable observation in the temporary store.
            for name in ("events","commands","blobs")
                symlink(joinpath(last(public),name),joinpath(path,name))
            end
            Base.invokelatest(audit_command_role_offer,c,decision,before,after,observed[after.event["event_id"]],
                first(first(spans)).observation,hits,T.RunStore(path),revisit,misplaced)
        end
        push!(result,(;program.definition,parameter=p.command,alternatives=length(hits),check,offered))
    end
    # Check source counts and adjacency independently, directly on pre-action pixels.
    source=first(spans)[1];raw=last(source.observation.frames)
    regions=T.color_components(raw); names=T.semantic_hash.(T.shape_template.(regions.groups))
    counts=Dict(n=>count(==(n),names) for n in unique(names))
    edges=Set{Tuple{String,String}}()
    for x in axes(raw,2),y in axes(raw,1),(dx,dy) in ((1,0),(0,1))
        xx,yy=x+dx,y+dy
        checkbounds(Bool,raw,yy,xx) || continue
        a,b=regions.owner[y,x],regions.owner[yy,xx]
        a!=b && push!(edges,minmax(names[a],names[b]))
    end
    contract=T.program_interface_snapshot(raw;previous_action=source.observation.action["id"])
    @assert contract["counts"]==counts && Set(contract["adjacent"])==edges
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(programs))))
    @assert [p.parameters for p in programs]==[p.parameters for p in restored]
    return (;publication=library.publication,sources=public,programs=length(programs),train_events=sort!(collect(wanted)),
        heldout_before=key,heldout_event=after.event["event_id"],command_bindings=result,
        observed_counts=length(counts),adjacency_pairs=length(edges),
        numeric_parameter_heldout=any(!isnothing(t.variable) for p in programs for step in p.parameters for port in step.ports for t in port) ?
            "requires_a_qualified_heldout_effect_and_receipt" : "no_numeric_parameter_in_this_publication")
end

length(ARGS)>0 || error("Supply original public program publication directories")
position=findfirst(==("--publish-to"),ARGS)
store = if !isnothing(position)
    position==1 && length(ARGS)>=4 || error("Use --publish-to FRESH_DIR followed by original publication directories")
    dest=abspath(ARGS[2]);(isdir(dest) && !isempty(readdir(dest))) && error("Fresh output directory required")
    mkpath(dest)
    T.RunStore(dest)
end
for path in (isnothing(position) ? ARGS : ARGS[3:end])
    row=audit_program_scope(path;store)
    println(T.JSON.json(row));flush(stdout)
    isempty(row.command_bindings) && exit(2)
end
