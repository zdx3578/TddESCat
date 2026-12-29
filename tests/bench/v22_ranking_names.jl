# Arguments: PUBLIC SETTLED_MANIFEST OUTPUT. Isolate the names available
# to the menu. This is neither a full ranking nor an action dispatch.
include("v21_program_rankings.jl")

function read_menu_names(owners,share)
    reader=share ? T.ranking_name_inputs() : nothing
    names=Tuple{String,String}[]
    for model in owners
        pair=share ? T.ranking_names!(reader,model) : (T.active_id(model),T.mechanism_digest(model))
        push!(names,pair)
    end
    (;reader,names)
end

function compare_menu_names(folder,digest,output)
    h=frozen_offer(folder,digest)
    T.with_session_learning(h.session,false) do
        groups,_=T.public_model_catalog(h.state.knowledge)
        owners=T.ActiveMechanism[]
        for id in h.entry.observation.available_actions
            append!(owners,get(groups,id,T.ActiveMechanism[]))
        end
        unique!(m->m.rule.id,owners)
        presented=sum(length(e.numeric.claims) for m in owners for e in m.rule.effects
            if !isnothing(e.numeric);init=0)
        presented>0 || error("No numerical claim available in the frozen menu")
        ref=nothing
        rows=NamedTuple[]
        for share in (true,false,false,true,true,false)
            T.next_effect_definition_prefix!()
            GC.gc()
            trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
            cost=@timed read_menu_names(owners,share)
            (;reader,names)=cost.value
            isnothing(ref) && (ref=names)
            isequal(names,ref) || error("Changed an ordered mechanism version or meaning")
            if share
                Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                    T.report_ranking_names!(reader)
                end
            end
            stats=(;share,cost.time,cost.bytes,cost.gctime,cost.compile_time,
                trace.counters,read_graph=Base.summarysize(reader),rss=Sys.maxrss())
            push!(rows,stats)
            println(T.JSON.json(stats))
            flush(stdout)
        end
        result=(;digest,event=h.entry.event["event_id"],owners=length(owners),presented,
            mechanism_names=T.semantic_hash(ref),rows)
        T.atomic_json(output,result)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==3 || error("Expected PUBLIC SETTLED_MANIFEST OUTPUT")
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        compare_menu_names(ARGS...)
    end
end
