# A learned departure predicts two things at once: that the old value
# leaves, and what will then be visible. Compare the second assertion with
# an independent temporal reading. Retain the initial claim for refutation.
function release_program(p)
    v=get(p,:transport_version,0)
    v===3 || (v in (4,5) && !only(p.readers).arrival)
end

# Per invocation. The latest linked predecessor is the only legal way to
# extend this stack. Positions sharing an interval pay once for its links.
mutable struct ReleaseHistory
    sources::Vector{String}
    inspected::Int
    blocked::Bool
end

function release_link!(h,ctx,depth)
    h.blocked && return nothing
    (;trials,extent,invalid)=ctx
    depth>length(trials) && return nothing
    t=trials[end-depth+1]
    depth<length(h.sources) && return t
    depth==length(h.sources) || error("Skipped a release predecessor")
    s=t.sample
    p=isnothing(t.effects) ? nothing : t.effects.pattern
    if isnothing(p) || p.event!=s.event_id || p.before!=s.before_id || s.event_id!=last(h.sources) ||
            !(1<=s.action<=6) || t.action["id"]!=s.action || s.event_id in invalid || s.before_id in invalid ||
            s.before_id in h.sources || size(s.before)!=extent || size(s.after)!=extent ||
            !eligible_history(p,s.action,extent)
        h.blocked=true
        return nothing
    end
    push!(h.sources,s.before_id)
    return t
end

# Demand only predecessors up to the most recent change of this position.
# (0,-1) means that the available history never displayed a different value.
function release_before!(h,ctx,offset,x,y,old)
    for depth in offset+1:length(ctx.trials)
        t=release_link!(h,ctx,depth)
        isnothing(t) && break
        h.inspected+=1
        s=t.sample
        if s.after[y+1,x+1]!=old
            h.blocked=true
            break
        end
        prior=Int(s.before[y+1,x+1])
        prior==old || return (depth,prior)
    end
    return (0,-1)
end

# Only pay for induction if both readings actually disagree. Use only
# the definition's training events. Compare every changed site of that
# source colour at the relevant phase, including different replacements.
function fit_release_read!(h,ctx,image)
    p=image.program
    events=String[]
    matches=0
    index=length(image.sources)
    for depth in 1:length(ctx.trials)
        t=release_link!(h,ctx,depth)
        isnothing(t) && break
        s=t.sample
        src=image.sources[index]
        s.event_id==src.event || continue
        s.before_id==src.before && action_key(t.action)==image.binding.command ||
            error("Mismatched release training source")
        pattern=t.effects.pattern
        edits=receipt_endpoint_edits(pattern)
        selected=isnothing(p.phase.index) ? last(edits) : edits[p.phase.index+1]
        hit=false
        for ((x,y),value) in sort!(collect(effect_cell_changes(selected));by=first)
            s.before[y+1,x+1]==p.old || continue
            d,observed=release_before!(h,ctx,depth,x,y,p.old)
            h.blocked && break
            d==0 && continue
            observed==value || return (;status="refuted",events,matches,
                counterexample=(;event=s.event_id,x,y,observed,value,depth=d))
            hit=true
            matches+=1
        end
        h.blocked && break
        hit && push!(events,s.event_id)
        index-=1
        index==0 && break
    end
    index==0 || (h.blocked=true)
    status=h.blocked ? "blocked" : length(events)>=2 ? "competing" : "insufficient"
    return (;status,events,matches,counterexample=nothing)
end

function read_release(input,image,cells,history)
    p=image.program
    ctx=(;history.trials,history.invalid,input.scope.extent)
    h=ReleaseHistory(String[input.scope.before],0,input.scope.before in ctx.invalid)
    reads=Tuple{Int,Int}[]
    mismatch=false
    for (x,y,_) in cells
        effect_pixel(input,x,y)==p.old || error("Changed preimage before release")
        depth,prior=release_before!(h,ctx,0,x,y,p.old)
        push!(reads,(depth,prior))
        mismatch|=depth>0 && prior!=p.value
        h.blocked && break
    end
    if mismatch && !h.blocked
        fit=fit_release_read!(h,ctx,image)
    else
        fit=(;status=h.blocked ? "blocked" : "unopposed",events=String[],matches=0,counterexample=nothing)
    end
    return (;h.sources,h.inspected,reads,fit)
end

function contribute_release!(rows,part,reading)
    reading.fit.status=="blocked" && return
    reading.fit.status=="competing" || return
    for ((x,y,_),(depth,prior)) in zip(part.cells,reading.reads)
        depth>0 && prior!=part.value || continue
        source=string(part.definition,"/history/",reading.sources[depth])
        push!(rows,(x,y,prior,source))
    end
end

release_open(p)=haskey(p,:release) && p.release.fit.status in ("blocked","competing")

# An interrupted ticket can outlive the authority of an intermediate
# event. Rebuild the affected calls against the current archive, including
# the direction, original cells, both options, and every intervening link.
function check_release_calls(knowledge,entry,menu;admitted_only=false)
    rows=knowledge.constructions.effect_images
    records=Dict((r.image.binding.command,r.image.definition)=>r for r in values(rows))
    length(rows)==length(records) || error("Ambiguous effect binding")
    index=knowledge.dependencies
    history=(;knowledge.trials,index.invalid)
    for call in menu.calls
        parts=call.response.trace.parts
        selected=[records[(call.command,p.definition)] for p in parts]
        allunique(p.definition for p in parts) || error("Repeated effect charge")
        all(r->effect_method_current(index,r),selected) || error("Stale release sources")
        all(p.admission==(isnothing(r.admission) ? nothing : r.admission.id)
            for (p,r) in zip(parts,selected)) || error("Effect permission changed after binding")
        repair_probes=get(menu,:repair_version,0)===1
        if repair_probes
            admitted_only || error("Repair without phase admission checks")
            candidate=phase_offer_state(knowledge.constructions,call.command,selected,call.response,
                menu.commands,menu.experiment,admitted_only,true)
            candidate.call==call || error("Changed repair witnesses or offer")
        elseif haskey(call,:repairs)
            error("Unexpected repair experiment")
        end
        timed=any(r->release_program(r.image.program),selected)
        timed || admitted_only || continue
        a,x,y=call.command
        action=a==6 ? Dict("id"=>a,"x"=>x,"y"=>y) : Dict("id"=>a)
        input=freeze_effect_input(entry,action)
        if !timed && !haskey(call,:repairs)
            all(effect_surface(p)==effect_surface(r.image.program) && !haskey(p,:release)
                for (p,r) in zip(parts,selected)) || error("Changed effect surface")
            call.response.relations==phase_relations(input,parts,admitted_only) ||
                error("Unpaid phase contribution")
            continue
        end
        frozen=freeze_invented_response(input,selected;history,admitted_only)
        frozen==call.response || error("Changed release history or permissions")
        call.proposed && any(p->phase_bids(p,admitted_only) && release_open(p),parts) && error("Offering an unresolved release")
    end
end
