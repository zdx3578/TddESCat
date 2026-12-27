# Re-evaluate a settled journal without reading future actions or dispatching.
# Run from the repository root with PUBLIC, EVENT and a fresh OUTPUT directory.
using Profile
include("v21_program_rankings.jl")
function measure_sources(folder,step,dest)
    journal=joinpath(folder,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(step,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,name))["manifest"]
    @show digest
    flush(stdout)
    h=frozen_offer(folder,digest)
    mktempdir() do dir
        training=isempty(h.release) ? T.typed_prediction_training_reader(dir) : pinned_training(folder,h,dir)
        T.with_session_learning(h.session,false) do
            inputs=scoring_inputs(h,training)
            (;knowledge,obs,history,live,meters,evidence,guard,coordinates)=inputs
            (;attempts,intervention_closure,program_cursor,program_frontier)=h.state
            function rank()
                T.next_effect_definition_prefix!()
                T.ranked_public_actions(knowledge,obs,history,attempts,coordinates;
                    evidence...,scalar_work_version=h.session["scalar_work_version"],meter_activation=h.session["meter_activation_version"],
                    guard_source=guard,state_history=live,programs_pending=false,program_cursor,meters,
                    object_probes=true,regions=knowledge.receipt,program_continuations=Base.values(program_frontier),
                    include_program_starts=true,observe_unseen_outputs=true,trace_effect_choices=true,
                    complete_effect_choices=true,compare_residual_omissions=true,committed_effect_refits=intervention_closure.verdicts)
            end
            signature=nothing
            for stage in 1:4
                GC.gc()
                trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
                m=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                    if stage==2
                        Profile.clear()
                        @profile r=@timed rank()
                        for mode in (:flat,:tree)
                            open(joinpath(dest,string(mode)*".log"),"w") do io
                                Profile.print(io;format=mode,sortedby=:count,mincount=mode==:flat ? 4 : 12,maxdepth=65,C=false)
                            end
                        end
                        r
                    else
                        @timed rank()
                    end
                end
                rows=m.value.ranked
                @show stage m.time m.gctime m.bytes m.compile_time length(rows)
                flush(stdout)
                T.atomic_json(joinpath(dest,"trace-"*string(stage)*".json"),trace.counters)
                data=[T.content_hash(T.JSON.json((;view=commitments(row),row.relation_reads))) for row in rows]
                @show nreads=sum(r->length(r.relation_reads),rows)
                if isnothing(signature)
                    signature=data
                    T.atomic_json(joinpath(dest,"proof.json"),(;step,digest,data))
                else
                    data==signature || error("Changed ranking")
                end
            end
        end
    end
end
length(ARGS)==3 || error("Expected PUBLIC EVENT OUTPUT")
mkdir(ARGS[3])
Profile.init(n=2*10^7,delay=0.005)
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    measure_sources(ARGS[1],parse(Int,ARGS[2]),ARGS[3])
end
