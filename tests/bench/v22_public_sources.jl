# Compare two builds on the same original public prefixes. One line per
# legal command, including rejected, unqualified and observation-only rows.
# Run this file once in each build, with PUBLIC STEP pairs. Compare stdout.
include("v21_program_rankings.jl")

function measure_sources(folder,step)
    journal=joinpath(folder,"learning","cognitive-journal")
    name=only(filter(d->endswith(d,"c"*lpad(step,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,name))["manifest"]
    h=frozen_offer(folder,digest)
    mktempdir() do dir
        # A prefix with no publication still has a reader. The empty
        # directory may answer a parentless request and must reject any
        # request requiring a publication from this or a later prefix.
        training=isempty(h.release) ? T.typed_prediction_training_reader(dir) : pinned_training(folder,h,dir)
        T.with_session_learning(h.session,false) do
            inputs=scoring_inputs(h,training)
            (;knowledge,obs,history,live,meters,evidence,guard,coordinates)=inputs
            (;attempts,intervention_closure,program_cursor,program_frontier)=h.state
            T.next_effect_definition_prefix!()
            values=@timed T.ranked_public_actions(knowledge,obs,history,attempts,coordinates;
                evidence...,scalar_work_version=h.session["scalar_work_version"],meter_activation=h.session["meter_activation_version"],
                guard_source=guard,state_history=live,programs_pending=false,program_cursor,meters,
                object_probes=true,regions=knowledge.receipt,program_continuations=Base.values(program_frontier),
                include_program_starts=true,observe_unseen_outputs=true,trace_effect_choices=true,
                complete_effect_choices=true,compare_residual_omissions=true,committed_effect_refits=intervention_closure.verdicts)
            rows=values.value.ranked
            println(stderr,"time ",obs.game_id,' ',step,' ',values.time,' ',values.bytes)
            println("prefix ",obs.game_id,' ',step,' ',digest,' ',length(knowledge.active),' ',
                length(knowledge.observed_conditions),' ',length(rows))
            for row in rows
                value=commitments(row)
                println("action ",join(T.action_key(value.action),','),' ',length(value.sources),' ',
                    length(value.queries),' ',Int(value.rejected),' ',Int(!isnothing(value.chosen)),
                    ' ',T.content_hash(T.JSON.json(value)))
            end
            flush(stdout)
        end
    end
end

!isempty(ARGS) && iseven(length(ARGS)) || error("Expected PUBLIC STEP pairs")
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    for k in 1:2:length(ARGS)
        measure_sources(ARGS[k],parse(Int,ARGS[k+1]))
    end
end
