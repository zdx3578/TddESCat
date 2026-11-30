# Replay a verified program publication against its recorded original SDK sources.
include("v14_recorded_click_programs.jl")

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
        parts=T.color_components(last(before.observation.frames))
        expected=Set(parts.groups[parts.owner[y+1,x+1]])
        @assert expected==Set(chosen.support)
        prepared=(contract=chosen.contract,point=(x,y),parameter=chosen.parameter,
            support=T.semantic_hash(chosen.support),alternatives=[(h.action["x"],h.action["y"]) for h in hits])
        @assert isempty(c.substitution) && isempty(d.substitution)
        check=T.program_command_observation(prepared,before.observation,observed[after.event["event_id"]])
        @assert check.status==:command_role_observed
        push!(result,(;program.definition,parameter=p.command,alternatives=length(hits),check))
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
