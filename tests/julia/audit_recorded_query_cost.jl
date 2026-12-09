# Compare both implementations on the original persisted dispatch and public
# SDK response. Only the state used to build the chosen action's declarations
# is opened from the receipt-bound graph. No transport or game is started.
include("v14_recorded_click_programs.jl")
const QUERY_BASELINE="96ea165797596271b71ae03de2ae0eada3d5ceea"
const query_reference_sources=Ref("")
const RANK_BASELINE="fbff8c92e320a8fb5ee872a9b83219fefcf98e98"

function load_query_reference()
    root=normpath(joinpath(@__DIR__,"../.."))
    src=read(`git -C $root show $(QUERY_BASELINE*":julia/TddESCat/src/OnlineSession.jl")`,String)
    tree=QUERY_BASELINE*":julia/TddESCat/src"
    files=sort!(filter(f->endswith(f,".jl"),readlines(`git -C $root ls-tree --full-tree --name-only $tree`)))
    hashes=[T.content_hash(read(`git -C $root show $(tree*"/"*f)`)) for f in files]
    query_reference_sources[]=T.content_hash(T.JSON.json(hashes))
    for (name,ending) in (("frozen_query_ref","predicate_meaning("),("frozen_effect_queries","function freeze_effect_values!"),
                          ("query_disagreement","function settle_effect_queries!"))
        from=first(findfirst("function "*name*"(",src))
        stop=first(findnext(ending,src,from))
        code=src[from:prevind(src,stop)]
        code=replace(code, "frozen_query_ref("=>"reference_frozen_query_ref(",
            "frozen_effect_queries("=>"reference_frozen_effect_queries(", "query_disagreement("=>"reference_query_disagreement(")
        expression,_=Meta.parse(code,1)
        Core.eval(T,expression)
    end
end

function load_ranking_reference()
    root=normpath(joinpath(@__DIR__,"../.."))
    sources=(
        "Measurement.jl"=>(:numeric_images,),
        "JointMechanisms.jl"=>(:result_model,:evaluate_joint_rule),
        "OnlineSession.jl"=>(:candidate_evaluation,:enabled_condition,:frozen_effect_queries,
            :query_disagreement,:ranked_public_actions))
    aliases=Dict(name=>Symbol("rank_reference_",name) for (_,names) in sources for name in names)
    rename(x::Symbol)=get(aliases,x,x)
    rename(x::Expr)=Expr(x.head,rename.(x.args)...)
    rename(x)=x
    for (file,names) in sources
        spec=RANK_BASELINE*":julia/TddESCat/src/"*file
        code=Meta.parseall(read(`git -C $root show $spec`,String))
        for name in names
            f=only(x for x in code.args if x isa Expr && x.head==:function &&
                x.args[1] isa Expr && first(x.args[1].args)==name)
            Core.eval(T,rename(f))
            if name==:numeric_images
                unsorted=deepcopy(f)
                unsorted.args[1].args[1]=:rank_numeric_inputs
                @assert unsorted.args[2].args[end].head==:return
                unsorted.args[2].args[end]=:(return images)
                Core.eval(T,unsorted)
            end
        end
    end
end

function declared_query_inputs(public,ordinal;ranker=false,state_owners=())
    store=T.RunStore(public)
    file=T.command_id(ordinal)*".json"
    dec=T.read_public_decision(T.RunStore(public),file)
    before=dec["before_ref"]
    event=T.read_json(joinpath(public,"events",before*".json"))
    prior=T.read_json(joinpath(public,"commands",event["command_ref"]*".json"))
    obs=T.checked_receipt(store,prior)
    @assert T.event_record(prior,obs)==event
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    official=T.read_json(joinpath(public,"arc-source.json"))
    pin=catalog["games"][obs.game_id]
    @assert official["game_source_sha256"]==pin["source_sha256"] && official["metadata_sha256"]==pin["metadata_sha256"] &&
        official["catalog_sha256"]==catalog["catalog_sha256"] && official["environment"]=="official_offline_http"
    identity_path=joinpath(dirname(dirname(public)),"identity.json")
    identity=isfile(identity_path) ? T.read_json(identity_path) : Dict()
    source_revision=get(identity,"git_commit",nothing)
    solver_sources=get(T.read_json(joinpath(public,"supervision.json")),"solver_source_sha256",nothing)
    haskey(identity,"solver_sources") && (@assert identity["solver_sources"]==solver_sources)
    journal=T.read_json(joinpath(public,"learning","cognitive-journal",before*"-dispatch.json"))["manifest"]
    manifest=T.parse_json(String(T.read_blob(store,journal)))
    @assert manifest["event"]==before && manifest["response"]==event["response_blob"] && manifest["sequence"]==event["sequence"]
    @assert manifest["build"]["julia_sources"]==query_reference_sources[] "The original dispatch used a different Julia source tree"
    graph=manifest["graph"]
    nodes=Any[]
    for page in graph["pages"]
        append!(nodes,T.parse_json(String(T.read_cognitive_owner(store,page))))
    end
    @assert length(nodes)==graph["nodes"]
    function field(ref,name,types=nothing)
        @assert ref[1]=="ref"
        n=nodes[ref[2]]
        if isnothing(types)
            @assert n[1]=="named"
            return n[3][only(findall(==(name),n[2]))]
        end
        @assert n[1]=="struct" && length(n[3])==length(types)
        return n[3][only(findall(==(Symbol(name)),types))]
    end
    function extra(row)
        push!(nodes,row)
        return ["ref",length(nodes)]
    end
    run=field(graph["root"],"run")
    state=field(run,"state")
    ticket=field(run,"ticket")
    item=field(ticket,"item")
    forecast_rows=nodes[field(item,"forecasts")[2]]
    @assert forecast_rows[1]=="array"
    groups=extra(["tuple",[extra(["named",["choice","qualification"],[field(f,"choice"),field(f,"qualification")]]) for f in forecast_rows[4]]])
    knowledge=field(state,"knowledge")
    owned=["active","observed_conditions","trials","observations","query_feedback","receipt"]
    ranker && append!(owned,["programs","program_producers","projections"])
    state_fields=ranker ? ["history","attempts","measurement","program_cursor"] : ["history"]
    append!(state_fields,state_owners)
    inputs=extra(["named",[state_fields...,"action","state_history","groups",owned...],
        [[field(state,k) for k in state_fields]...,field(item,"action"),field(item,"state_history"),groups,
         [field(knowledge,k,fieldnames(T.OnlineKnowledge)) for k in owned]...]])
    types=T.parse_json(String(T.read_blob(store,graph["types"])))
    original=T.unpack_cognition(Dict("schema_version"=>1,"types"=>types,"nodes"=>nodes,"root"=>inputs);store)
    @assert original.action==dec["action"] && !isempty(dec["effect_declarations"])
    return (;original,declared=dec["effect_declarations"],journal,obs,before,response=event["response_blob"],
        source_revision,solver_sources,decision=dec)
end

function audit_ranking(public,ordinal;arbitration=false,rank_cost=false,paired=false)
    data=declared_query_inputs(public,ordinal;ranker=true,state_owners=arbitration ? ("service",) : ())
    o=data.original
    config=T.TOML.parsefile(joinpath(public,"agent.toml"))
    !("goal" in keys(get(config,"planning",Dict()))) || error("This trace also requires a frozen goal continuation")
    6 ∉ data.obs.available_actions || error("This verifier covers the original unparameterized-action ranking")
    get(config["learning"],"competing_role_backend","native")=="native" || error("This prefix used a separate factor worker")
    sequence=Dict{String,Int}()
    for i in 1:ordinal-1
        command=T.read_json(joinpath(public,"commands",T.command_id(i)*".json"))
        haskey(command,"event_id") && (sequence[command["event_id"]]=i)
    end
    knowledge=T.OnlineKnowledge()
    for name in fieldnames(T.OnlineKnowledge)
        hasproperty(o,name) && setproperty!(knowledge,name,getproperty(o,name))
    end
    meters=collect(values(o.measurement.bindings))
    function evaluate_rank(rank)
        guard_source=T.GuardQueryFrame(data.before,last(data.obs.frames))
        return Base.invokelatest(rank,knowledge,data.obs,o.history,o.attempts,config["search"]["max_action_coordinates"];
        sequence_by_event=sequence,guard_source,
        state_history=o.state_history,programs_pending=!isempty(o.programs),program_cursor=o.program_cursor,
        meters,regions=o.receipt,
        competition=(worker=nothing,memo=Dict(),backend=:native,snapshot=data.before))
    end
    evaluate()=evaluate_rank(T.ranked_public_actions)
    ranking=evaluate()
    compare()=evaluate_rank(T.rank_reference_ranked_public_actions)
    paired && verify_full_ranking(compare(),ranking)
    offers=data.decision["task_arbitration"]["candidates"]
    old_ranks=data.decision["candidates"]
    @assert length(old_ranks)==length(ranking.ranked) && length(ranking.ranked)==length(data.obs.available_actions)
    results=map(old_ranks,ranking.ranked) do old,row
        @assert old["action"]==row.action && old["rank"]==collect(row.rank) && old["reason"]==row.reason
        @assert old["projection_conflicts"]==T.parse_json(T.JSON.json(row.projection_conflicts))
        claims=reduce(vcat,(f.claims for f in row.forecasts);init=NamedTuple[])
        groups=[(;f.choice,f.qualification) for f in row.forecasts]
        inputs=merge(data,(original=merge(o,(;groups,action=row.action)),))
        reference=Base.invokelatest(regenerate,T.reference_frozen_effect_queries,inputs)
        @assert claims==reference && row.separation==T.reference_query_disagreement(reference)
        if paired && row.action==data.decision["action"]
            @assert length(claims)==length(data.declared)
            @assert all(T.parse_json(T.JSON.json(q))==old for (q,old) in zip(claims,data.declared))
        end
        definitions=Set(q.definition for q in claims)
        if row.separation>0
            discriminator=only(c for c in offers if c["source"]=="effect_discrimination" && c["action"]==row.action)
            declared_answers=Set(q.definition for q in claims if !isnothing(q.holds))
            @assert discriminator["separation"]==row.separation && Set(discriminator["subject"])==declared_answers
        end
        return (;row.action,row.rank,row.reason,row.separation,identities=length(definitions),declarations=length(claims),
            unknown=count(q->isnothing(q.holds),claims),projection_conflicts=length(row.projection_conflicts))
    end
    inputs=(;public,ordinal,before=data.before,response=data.response,recorded_revision=data.source_revision,
        solver_sources=data.solver_sources,julia_sources=query_reference_sources[],source=QUERY_BASELINE,
        scope="all_legal_public_action_rank_and_discriminator_inputs",ranking=results)
    if paired
        numeric=compare_numeric_sort(ranking)
        rank=paired_query_cost(compare,evaluate,4)
        src=dirname(pathof(T))
        deployed=T.content_hash(T.JSON.json([T.content_hash(read(joinpath(src,f)))
            for f in sort(readdir(src)) if endswith(f,".jl")]))
        return merge(inputs,(;scope="paired_original_public_action_order",baseline=RANK_BASELINE,deployed,
            journal=data.journal,decision_sha256=T.content_hash(read(joinpath(public,"decisions",T.command_id(ordinal)*".json"))),
            selected=data.decision["action"],verified_fields=keys(first(ranking.ranked)),numeric,rank))
    end
    rank_cost && return merge(inputs,(scope="all_legal_public_action_ranking_cost",measured=time_query_call(evaluate,3)))
    arbitration || return inputs
    # Only these offers use the complete sets of scientific definitions as
    # their question and comparison addresses. Other offer sources have
    # separate service contracts and are outside this timing.
    contrast=filter(c->c.separation>0,ranking.ranked)
    function submit()
        return T.task_arbitration(first(ranking.ranked),nothing,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,
            contrast,service=o.service)
    end
    submitted=submit()
    for p in submitted.candidates
        p.source==:effect_discrimination || continue
        old=only(x for x in offers if x["source"]=="effect_discrimination" && x["action"]==p.action)
        @assert p.question==old["question"] && p.comparison_scope==old["comparison_scope"] && p.subject==old["subject"]
    end
    return merge(inputs,(scope="discriminator_and_base_arbitration",
        measured=time_query_call(submit,3),partial_sources=length(submitted.candidates)))
end

function verify_full_ranking(reference,current)
    @assert reference.click_count==current.click_count && reference.groups==current.groups
    @assert length(reference.ranked)==length(current.ranked)
    for (before,after) in zip(reference.ranked,current.ranked)
        @assert keys(before)==keys(after)
        for key in keys(before)
            x,y=before[key],after[key]
            @assert isequal(x,y) || T.parse_json(T.JSON.json(x))==T.parse_json(T.JSON.json(y)) "Ranked field $key changed for action $(before.action)"
        end
    end
end

function paired_query_cost(reference,current,repeats;prepare=()->nothing)
    out=(;reference=NamedTuple[],current=NamedTuple[])
    for sweep in 1:repeats
        order=isodd(sweep) ? (:reference,:current) : (:current,:reference)
        for which in order
            evaluate=which==:reference ? reference : current
            input=prepare()
            GC.gc()
            timed=@timed (isnothing(input) ? evaluate() : evaluate(input))
            push!(out[which],(;seconds=timed.time,bytes=timed.bytes,compile_seconds=timed.compile_time))
        end
    end
    return out
end

function compare_numeric_sort(ranking)
    old_sort(images)=sort!(images;by=i->(length(i.expression.guard),length(i.expression.code),i.expression.code,repr(i.expression)))
    inputs=Vector{NamedTuple}[]
    for row in ranking.ranked,group in row.forecasts,(model,part) in zip(group.choice.model.effects,group.choice.fragments)
        isnothing(part) && continue
        hasproperty(part,:images) || continue
        images=T.rank_numeric_inputs(model.numeric,part.numeric_state,part.basis;upper=part.operand.capacity)
        @assert old_sort(copy(images))==T.sort_numeric_images(images)==part.images
        push!(inputs,images)
    end
    @assert !isempty(inputs)
    reference(rows)=map(old_sort,rows)
    current(rows)=map(T.sort_numeric_images,rows)
    reference(copy.(inputs))
    current(copy.(inputs))
    costs=paired_query_cost(reference,current,4;prepare=()->copy.(inputs))
    return (;ports=length(inputs),rows=sum(length,inputs),costs)
end

function regenerate(f,data)
    (;original,declared,obs,before)=data
    frame=last(obs.frames)
    guard_source=T.GuardQueryFrame(before,frame)
    published=Set(T.relation_condition_key(a.rule) for a in original.active)
    models=Dict(a.rule.id=>a for a in Iterators.flatten((original.active,
        (a for (key,a) in original.observed_conditions if key ∉ published))))
    samples=Dict(q.sample.event_id=>q.sample.before for q in original.trials)
    context=first(declared)["context"]
    claims=NamedTuple[]
    for group in original.groups
        m=models[group.choice.model.id]
        rule=m.rule
        selected=(fragments=group.choice.fragments,reason=group.qualification)
        transients=isnothing(original.receipt) ? T.receipt_transient_colors(obs.frames) : original.receipt.transients
        components=isnothing(original.receipt) ? nothing : last(original.receipt.frames)
        qs=f(m,selected,frame,original.history,context,original.query_feedback;
            source=guard_source,transients,components,
            origin=get(original.observations,rule.training_event,nothing),source_frame=get(samples,rule.training_event,nothing),
            action=original.action,state_history=original.state_history)
        if !isnothing(original.state_history)
            qs=[merge(q,(reads=union(q.reads,original.state_history.reads),)) for q in qs]
        end
        append!(claims,qs)
    end
    return claims
end

function time_query_call(f,repeats)
    samples=NamedTuple[]
    for _ in 1:repeats
        GC.gc()
        timed=@timed f()
        push!(samples,(seconds=timed.time,bytes=timed.bytes))
    end
    return samples
end

function audit_query_cost(public,ordinal,repeats)
    data=declared_query_inputs(public,ordinal)
    old=regenerate(T.reference_frozen_effect_queries,data)
    current=regenerate(T.frozen_effect_queries,data)
    @assert length(old)==length(current)==length(data.declared)
    for (i,(a,b,c)) in enumerate(zip(old,current,data.declared))
        @assert a==b "regenerated row $i changed for $(a.definition): $([k for k in keys(a) if a[k]!=b[k]])"
        row=T.parse_json(T.JSON.json(b))
        @assert row==c "archived row $i differs for $(a.definition): $([k for k in keys(c) if row[k]!=c[k]])"
    end
    reference_score=T.reference_query_disagreement(old)
    @assert reference_score==T.query_disagreement(current)
    # Service contracts may supply fewer declarations than the whole action.
    for channel in unique(q.channel for q in current)
        scope=[q for q in current if q.channel==channel]
        @assert T.reference_query_disagreement(scope)==T.query_disagreement(scope)
    end
    old_freeze=time_query_call(()->regenerate(T.reference_frozen_effect_queries,data),repeats)
    new_freeze=time_query_call(()->regenerate(T.frozen_effect_queries,data),repeats)
    old_score=time_query_call(()->T.reference_query_disagreement(old),repeats)
    new_score=time_query_call(()->T.query_disagreement(current),repeats)
    return (;public,ordinal,before=data.before,response=data.response,journal=data.journal,action=data.original.action,
        recorded_revision=data.source_revision,solver_sources=data.solver_sources,julia_sources=query_reference_sources[],
        source=QUERY_BASELINE,scope="original_chosen_action_queries",
        declarations=length(current),identities=length(Set(q.definition for q in current)),
        operands=length(Set(T.canonical_bytes(q.operand) for q in current)),unknown=count(q->isnothing(q.holds),current),
        negative=count(q->q.holds===false,current),
        queries_sha256=T.semantic_hash([q.query_ref for q in current]),score=reference_score,
        old_freeze,new_freeze,old_score,new_score)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=3 || error("Usage: PUBLIC REPEATS|rank|rank-cost|rank-paired|arbitration COMMAND...")
    load_query_reference()
    ARGS[2]=="rank-paired" && load_ranking_reference()
    for n in ARGS[3:end]
        result=if ARGS[2] in ("rank","rank-cost","rank-paired","arbitration")
            Base.invokelatest(audit_ranking,abspath(ARGS[1]),parse(Int,n);
                arbitration=ARGS[2]=="arbitration",rank_cost=ARGS[2]=="rank-cost",paired=ARGS[2]=="rank-paired")
        else
            Base.invokelatest(audit_query_cost,abspath(ARGS[1]),parse(Int,n),parse(Int,ARGS[2]))
        end
        println(T.JSON.json(result))
        flush(stdout)
    end
end
