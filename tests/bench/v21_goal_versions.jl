# Restore a sealed prefix and compare proof collection with an existing
# ranking against both recomputation and the uninstrumented batch.
include("v21_goal_producers.jl")

function measure_versions(public_dir,digest)
    h=frozen_offer(public_dir,digest)
    mktempdir() do dir
        training=pinned_training(public_dir,h,dir)
        T.with_session_learning(h.session,false) do
            i=scoring_inputs(h,training)
            goals=prepare_goals(h,i,TOML.parsefile(joinpath(public_dir,"agent.toml"))["planning"])
            isempty(goals) && error("No producer inputs")
            names=T.GoalProducerAudit().ranked
            ranking=@timed T.ranked_public_actions(i.knowledge,i.obs,i.history,Dict{T.ConcreteAction,Int}(),i.coordinates;
                i.evidence...,state_history=i.live,meters=i.meters,guard_source=i.guard,regions=i.knowledge.receipt,
                programs_pending=true,goal_versions=names)
            isempty(names) && error("No version read by ranking")
            println(T.JSON.json((;digest,versions=length(names),ranking.time,ranking.gctime,ranking.bytes)))
            reference=nothing
            proofs=nothing
            for j in 1:4, mode in (isodd(j) ? (:none,:fresh,:reuse) : (:reuse,:fresh,:none))
                audit=mode===:none ? nothing : T.GoalProducerAudit()
                run=@timed begin
                    mode===:reuse && merge!(audit.ranked,names)
                    T.goal_producer_batch(i.knowledge,goals,i.obs,i.history,i.coordinates,i.meters;
                        state_history=i.live,audit)
                end
                view=exact_projection(i,run.value)
                !isnothing(reference) && view!=reference && error("Changed downstream use")
                reference=view
                if !isnothing(audit)
                    evidence=T.JSON.json((;audit.rules,audit.profiles,audit.commands,audit.evaluations,audit.inputs,audit.pending))
                    !isnothing(proofs) && evidence!=proofs && error("Changed proof")
                    proofs=evidence
                end
                println(T.JSON.json((;j,mode,run.time,run.gctime,run.bytes)))
                flush(stdout)
            end
        end
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && measure_versions(ARGS...)
