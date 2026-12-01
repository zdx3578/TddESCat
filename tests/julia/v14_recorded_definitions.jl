# Register typed definitions from original public events, reopen their exact
# content, then use them on a disjoint later part of the same original prefix.
include("v14_recorded_click_programs.jl")

# A read-only diagnostic can reuse only a genuine earlier confirmed source
# and a prospective endpoint contract independently evaluated on this prefix.
function residual_replay_proofs(public,train,observations,path)
    known=Dict(b.event["event_id"]=>(a,b) for (a,b) in train)
    capture=T.read_json(path)
    @assert capture["public"]==public && capture["scope"]=="offline_replay_of_recorded_original_commands"
    proofs=Dict{String,Vector{Dict{String,Any}}}()
    for row in capture["outcomes"]
        row["status"]=="supported" && haskey(known,row["consumer_event"]) || continue
        a,b=known[row["event"]]
        before,after=known[row["consumer_event"]]
        @assert b.event["sequence"]<after.event["sequence"] && before.event["event_id"]==row["before_ref"]
        q=only(p for p in T.sequence_residual_queries(a,b,observations[b.event["event_id"]]) if p.id==row["problem"])
        @assert q.event in row["reads"] && q.before_ref in row["reads"] && row["consumer_event"] ∉ row["reads"]
        frozen=row["prospective"]
        @assert all(row[k]==v for (k,v) in frozen)
        @assert q.action==after.observation.action && q.points==Tuple.(row["points"])
        ref=before.event["event_id"]; context=T.relation_context(before.observation)
        @assert all(row["context"]==context && last(before.observation.frames)[y+1,x+1]==q.old &&
            last(after.observation.frames)[y+1,x+1]==q.new for (x,y) in q.points)
        for point in row["frozen"]
            operand=point["operand"]
            @assert point["expected"]==q.new && point["query_ref"]==T.frozen_query_ref(row["version"],
                [row["candidate"],operand,q.new],[row["signature"],operand],ref,q.action,context,:final,-1)
        end
        @assert Set(row["queries"])==Set(x["query_ref"] for x in row["frozen"]) && length(row["queries"])==length(q.points)
        push!(get!(Vector{Dict{String,Any}},proofs,after.event["event_id"]),merge(frozen,
            Dict("consumer_event"=>after.event["event_id"],"status"=>"supported")))
    end
    return proofs
end

function recorded_definitions(public,train_count,total,catalog;native=false,log=nothing,output=nothing,residual_replay=nothing)
    game,entries=confirmed_prefix(public,total,catalog)
    pairs=[(a,b) for (a,b) in zip(entries,Iterators.drop(entries,1)) if b.observation.action["id"]!=0]
    train=pairs[1:train_count]
    test=pairs[train_count+1:end]
    knowledge=T.OnlineKnowledge()
    meters=T.MeterContext()
    history=Int[]
    for (a,b) in train
        effects=T.observed_effects(a,b;meters)
        knowledge.observations[b.event["event_id"]]=effects
        ex=T.motion_example(a,b;history)
        push!(knowledge.trials,T.PublicTrial(ex,b.observation.action,effects))
        push!(history,b.observation.action["id"])
        a.observation.levels_completed==b.observation.levels_completed || empty!(history)
    end
    limits=(;association=false,context_radii=(1,),history_lengths=(1,),allow_full_frame=false,guard_work=1)
    residual_proofs=isnothing(residual_replay) ? Dict() : residual_replay_proofs(public,train,knowledge.observations,residual_replay)
    firstbatch=T.relation_corpus(train;observations=knowledge.observations,library=T.LibrarySnapshot(),residual_proofs)
    return mktempdir() do directory
        head=T.publish_constructed_definitions!(directory,firstbatch.schemas,firstbatch.signature)
        restored=T.current_learning_library(directory)
        @assert restored.snapshot.entries==head.snapshot.entries && restored.ref==head.ref
        @assert T.publish_constructed_definitions!(directory,firstbatch.schemas,firstbatch.signature).ref==head.ref
        original=Set(b.event["event_id"] for (_,b) in train)
        @assert all(r->issubset(r["events"],original),restored.evidence)
        activated=T.activate_constructed_schemas!(knowledge,firstbatch,train,limits)
        @assert allunique(activated)
        checks=NamedTuple[]
        reinterpretations=NamedTuple[]
        memory=T.TransitionMemory()
        function seed!(a,b)
            T.receipt_query_boundary(a.observation,b.observation).reason==:continuous || return
            l,r=last(a.observation.frames),last(b.observation.frames)
            l==r && return
            before,after=T.EndpointView(l,T.public_components(l)),T.EndpointView(r,T.public_components(r))
            action=b.observation.action
            binding=T.transition_binding(action,before.groups)
            isnothing(binding) && return
            T.queue_supports!(memory,before,after,(a.observation.levels_completed,action["id"],binding.profile),
                0,binding.origin,b.event["event_id"],a.event["event_id"],T.relation_context(a.observation))
            T.expand_support_transitions!(memory,24;reinterpretations)
        end
        for (a,b) in train
            seed!(a,b)
        end
        initial_work=length(memory.support_queue)
        T.sync_support_language!(memory,knowledge.role_language)
        @assert length(memory.support_queue)==initial_work
        reopened_work=length(memory.role_reopen)
        role_terms=Set{String}()
        supported_roles=Set{String}()
        support_rebindings=Set{String}()
        for (a,b) in test
            prev,event=a.event["event_id"],b.event["event_id"]
            action=b.observation.action
            ex=T.motion_example(a,b;history)
            pre=T.public_components(ex.before)
            context=T.relation_context(a.observation)
            bound=T.transition_trials(memory,a.observation,action,T.EndpointView(ex.before,pre),context)
            for t in bound
                rule=T.transition_candidate(memory,t).rule
                parts=rule isa T.JointSupportTransform ? rule.parts : rule isa T.SupportTransform ? (rule,) : ()
                for part in parts, selector in part.selectors
                    selector.kind=="definition" || continue
                    @assert issubset(knowledge.role_language[selector.ref].reads,t.reads)
                    push!(support_rebindings,event)
                end
            end
            previous=get(knowledge.observations,prev,nothing)
            live=isnothing(previous) ? T.MeterBinding[] : T.trial_meters(previous)
            frozen=NamedTuple[]
            for model in knowledge.active
                model.rule.action_id==action["id"] || continue
                @assert model.rule.training_event in original
                c=T.candidate_evaluation(model,ex.before,pre,T.enclosure_pairs(pre),action,history;
                    meters=live,source=prev)
                qs=T.frozen_effect_queries(model,c,ex.before,history,context,knowledge.query_feedback;
                    source=prev,transients=ex.previous_transients,components=T.color_components(ex.before),action)
                push!(frozen,(choice=(model=model.rule,fragments=c.fragments),claims=qs))
            end
            logged_scopes=Set{String}()
            values=T.freeze_effect_values!(Dict{String,Any}(),frozen)
            effects=T.observed_effects(a,b;meters)
            knowledge.observations[event]=effects
            boundary=T.receipt_query_boundary(a.observation,b.observation)
            after=T.public_components(ex.after)
            for record in frozen
                checked=T.settle_effect_queries!(knowledge,[record],ex.after,effects,after;boundary)
                for (q,result) in zip(record.claims,checked)
                    @assert q.before_ref==prev && result.event==event && event ∉ original
                    if !isnothing(q.numeric_scope)
                        if !isnothing(log)
                            scope=q.numeric_scope in logged_scopes ? nothing : values["numeric-scope-"*q.numeric_scope]
                            push!(logged_scopes,q.numeric_scope)
                            frozen_value=values["claim-"*q.query_ref]
                            println(log,T.JSON.json((;public,event,query=q,result,scope,frozen_value)))
                        end
                        for ref in (q.expression.ports...,first.(q.expression.guard)...)
                            startswith(ref,"definition-role/") || continue
                            @assert issubset(knowledge.role_language[ref].reads,q.reads)
                            push!(role_terms,event)
                            result.status==:supported && push!(supported_roles,event)
                        end
                    end
                    (!result.observable || isnothing(q.holds)) && @assert result.status ∉ (:supported,:refuted)
                    result.status in (:supported,:refuted) || continue
                    push!(checks,(definition=isempty(q.definition_reads) ? nothing : first(q.definition_reads),source=record.choice.model.training_event,
                        before=prev,event,status=result.status))
                end
            end
            seed!(a,b)
            push!(history,action["id"])
            a.observation.levels_completed==b.observation.levels_completed || empty!(history)
        end
        later=T.relation_corpus(test;previous_signature=restored.signature,library=restored.snapshot,
            prior_constructions=restored.evidence,observations=knowledge.observations)
        earlier=Set(e["stable_id"] for e in restored.snapshot.entries)
        @assert allunique(getproperty.(reinterpretations,:work))
        for row in reinterpretations
            @assert row.event in original
            @assert T.interpretation_work_id(row.event,row.kind,row.scope,row.reads)==row.work
            @assert all(T.semantic_hash(knowledge.role_language[ref])==digest for (ref,digest) in row.reads)
        end
        calls=[(;event=r.output.event_id,definition=a.definition,port=a.port,sources=a.sources,source_proof=a.source_proof) for r in later.compiled
            for a in r.applications if a.definition in earlier]
        @assert all(c->c.event ∉ original,calls)
        second=T.publish_constructed_definitions!(directory,later.schemas,later.signature)
        reopened=T.current_learning_library(directory)
        @assert second.ref==reopened.ref && reopened.snapshot.version==second.snapshot.version
        nested=[e["stable_id"] for e in reopened.snapshot.entries if !isempty(e["definition"]["dependencies"])]
        historical=joinpath(public,"publication")
        preserved=nothing
        if isfile(joinpath(historical,"current.json")) && !isempty(firstbatch.schemas)
            hp=T.read_json(joinpath(historical,"current.json"))
            if haskey(hp,"publication")
                # Compatibility is a separate readback. Historic workers may have
                # seen events beyond this test cutoff, so never train from them.
                preserved=hp["publication"]
                old=T.read_published_stitch(historical;publication=preserved)
                other=mkpath(joinpath(directory,"existing"))
                cp(joinpath(historical,preserved*".json"),joinpath(other,preserved*".json"))
                cp(joinpath(historical,"current.json"),joinpath(other,"current.json"))
                T.publish_constructed_definitions!(other,firstbatch.schemas,firstbatch.signature)
                @assert T.read_published_stitch(other).bundle==old.bundle && T.read_json(joinpath(other,"current.json"))["publication"]==preserved
            end
        end
        native_rounds=nothing
        if native && !isempty(calls)
            event=first(calls).event
            pair=only(r for r in test if r[2].event["event_id"]==event)
            one=T.relation_corpus([pair];library=restored.snapshot,previous_signature=restored.signature,
                prior_constructions=restored.evidence,observations=knowledge.observations)
            input=joinpath(directory,"input")
            worker_output=mkdir(joinpath(directory,"output"))
            repo=normpath(joinpath(@__DIR__,"../.."))
            manifest=T.freeze_stitch_job(input,"original-definition-reuse",event,restored.snapshot,one.signature,
                one.programs,one.origins,one.slots;repo_root=repo,config_path=joinpath(repo,"config/stitch.toml"),
                input_scope_complete=one.complete,intent="effect",consumer="joint-mechanisms",obligation_refs=[event])
            @assert T.stitch_input(input,manifest,"origins")==one.origins
            tool=joinpath(repo,"target/release/tddesc-stitch")
            run(pipeline(Cmd([tool,"--manifest",joinpath(input,"manifest.json") ,"--output",worker_output]);stdout=devnull))
            verified=T.read_stitch_rounds(input,worker_output)
            @assert verified.origins==one.origins && verified.text==one.programs
            native_rounds=length(verified.verified)
            @assert native_rounds>0
            id=T.publish_stitch!(directory,verified;current_evidence=event)
            published=T.read_published_stitch(directory;publication=id)
            @assert published.bundle["source_programs"]==one.programs && T.current_learning_library(directory).ref==reopened.ref
            T.read_joint_mechanisms(published,one,[pair])
        end
        if !isnothing(output)
            root=joinpath(output,game)
            publication=mkpath(joinpath(root,"publication"))
            for name in ["current.json","construction-"*reopened.ref*".json"]
                cp(joinpath(directory,name),joinpath(publication,name);force=true)
            end
            for (name,batch) in (("train",firstbatch),("heldout",later))
                T.atomic_json(joinpath(root,"learning",name,"observations.json"),(;batch.bindings))
            end
        end
        residual_origins=Set((r["stable_id"],p["consumer_event"]) for r in restored.evidence for p in get(r,"residual_sources",()))
        linked=sort!(unique(first(x) for x in residual_origins))
        proved_sources=Set(T.semantic_hash(r) for r in restored.evidence if !isempty(get(r,"residual_sources",())))
        return (;game,receipts=length(pairs),train=train_count,registered=length(earlier),activated=length(activated),
            residual=isnothing(residual_replay) ? nothing : (;input=residual_replay,
                validated=sum(length,Base.values(residual_proofs);init=0),linked,
                provenance=[(;definition=r["stable_id"],sources=r["events"],ports=r["ports"],source_proof=T.semantic_hash(r),proofs=r["residual_sources"])
                    for r in restored.evidence if !isempty(get(r,"residual_sources",()))],
                heldout_calls=filter(r->r.source_proof in proved_sources,calls),
                heldout_predictions=unique(filter(r->(r.definition,r.source) in residual_origins,checks))),
            heldout_calls=length(calls),called_events=length(unique(r.event for r in calls)),
            prospective_checks=length(checks),checked_events=length(unique(r.event for r in checks)),
            registered_roles=length(knowledge.role_language),reopened_work,reinterpretations,
            role_terms=length(role_terms),
            supported_roles=length(supported_roles),support_rebindings=length(support_rebindings),
            nested_definitions=length(nested),native_rounds,historical_publication=preserved,call=isempty(calls) ? nothing : first(calls),
            judgment=isempty(checks) ? nothing : first(checks),head=reopened.ref)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    native=!isempty(ARGS) && first(ARGS)=="--native-worker"
    native && popfirst!(ARGS)
    file=!isempty(ARGS) && first(ARGS)=="--query-log" ? (popfirst!(ARGS); popfirst!(ARGS)) : nothing
    output=!isempty(ARGS) && first(ARGS)=="--output" ? (popfirst!(ARGS); abspath(popfirst!(ARGS))) : nothing
    residual=!isempty(ARGS) && first(ARGS)=="--residual-replay" ? (popfirst!(ARGS); abspath(popfirst!(ARGS))) : nothing
    log=isnothing(file) ? nothing : open(file,"w")
    length(ARGS)>=3 || error("Provide a training size, total size and original public session directories")
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    for path in ARGS[3:end]
        println(T.JSON.json(recorded_definitions(abspath(path),parse(Int,ARGS[1]),parse(Int,ARGS[2]),catalog;native,log,output,residual_replay=residual)))
        flush(stdout)
    end
    isnothing(log) || close(log)
end
