# Read-only retained-heap experiment. The later checkpoint supplies the
# committed owners. Only rules with a visibly different numeric frontier
# on a strict earlier prefix are allowed to contribute obsolete entries.
using TddESCat, SHA
const T=TddESCat

function settled(store, i)
    journal=T.store_path(store,"learning","cognitive-journal")
    file=only(filter(p->endswith(p,"c"*lpad(i,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,file))["manifest"]
    m=T.parse_json(String(T.read_blob(store,digest)))
    @assert m["sequence"]==i && m["event"]==m["cognitive_progress"]["completed"]
    epoch=T.CognitiveEpoch(;page_nodes=m["graph"]["page_size"])
    graph=T.unpack_epoch_graph(store,m["graph"];epoch)
    knowledge=graph["run"].state.knowledge
    @assert knowledge.receipt.event==m["event"] && isnothing(graph["run"].ticket)
    println("checkpoint ",i," ",digest," active ",length(knowledge.active)," trials ",length(knowledge.trials))
    flush(stdout)
    return (;knowledge,epoch,build=m["build"])
end

frontiers(r)=[e.numeric for e in r.effects if !isnothing(e.numeric)]
shape(r)=[(f.order,sort!(collect(keys(f.role_language))),f.next_code,f.cursor,f.grammar_cursor,
           length(f.claims),length(f.work)) for f in frontiers(r)]
function models(k)
    out=Dict{String,T.JointMechanism}()
    for m in Iterators.flatten((k.active,values(k.observed_conditions)))
        r=m.rule
        isempty(frontiers(r)) && continue
        out[r.id]=r
    end
    return out
end

function replay!(trial,r,reader)
    T.evaluate_joint_trial(r,trial;frame_components=reader,numeric_cache=T.TrialProgramCache())
    T.role_contrasts(r,trial;frame_components=reader)
end

function populate!(store,i,current)
    prior=settled(store,i)
    @assert prior.build==current.build
    byevent=Dict(t.sample.event_id=>t for t in current.knowledge.trials)
    trials=T.PublicTrial[]
    for t in prior.knowledge.trials
        at=byevent[t.sample.event_id]
        @assert (t.sample.before,t.sample.after,t.action)==(at.sample.before,at.sample.after,at.action)
        push!(trials,at)
    end
    now=models(current.knowledge)
    cache=T.trial_component_reader()
    count=retained=obligations=0
    weak=WeakRef[]
    for (id,r) in models(prior.knowledge)
        haskey(now,id) && shape(r)!=shape(now[id]) || continue
        @assert !haskey(current.epoch.objects,r)
        count+=1
        for t in trials
            t.action["id"]==r.action_id || continue
            replay!(t,r,cache)
            @assert haskey(t.cache_inputs,r)
            retained+=1
        end
        for f in frontiers(r)
            push!(weak,WeakRef(f))
            obligations+=length(f.claims)
        end
    end
    println("earlier ",i," changed ",count," occurrences ",retained," claims ",obligations)
    flush(stdout)
    return weak
end

function answer(k)
    cache=T.trial_component_reader()
    ctx=SHA.SHA2_256_CTX()
    reads=0
    rules=models(k)
    for id in sort!(collect(keys(rules)))
        r=rules[id]
        for t in k.trials
            t.action["id"]==r.action_id || continue
            replay!(t,r,cache)
            SHA.update!(ctx,T.JSON.json(Vector{UInt8},(id,t.sample.event_id,t.assessments[r],
                get(t.role_trials,r,nothing))))
            reads+=1
        end
    end
    return (;reads,checksum=bytes2hex(SHA.digest!(ctx)))
end

function retained(state,refs)
    GC.gc(true)
    GC.gc(true)
    summary=(;live=Base.gc_live_bytes(),old=count(w->!isnothing(w.value),refs),
        entries=sum(length(t.cache_inputs) for t in state.knowledge.trials))
    println("heap ",summary)
    flush(stdout)
    return summary
end

function run()
    store=T.RunStore(ARGS[1])
    cut=parse.(Int,ARGS[2:end])
    @assert issorted(cut) && allunique(cut) && length(cut)>1
    current=settled(store,last(cut))
    k=current.knowledge
    initial=answer(k)
    @assert initial.reads>0
    T.retire_trial_memos!(k.trials,current.epoch.objects)
    weak=WeakRef[]
    for i in cut[1:end-1]
        append!(weak,populate!(store,i,current))
    end
    before=retained(current,weak)
    cost=@timed T.retire_trial_memos!(k.trials,current.epoch.objects)
    after=retained(current,weak)
    again=answer(k)
    println("replay ",initial," ",again," cleanup ",cost.value," seconds ",cost.time," bytes ",cost.bytes)
    @assert cost.value.retired==before.entries-after.entries>0 && initial==again
    @assert before.old>0 && after.old==0 && before.live>after.live
    @assert T.retire_trial_memos!(k.trials,current.epoch.objects).retired==0
end
run()
