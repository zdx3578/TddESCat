# Public transitions are the authority. This store is a per-level derived
# index and must be rebuilt if one of its cited transitions is withdrawn.
include("SweepPrograms.jl")

mutable struct GeneratedEffects
    archive::EffectArchive
    sweeps::SweepBank
    reads::Set{String}
end
GeneratedEffects()=GeneratedEffects(EffectArchive(),SweepBank(),Set{String}())

function interrupt_generated!(state::GeneratedEffects)
    state.sweeps.segment+=1
    nothing
end

function remember_generated!(state,memory,frame,change,context)
    first(change.command) in 1:6 || error("isolated action is not a learning example")
    change.event in state.archive.events && error("repeated public effect")
    # An observed series may explain a write without conferring command control.
    temporal=get(memory.fibers,TemporalKey,nothing)
    clock=[e for e in context.edits if first(e)==0 && !isnothing(temporal) &&
           time_explains(temporal.sequence,e)]
    remember_effect!(state.archive,frame,change,clock)
    record=last(state.archive.cases[first(change.command)])
    # Retain the original episode's own bindings. The derived programs share
    # the archive's copies of the two screens.
    sample=EffectTrial(record.frame,record.outcome,change.command,change.event,change.before,
                       length(change.endpoint),state.sweeps.segment)
    sweep_learn!(state.sweeps,sample,change.endpoint)
    push!(state.reads,change.event,change.before)
    nothing
end

function generated_endpoint(state,frame,command,body)
    values,sweeps=sweep_predict(state.sweeps,frame,command,body)
    sweep_apply(frame,body,values),(;sweeps)
end

# Keep the original phase predictions and their paid evidence. Only a
# surviving confirmed write can retain its old qualification. Newly generated
# outcomes are hypotheses until their independent receipts are checked.
function generated_forecast(state,memory,frame,command,common)
    context=context_forecast(state.archive,memory,frame,command,falses(size(frame)))
    combination=joint_prediction(context.prediction,common)
    combined=apply_common(context.prediction,common;decision=combination)
    body=Edit[Base.tail(e) for e in combined.edits if first(e)==0]
    endpoint,programs=generated_endpoint(state,frame,command,body)
    net=Set((0,e...) for e in endpoint)
    retained=filter(e->e in net,combined.confirmed)
    combined_net=Set((0,e...) for e in body)
    proposed=sort!(collect(setdiff(net,combined_net)))
    removed=sort!(collect(setdiff(combined_net,net)))
    changes=sort!(vcat(filter(e->first(e)!=0,combined.edits),collect(net)))
    reads=first(command)==7 ? combined.reads : sort!(collect(union(state.reads,combined.reads)))
    prediction=merge(combined,(;edits=changes,reads,confirmed=retained,
        predicted=length(net),proven=length(retained),expects_empty=isempty(net) && combined.expects_empty))
    trace=(;version=1,combination,programs,proposed,removed,
        witnesses=context.transfer.witnesses,spatial=context.context.spatial.sources,
        added=length(context.context.spatial.added),disputed=context.context.disputed)
    (;prediction,trace,context,combined)
end
