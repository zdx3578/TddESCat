# Public transitions are the authority. This store is a per-level derived
# index and must be rebuilt if one of its cited transitions is withdrawn.
include("SweepPrograms.jl")
include("RebindEffects.jl")
include("PhaseRegions.jl")
include("FrontierBlocks.jl")
include("FootprintPrograms.jl")
include("ContactPrograms.jl")
include("OrientedPrograms.jl")
include("Coupled.jl")
include("HeadingPrograms.jl")
include("CommonTransfer.jl")
include("OrderedPrograms.jl")
include("FamilyWindows.jl")
include("OrderedSettlement.jl")
include("ReferencePrograms.jl")

mutable struct GeneratedEffects
    archive::EffectArchive
    sweeps::SweepBank
    rebindings::RebindMemory
    sections::SectionHistory
    blocks::BlockHistory
    footprints::FootprintIndex
    contact::ContactIndex
    orient::OrientationBank
    pair::CoupledBank
    heading::HeadingMemory
    ordered::OrderedBank
    reads::Set{String}
end
GeneratedEffects()=GeneratedEffects(EffectArchive(),SweepBank(),RebindMemory(),SectionHistory(),BlockHistory(),FootprintIndex(),ContactIndex(),OrientationBank(),CoupledBank(),HeadingMemory(),OrderedBank(),Set{String}())

function interrupt_generated!(state::GeneratedEffects)
    state.sweeps.segment+=1
    rebind_break!(state.rebindings)
    ordered_break!(state.ordered)
    nothing
end

function remember_generated!(state,memory,frame,change,context;menu=Int[])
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
    section_changes!(state.sections,state.sweeps,change.endpoint)
    rebind_learn!(state.rebindings,record.frame,change.command,(record.outcome,);event=change.event)
    ordered_learn!(state.ordered,record.frame,change;menu)
    push!(state.reads,change.event,change.before)
    nothing
end

# Query a quotient only while all earlier answers on this projected input
# agree. Keep an empty effect distinct from a failure to find a witness.
function projected_effect(history,frame,command,values)
    isempty(values) && return nothing
    ignored=falses(size(frame))
    for (pos,value) in values
        value>=0 && (ignored[pos]=true)
    end
    h=size(frame,1)
    result=nothing
    support=String[]
    for t in history
        t.command==command && size(t.original)==size(frame) || continue
        all(i->ignored[i] || t.original[i]==frame[i],eachindex(frame)) || continue
        candidate=filter(e->!ignored[e[1]*h+e[2]+1],edits(t.original,t.result))
        !isnothing(result) && result!=candidate && return nothing
        result=candidate
        push!(support,t.event)
    end
    isnothing(result) ? nothing : (;edits=result,support)
end

function apply_rebinding(frame,body,proposal,equalize;held=RebindWrite[])
    # Opposed outputs are alternative models. Only compatible writes can
    # be considered shared support. Keep the prior and the final decision.
    claims=Dict((x,y)=>v for (_,x,y,_,v) in proposal)
    for (_,x,y,u,v) in held
        u==v==frame[y+1,x+1] && !haskey(claims,(x,y)) || error("inconsistent held member")
        claims[x,y]=v
    end
    common=Edit[e for e in body if haskey(claims,e[1:2])]
    pairs=Tuple{Int,Int}[(e[4],claims[e[1:2]]) for e in common]
    shared=isempty(pairs) ? BitVector() : equalize(pairs)
    length(shared)==length(pairs) || error("incomplete effect equalizer")
    joint=Edit[e for e in body if !haskey(claims,e[1:2])]
    append!(joint,common[shared])
    # Retain the old values on the equalizer. The chosen binding supplies
    # its own alternatives off it. Those edits are never marked confirmed.
    agreed=Set(e[1:2] for e in common[shared])
    for (_,x,y,prior,v) in proposal
        prior==frame[y+1,x+1] && v!=prior || error("incorrect rebind input")
        (x,y) in agreed || push!(joint,(x,y,prior,v))
    end
    joint,(;overlap=length(pairs),agreed=count(shared),opposed=common[.!shared])
end

function generated_endpoint(state,frame,command,body;equalize=local_equalizer,history=nothing)
    values,sweeps=sweep_predict(state.sweeps,frame,command,body;equalize)
    projected=projected_effect(state.sweeps.history,frame,command,values)
    bindings=NamedTuple[]
    reconciliation=nothing
    exterior=nothing
    sources=String[]
    family=isnothing(projected) ? family_prediction(state.rebindings,frame,command,values) : nothing
    if !isnothing(family)
        body,reconciliation,exterior=family_commit(frame,family,body,values,bindings,equalize,state.rebindings.records)
    elseif !isnothing(projected)
        body=projected.edits
        sources=projected.support
    else
        held=RebindWrite[]
        proposal=rebind_predict(state.rebindings,frame,command;trace=bindings,equalize,held,requested=body,clock=values)
        if !isempty(proposal) || !isempty(held)
            body,reconciliation=apply_rebinding(frame,body,proposal,equalize;held)
            exterior=link_exterior(state.rebindings,frame,command,values,bindings)
            if !isnothing(exterior)
                # Repeatedly observed closed effects are an alternative to
                # inherited hypotheses about unrelated parts of the screen.
                # Preserve the master group's entire joint decision.
                body=Edit[Base.tail(e) for b in bindings if b.kind==:linked &&
                    b.status==:issued for e in b.edits]
            end
        end
    end
    body,section=section_effect(state.sections,state.sweeps,frame,command,values,body;equalize)
    block=nothing
    if isnothing(section) && isnothing(projected) && isnothing(exterior)
        body,block=block_effect(state.blocks,state.sweeps,frame,command,values,body;equalize)
    end
    footprint=nothing
    if isnothing(section) && isnothing(block) && isnothing(exterior)
        body,footprint=footprint_effect(state.footprints,state.sweeps,frame,command,values,body;equalize)
    end
    contact=nothing
    if isnothing(section) && isnothing(block) && isnothing(exterior) && isnothing(footprint)
        body,contact=contact_effect(state.contact,state.sweeps,frame,command,values,body;equalize)
        !isnothing(contact) && contact.mode==:idle && empty!(values)
    end
    orient=nothing
    if isnothing(contact) && isnothing(footprint) && isnothing(section) && isnothing(block) && isnothing(exterior)
        body,orient=orientation_effect(state.orient,state.sweeps.history,frame,command,values,body;equalize)
    end
    pair=nothing
    if isnothing(orient) && isnothing(footprint) && isnothing(section) && isnothing(exterior) && isnothing(block)
        body,pair=coupled_effect(state.pair,state.sweeps.history,frame,command,values,body;equalize)
        !isnothing(pair) && !isnothing(pair.pause) && empty!(values)
    end
    heading=nothing
    # A model with a measured pose-and-scale domain can turn in place.
    # Its holds must not be overwritten by a pure heading translation.
    # A projected input can recur at a different phase of an independent front.
    if isnothing(state.rebindings.facing) && (isnothing(projected) || !isnothing(section)) &&
            isnothing(contact) &&
            !any(b->b.status==:issued && b.kind ∉ (:stencil,:motion),bindings) &&
            isnothing(pair) && isnothing(orient) && isnothing(footprint) && isnothing(exterior) && isnothing(block)
        body,heading=heading_effect(state.heading,state.sweeps.history,frame,command,values,body;equalize,section,bank=state.sections)
    end
    command[1]==6 && exchange_meter!(values,sweeps,frame,bindings,body)
    endpoint=sweep_apply(frame,body,values)
    transfer=nothing
    # Unchanged projection evidence excludes the sweep itself. Reconcile
    # that external prediction with the action-specific residual evidence.
    if all(isnothing,(exterior,section,block,footprint,contact,orient,pair,heading))
        endpoint,transfer=common_transfer(history,frame,command,endpoint;equalize)
    end
    endpoint,(;sweeps,bindings,reconciliation,exterior,section,block,footprint,
        contact,orient,pair,heading,transfer,projected=sources)
end

# Keep the original phase predictions and their paid evidence. Only a
# surviving confirmed write can retain its old qualification. Newly generated
# outcomes are hypotheses until their independent receipts are checked.
function generated_forecast(state,memory,frame,command,common;equalize=local_equalizer)
    context=context_forecast(state.archive,memory,frame,command,falses(size(frame)))
    combination=joint_prediction(context.prediction,common)
    combined=apply_common(context.prediction,common;decision=combination)
    body=Edit[Base.tail(e) for e in combined.edits if first(e)==0]
    endpoint,programs=generated_endpoint(state,frame,command,body;equalize,history=memory.history)
    net=Set((0,e...) for e in endpoint)
    retained=filter(e->e in net,combined.confirmed)
    combined_net=Set((0,e...) for e in body)
    proposed=sort!(collect(setdiff(net,combined_net)))
    removed=sort!(collect(setdiff(combined_net,net)))
    changes=sort!(vcat(filter(e->first(e)!=0,combined.edits),collect(net)))
    reads=first(command)==7 ? combined.reads : sort!(collect(union(state.reads,combined.reads)))
    prediction=merge(combined,(;edits=changes,reads,confirmed=retained,
        predicted=length(net),proven=length(retained),expects_empty=isempty(net) && combined.expects_empty))
    candidate=family_order(state,frame,command,endpoint,programs)
    ordered=ordered_predict(state.ordered,frame,command,endpoint,prediction.expects_empty,programs.sweeps;candidate)
    trace=(;version=2,combination,programs,ordered,proposed,removed,
        witnesses=context.transfer.witnesses,spatial=context.context.spatial.sources,
        added=length(context.context.spatial.added),disputed=context.context.disputed)
    (;prediction,trace,context,combined)
end
