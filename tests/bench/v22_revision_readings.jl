# Excludes query checks. Compare full revision payloads over both frozen states.
# Arguments are a read-only capture directory, a new output directory, a game
# prefix and the first confirmed command number. Use the same script on both
# revisions. No query, HTTP request or action is issued.
# Optional fifth argument "dispatch" starts from the sent command and reads
# the original iteration order of the resulting observed conditions.
# "refit" replays the existing owners from the same dispatch plus one trial.
include(abspath("tests/bench/v21_program_rankings.jl"))
using Profile, SHA
const N=T.NativeActionCategory
function snapshot(root,g,i;phase="settled")
    game=only(filter(d->startswith(d,g*"-"),readdir(root)))
    pub=joinpath(root,game,game,"public")
    journal=joinpath(pub,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(i,9,"0")*"-"*phase*".json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,name))["manifest"]
    @show g i digest
    flush(stdout)
    phase=="settled" && return frozen_offer(pub,digest)
    phase=="dispatch" || error("Unexpected checkpoint phase")
    store=T.RunStore(pub)
    m=T.parse_json(String(T.read_blob(store,digest)))
    entry=T.experiment_entry(store,T.experiment_event(store,m["event"]))
    r=T.unpack_epoch_graph(store,m["graph"])["run"]
    @assert m["changes"]["phase"]==phase && !isnothing(r.ticket)
    @assert entry.event["event_id"]==m["cognitive_progress"]["completed"]==r.state.knowledge.receipt.event
    @assert entry.event["response_blob"]==m["response"] && entry.event["sequence"]==m["sequence"]==i
    session=T.read_json(joinpath(pub,"learning","session.json"))
    (;store,entry,digest,session,state=r.state)
end

# Re-inserting keys into a Julia Dict can permute entries sharing a probe
# sequence. Follow only the saved keys. No archived revisions, answers or
# expression identifiers participate in the comparison.
function observed_order(h)
    m=T.parse_json(String(T.read_blob(h.store,h.digest)))
    graph=m["graph"]
    pages=Dict{Int,Any}()
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    function row(ref,kind)
        @assert length(ref)==2 && first(ref)=="ref" && 1<=ref[2]<=graph["nodes"]
        page,slot=divrem(ref[2]-1,graph["page_size"])
        rows=get!(pages,page) do
            T.read_cognitive_page(h.store,graph["pages"][page+1];blocks)
        end
        item=rows[slot+1]
        @assert item[1]==kind
        item
    end
    function named(ref,key)
        _,names,values=row(ref,"named")
        if length(names)==2 && names[1]=="ref" && names[2] isa Integer
            symbols=row(names,"tuple")[2]
            @assert all(s->first(s)=="symbol",symbols)
            names=last.(symbols)
        end
        @assert length(unique(names))==length(names)==length(values)
        values[only(findall(==(key),names))]
    end
    state=named(named(graph["root"],"run"),"state")
    fields=row(named(state,"knowledge"),"struct")[3]
    index=findfirst(==(:observed_conditions),fieldnames(T.OnlineKnowledge))
    ordered=String[first(kv) for kv in row(fields[index],"dict")[3]]
    conditions=h.state.knowledge.observed_conditions
    @assert length(ordered)==length(conditions) && Set(ordered)==keys(conditions)
    ordered
end
function runpairs(pairs_to_check,event_id)
    syntax=T.RevisionSyntax()
    rows=T.mechanism_revisions!(syntax,pairs_to_check,(),event_id,false)
    (;rows,syntax)
end
function identify(result)
    # Compare the same ordered slots on either side of the v2 wire change.
    storage=isdefined(T,:revision_slot_table) ? T.revision_slot_table : T.pack_revision_terms
    check=storage(Dict{String,Any}("revisions"=>result.rows),result.syntax)
    rows=check["revisions"]
    out=String[]
    for row in rows
        push!(out,bytes2hex(sha256(T.JSON.json(row))))
    end
    push!(out,bytes2hex(sha256(T.JSON.json(get(check,"revision_terms",nothing)))))
    out
end
function assess(pairs_to_check,event_id,dest)
    trace=T.ExecutionTrace(T.RunStore(dest))
    m=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        @timed runpairs(pairs_to_check,event_id)
    end
    @show trace.counters
    @show m.time m.bytes m.gctime m.compile_time length(m.value.rows) length(m.value.syntax.terms)
    flush(stdout)
    m.value
end
# Only reproduce the existing-owner refit and its scheduled grammar work.
# Never import a fitted rule or verdict from the successor. New owners with
# no prior definition have no pair to revise. Reject panels whose previous
# owners require any other publication, repair or scene transition.
function refit(h,next)
    config=abspath("config/v14_public25.toml")
    a=TOML.parsefile(T.store_path(h.store,"agent.toml"))
    b=TOML.parsefile(config)
    @assert a["search"]==b["search"]
    for key in ("policy_file","engine")
        @assert basename(pop!(a["learning"],key))==basename(pop!(b["learning"],key))
    end
    @assert a["learning"]==b["learning"]
    k=h.state.knowledge
    target=next.state.knowledge
    before,after=h.entry.observation,next.entry.observation
    @assert T.trial_domain(before)==T.trial_domain(after)
    sample=last(target.trials)
    @assert sample.sample.before_id==h.entry.event["event_id"] && sample.sample.event_id==next.entry.event["event_id"]
    @assert sample.sample.before==last(before.frames) && sample.sample.after==last(after.frames)
    @assert sample.action==after.action
    trial=T.PublicTrial(sample.sample,sample.action,sample.effects)
    limits=T.mechanism_limits(T.load_run_config(config))
    work=get(a["search"],"synthesis_work_per_receipt",8)
    selected=k.numeric_rotation[1:work]
    history=copy(k.observed_conditions)
    reader=T.trial_component_reader()
    previous=T.update_trial_archive!(k,trial,before,after,limits,();
        frozen=false,new_scene=false,frame_components=reader)
    feedback=(feedback=nothing,producer=nothing,event=trial.sample.event_id)
    T.revise_observed_conditions!(k,nothing,nothing,feedback,limits;frame_components=reader)
    T.continue_numeric_construction!(k,work,h.state.visual)
    @assert k.numeric_rotation[end-work+1:end]==selected==target.numeric_rotation[end-work+1:end]
    @assert T.active_id.(k.active)==T.active_id.(target.active)
    @assert keys(history)==keys(k.observed_conditions)
    @assert all(T.active_id(m)==T.active_id(target.observed_conditions[key]) for (key,m) in k.observed_conditions)
    @show selected length(k.active) length(history) length(target.observed_conditions)
    (;k,previous,history)
end

function replay(root,out,g,c,phase)
    h=snapshot(root,g,c;phase=(phase=="refit" ? "dispatch" : phase))
    old=h.state.knowledge
    next=snapshot(root,g,c+1)
    @assert next.entry.event["before_ref"]==h.entry.event["event_id"]
    event_id=next.entry.event["event_id"]
    panel=if phase=="refit"
        T.with_session_learning(h.session,false) do
            refit(h,next)
        end
    else
        (;k=next.state.knowledge,previous=Dict(m.rule.id=>m for m in old.active),history=old.observed_conditions)
    end
    (;k,previous,history)=panel
    order=phase=="settled" ? keys(k.observed_conditions) : observed_order(next)
    pairs_to_check=collect(Iterators.flatten((((get(previous,m.rule.id,nothing),m) for m in k.active),
        ((get(history,r,nothing),k.observed_conditions[r]) for r in order if haskey(k.observed_conditions,r)))))
    @show length(k.active) length(k.observed_conditions) length(pairs_to_check)
    @show sum(length(e.numeric.order) for (prior,m) in pairs_to_check for e in m.rule.effects if !isnothing(e.numeric);init=0)
    flush(stdout)
    T.with_session_learning(h.session,false) do
        ref=nothing
        for pass in 1:5
            GC.gc()
            if pass==2
                Profile.clear()
                @profile result=assess(pairs_to_check,event_id,out)
                for format in (:tree,:flat)
                    open(joinpath(out,string(format)*".txt"),"w") do io
                        Profile.print(IOContext(io,:displaysize=>(5000,255));format,maxdepth=80,mincount=4,recur=(format==:flat ? :off : :flat))
                    end
                end
            else
                result=assess(pairs_to_check,event_id,out)
            end
            current=identify(result)
            isnothing(ref) && (ref=current)
            @assert (phase!="settled" || length(current)>1) && current==ref
            if pass==1 && phase!="settled"
                wire=T.pack_revision_terms(Dict("revisions"=>result.rows),result.syntax)
                write(joinpath(out,"c"*string(c+1)*".json"),T.JSON.json(wire))
            end
        end
        write(joinpath(out,"proof.json"),T.JSON.json(ref))
        @show :verified length(ref)
    end
end
function main()
    length(ARGS) in (4,5) || error("Expected captures, output, game, command, [dispatch|refit]")
    root,out,g,i=ARGS[1:4]
    phase=get(ARGS,5,"settled")
    isfile(joinpath(out,"proof.json")) && error("Existing comparison")
    mkpath(out)
    Profile.init(n=10^7,delay=0.002)
    replay(root,out,g,parse(Int,i),phase)
end
N.with_backend(main,N.contract())
