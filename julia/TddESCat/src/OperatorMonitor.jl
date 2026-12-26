# Calibration is for a final image change, never an estimate of level
# progress. Counters are local to a continuous confirmed prefix. A rate
# with no denominator is absent, even if the program has a point forecast.
const OPERATOR_MONITOR_VERSION=1

include("OperatorProjection.jl")
include("OperatorRegulation.jl")
include("RegulationExperiments.jl")

mutable struct OperatorMonitor
    head::Union{Nothing,String}
    counts::Dict{Tuple{Int,String},Tuple{Int,Int}}
    recent::Vector{NamedTuple}
    prefix::Vector{NamedTuple}
end
OperatorMonitor(head,counts,recent)=OperatorMonitor(head,counts,recent,NamedTuple[])
OperatorMonitor()=OperatorMonitor(nothing,Dict(),NamedTuple[])

function operator_signal(contract)
    contract.status=="forecast" || return contract.status
    clock=all(p->p.kind in ("clock","strip"),contract.parts)
    held=all(p->isempty(p.writes),contract.parts)
    return clock ? (held ? "clock_held" : "clock_advanced") : held ? "held" : "writes"
end

function monitor_rate(memory,before,id,signal)
    memory.head==before || return nothing
    n,k=get(memory.counts,(id,signal),(0,0))
    return iszero(n) ? nothing : (;observations=n,changes=k)
end

function freeze_operator_judgment(memory,contract)
    id=contract.command[1]
    signal=operator_signal(contract)
    history=monitor_rate(memory,contract.before,id,"")
    conditioned=monitor_rate(memory,contract.before,id,signal)
    return (;version=OPERATOR_MONITOR_VERSION,contract.before,contract.command,signal,history,conditioned)
end

function operator_loss(rate,changed)
    (isnothing(rate) || isnothing(changed)) && return nothing
    return (numerator=(rate.changes-rate.observations*Int(changed))^2,denominator=rate.observations^2)
end

function settle_operator_judgment(frozen,verdict,pattern,action)
    frozen.version==OPERATOR_MONITOR_VERSION && frozen.before==pattern.before &&
        frozen.command==action_key(action) && verdict.event==pattern.event ||
        error("Detached operator judgment")
    comparable=!isnothing(verdict.changed) && frozen.command[1] in 1:6
    changed=comparable ? !iszero(verdict.changed) : nothing
    # A complete witness for the final frame is not a witness for the
    # intervening phases. If there were additional writes, retain them.
    edits=comparable ? sum(w->length(w.edits)÷4,pattern.windows;init=0) : nothing
    quiet=comparable && verdict.status=="supported" && edits==verdict.changed &&
        frozen.signal in ("clock_advanced","clock_held","held")
    result=(;frozen...,verdict.event,status=verdict.status,changed,edits,quiet,
        history_loss=operator_loss(frozen.history,changed),
        conditioned_loss=operator_loss(frozen.conditioned,changed))
    if hasproperty(frozen,:ports)
        result=merge(result,(projection_loss=projected_loss(frozen.projection,changed),))
    end
    return hasproperty(frozen,:regulation) ?
        merge(result,(regulation_result=regulatory_result(frozen.regulation,changed),)) : result
end

function observe_operator!(memory,feedback;regulation_test=nothing)
    mark_cognitive_write!(:operator_monitor)
    if memory.head!=feedback.before || isnothing(feedback.changed)
        empty!(memory.counts)
        empty!(memory.recent)
        empty!(memory.prefix)
    end
    memory.head=feedback.event
    isnothing(feedback.changed) && return
    for key in ((feedback.command[1],""),(feedback.command[1],feedback.signal))
        n,k=get(memory.counts,key,(0,0))
        memory.counts[key]=(n+1,k+Int(feedback.changed))
    end
    length(memory.recent)>=2 && popfirst!(memory.recent)
    push!(memory.recent,feedback)
    if hasproperty(feedback,:ports)
        length(memory.prefix)>=PUBLIC_DIAGNOSIS_INTERVAL && popfirst!(memory.prefix)
        row=(;feedback.event,feedback.command,feedback.ports,feedback.changed,preference=regulatory_trial(feedback))
        candidate=regulation_candidate(feedback)
        isnothing(candidate) || (row=merge(row,(regulation_candidate=candidate,)))
        if !isnothing(regulation_test)
            regulation_test.event==feedback.event && regulation_test.changed==feedback.changed ||
                error("Regulation study read a different event")
            if regulation_test.outcome in (:alternative,:reference,:tie)
                regulation_test.group==feedback.event || error("Dependent regulation update")
                row=merge(row,(regulation_test=(;regulation_test.event,regulation_test.scope,regulation_test.outcome),))
            end
        end
        push!(memory.prefix,row)
    else
        empty!(memory.prefix)
    end
end

# A pair of paid, correctly predicted, distinct point interventions which
# only exposed a strip (or left every frame fixed) supplies a contrast.
# It does not establish that every point or future click is ineffective.
function operator_probe(memory,before,id)
    memory.head==before && 1<=id<=5 && length(memory.recent)==2 || return nothing
    a,b=memory.recent
    a.command[1]==b.command[1]==6 && a.command!=b.command && a.quiet && b.quiet &&
        a.event==b.before && b.event==before || return nothing
    witness(r)=(;r.event,r.command,r.signal,r.edits)
    return (;version=1,source=[witness(a),witness(b)],history=monitor_rate(memory,before,id,""))
end

# A clock can explain a historical edit only inside its demonstrated suffix.
# Rebuild the actual write set instead of adding strip areas. Different
# candidates can describe the very same pixels.
function operator_residual(row,clocks,offset)
    isempty(row.edits) && return 0
    covered=Set{ResponseWrite}()
    for p in clocks
        offset<=length(p.loss) || continue
        n=p.loss[end-offset+1]
        iszero(n) && continue
        face=response_face(p.box,p.edge)
        get(row.ticks,face,nothing)==(n,p.color) || continue
        x,y,w,h=strip_box(row.left.faces[face],p.edge,n)
        for u in x:x+w-1,v in y:y+h-1
            push!(covered,(u,v,p.box[5],p.color))
        end
    end
    return count(w->w ∉ covered,row.edits)
end

# There is no positive evidence of progress here. A truly new command
# can add information, as can a previous intervention with an observed
# effect beyond the common clock. A paid hold still belongs to the normal
# schedule but it does not displace a new point experiment on its own.
function operator_contrast(rows,clocks,id,history)
    count_expected=isnothing(history) ? 0 : history.observations
    reviewed=0
    witness=nothing
    for (offset,row) in enumerate(Iterators.reverse(rows))
        row.command[1]==id || continue
        reviewed+=1
        residual=operator_residual(row,clocks,offset)
        extra=isnothing(row.pattern) ? nothing :
            sum(w->length(w.edits)÷4,row.pattern.windows;init=0)-row.changes
        if residual>0 || !isnothing(extra) && extra>0
            witness=(event=row.event_id,residual,extra)
            break
        end
    end
    reason=!isnothing(witness) ? "observed_contrast" : reviewed!=count_expected ?
        "incomplete_prefix" : iszero(reviewed) ? "untried" : "no_observed_contrast"
    return (;reviewed,witness,reason,eligible=reason in ("observed_contrast","untried"))
end

primitive_probe_version(config,frozen)=Int(!frozen && !isnothing(config.planning) &&
    get(config.planning,"autonomous",false) && !haskey(config.planning,"goal"))

# A menu without coordinates can still offer a measured landing or
# intersection. Do not introduce extra votes for unmeasured primitives.
function primitive_experiments(memory,monitor,obs,ranked,attempts,ordinal,trials,before,index;timing=false)
    ids=sort!(unique(id for id in obs.available_actions if 1<=id<=5))
    ordinary=filter(r->r.action["id"] in ids,ranked)
    options=primitive_alternatives(memory,obs,ordinary,attempts,ordinal;ordinary_only=true)
    offered=sort!([p.action["id"] for p in options])
    delays=(;ranked=ordinary,schedule=memory.primitive_schedule,level=obs.levels_completed,ordinal)
    bind_operator_probes!(options,monitor,before;trials,frame=last(obs.frames),index,delays,clicks=false,timing)
    filter!(p->hasproperty(p,:motion_probe) || (hasproperty(p,:operator_probe) &&
        (hasproperty(p.operator_probe,:sweeps) || hasproperty(p.operator_probe,:timing))),options)
    evidence=(;version=timing ? 2 : 1,ordinal,menu=ids,scheduled=offered,
        presented=sort!([p.action["id"] for p in options]))
    return (;options,evidence)
end

function bind_operator_probes!(offers,memory,before;trials=nothing,frame=nothing,index=nothing,delays=nothing,clicks=true,timing=false)
    eligible(p)=p.reason=="sample_action_alternative" && isnothing(p.goal) && 1<=p.action["id"]<=5
    if clicks && !isnothing(trials)
        bind_form_probes!(offers,trials,before,frame)
        bind_placement_probes!(offers,trials,before,frame,index)
    end
    offered=Set(p.action["id"] for p in offers if eligible(p))
    # Keep the ordinary schedule intact. Only a newly measured contact
    # comparison may request a deferred primitive from the legal menu.
    pending=Dict{Int,NamedTuple}()
    if !isnothing(delays) && !isnothing(trials) && length(trials)>=2
        for row in delays.ranked
            id=row.action["id"]
            1<=id<=5 && id ∉ offered || continue
            repeats,due=get(delays.schedule,(delays.level,id),(0,0))
            delays.ordinal<due || continue
            pending[id]=(;row.action,repeats,due)
        end
    end
    isempty(offered) && isempty(pending) && return
    rows=clocks=frontiers=sweeps=temporal=nothing
    if !isnothing(trials) && length(trials)>=2
        available=isempty(pending) ? offered : union(offered,keys(pending))
        prefix=response_sources(trials,before,(first(available),-1,-1);all_commands=true)
        rows=response_timeline(trials,prefix,index)
        current=response_index!(index,frame)
        sweeps=sweep_probes(rows,frame,current,available)
        if timing && !clicks
            # A timing comparison never releases a deferred primitive
            # and never displaces an existing contact measurement.
            temporal=timing_probes(rows,frame,current,setdiff(offered,keys(sweeps)))
        end
        for id in sort!(collect(keys(pending)))
            haskey(sweeps,id) && all(s->hasproperty(s,:contact),sweeps[id]) || continue
            p=pending[id]
            push!(offers,(;p.action,probe=:primitive,candidate=nothing,goal=nothing,fallback=nothing,
                reason="sample_action_alternative"))
            push!(offered,id)
        end
        frontiers=motion_probes(rows,frame,current,offered)
    end
    for (i,p) in pairs(offers)
        eligible(p) || continue
        id=p.action["id"]
        if !isnothing(frontiers) && haskey(frontiers,id)
            p=offers[i]=merge(p,(motion_probe=frontiers[id],))
        end
        if !isnothing(sweeps) && haskey(sweeps,id)
            history=monitor_rate(memory,before,id,"")
            probe=(;version=3,history,sweeps=sweeps[id])
            if haskey(pending,id)
                (;repeats,due)=pending[id]
                probe=merge(probe,(version=4,release=(;repeats,due,delays.ordinal)))
            end
            offers[i]=merge(p,(operator_probe=probe,))
            continue
        end
        if !isnothing(temporal) && haskey(temporal,id)
            probe=(;version=5,history=monitor_rate(memory,before,id,""),timing=temporal[id])
            offers[i]=merge(p,(operator_probe=probe,))
            continue
        end
        probe=operator_probe(memory,before,id)
        isnothing(probe) && continue
        if !isnothing(trials)
            if isnothing(rows)
                prefix=response_sources(trials,before,(id,-1,-1);all_commands=true)
                rows=response_timeline(trials,prefix,index)
            end
            isnothing(clocks) && (clocks=forecast_clocks(rows,frame,response_index!(index,frame)))
            contrast=operator_contrast(rows,clocks,id,probe.history)
            probe=merge(probe,(;version=2,contrast))
        end
        offers[i]=merge(p,(operator_probe=probe,))
    end
end

# If the repeated trigger has a separate endpoint question, preserve
# its turn. Only an ordinary click turn may be used for this experiment.
function contact_reopen(offers,ready,ordinal;scope_rotation_version=0)
    isnothing(ordinal) && return String[]
    domain=filter(p->p.question in ready,offers)
    scopes=sort!(unique(p.comparison_scope for p in domain))
    rotate_scopes!(scopes,domain,scope_rotation_version)
    current=scopes[mod1(ordinal+1,length(scopes))]
    trigger=nothing
    for p in domain
        p.control && return String[]
        if p.source==:endpoint && p.reason=="test_endpoint_transform" && !hasproperty(p,:endpoint_repetition)
            p.comparison_scope!=current || return String[]
            isnothing(trigger) || trigger==p.action["id"] || return String[]
            trigger=p.action["id"]
        elseif hasproperty(p,:common_probe) || !ordinary_click(p)
            return String[]
        end
    end
    allowed=String[]
    for p in offers
        (p.question in ready || p.control || !hasproperty(p,:operator_probe)) && continue
        tests=get(p.operator_probe,:sweeps,())
        !isempty(tests) && all(t->hasproperty(t,:contact) && !isnothing(t.landing) &&
            t.trigger==trigger && p.action["id"]!=t.trigger,tests) && push!(allowed,p.question)
    end
    return sort!(unique!(allowed))
end

ordinary_click(p)=p.source==:intervention && !p.control && p.reason=="probe_visible_object" &&
    p.action["id"]==6 && !hasproperty(p,:permutation_probe) && !hasproperty(p,:pulse_probe) &&
    !hasproperty(p,:slot_probes)

# Reopen only already scheduled, otherwise eligible primitives. No new
# action may interrupt a protected question, a paid continuation or a
# spatial trial. On the remaining tied alternatives prefer the ones with
# fewer real samples, without treating an unknown outcome as a success.
function operator_reopen(offers,ready;ordinal=nothing,scope_rotation_version=0)
    isempty(ready) && return String[]
    best=typemax(Int)
    extra=String[]
    directed=String[]
    for p in offers
        if p.question in ready
            if hasproperty(p,:common_probe) || !ordinary_click(p)
                p.source==:endpoint && p.reason=="test_endpoint_transform" || return String[]
                return contact_reopen(offers,ready,ordinal;scope_rotation_version)
            end
        elseif hasproperty(p,:operator_probe)
            if hasproperty(p.operator_probe,:sweeps)
                push!(directed,p.question)
                continue
            end
            hasproperty(p.operator_probe,:contrast) && !p.operator_probe.contrast.eligible && continue
            h=p.operator_probe.history
            n=isnothing(h) ? 0 : h.observations
            n>best && continue
            if n<best
                best=n
                empty!(extra)
            end
            push!(extra,p.question)
        end
    end
    return sort!(unique!(isempty(directed) ? extra : directed))
end

# Price only the additional commands actually selected by a frozen
# comparison. Repeated alternatives share one prediction. A change of
# question with the same command does not need a new operator call.
function review_forecasts(memory,contract,arb,trials,frame,index;previous_repaint=nothing,domain_excluded=())
    isnothing(arb) && return nothing
    comparison=response_field(arb,:comparison)
    choice=response_field(arb,:choice)
    decisions=NamedTuple[]
    alternatives=NamedTuple[]
    function consider(cause,base,reported)
        selected=response_field(choice,:question)
        question=response_field(base,:question)
        action=response_field(base,:action)
        key=action_key(action)
        action_key(response_field(choice,:action))==contract.command || error("Detached reviewed command")
        changed=key!=contract.command
        if !isnothing(reported)
            changed===response_field(reported,:changed_command) &&
                (question!=selected)===response_field(reported,:changed_question) ||
                error("Changed action comparison")
        end
        slot=0
        if changed
            found=findfirst(p->p.prediction.command==key,alternatives)
            if isnothing(found)
                prediction=measured_response_operator(trials,contract.before,frame,action,index;previous_repaint,domain_excluded)
                judgment=freeze_operator_judgment(memory,prediction)
                push!(alternatives,(;prediction,judgment,unissued_outcome=nothing))
                slot=length(alternatives)
            else
                slot=found
            end
        end
        push!(decisions,(;cause,question,selected,slot))
    end
    if !isnothing(comparison)
        for cause in (:operational_experiment,:common_experiment,:permutation_experiment,:slot_experiment,:pulse_experiment,:form_experiment,:placement_experiment)
            experiment=response_field(comparison,cause)
            isnothing(experiment) || consider(string(cause),response_field(experiment,:without),experiment)
        end
    end
    history=response_field(arb,:window_history_review)
    if !isnothing(history)
        response_field(response_field(history,:selected),:action)==response_field(choice,:action) &&
            response_field(response_field(history,:selected),:question)==response_field(choice,:question) ||
            error("History experiment selected a different intervention")
        consider("window_history_review",response_field(history,:original),nothing)
        iszero(last(decisions).slot) && error("History experiment left the command unchanged")
    end
    isempty(decisions) && return nothing
    count_work!("operator_review_comparisons",length(decisions))
    count_work!("operator_review_alternatives",length(alternatives))
    return (;version=1,decisions,alternatives)
end

function paired_operator_judgment(memory,contract,comparison,trials,frame,index;arbitration=nothing,previous_repaint=nothing,domain_excluded=())
    result=freeze_operator_judgment(memory,contract)
    reviews=review_forecasts(memory,contract,arbitration,trials,frame,index;previous_repaint,domain_excluded)
    isnothing(reviews) || (result=merge(result,(;reviews)))
    motion=get(something(comparison,(;)),:motion_experiment,nothing)
    if !isnothing(motion)
        previous=measured_response_operator(trials,contract.before,frame,motion.without.action,index;previous_repaint,domain_excluded)
        previous.command!=contract.command && motion.changed_command || error("Unchanged motion experiment")
        alternative=(;prediction=previous,judgment=freeze_operator_judgment(memory,previous),unissued_outcome=nothing)
        result=merge(result,(without_motion=alternative,))
    end
    exp=get(something(comparison,(;)),:operator_experiment,nothing)
    isnothing(exp) && return result
    # This is a pure prediction on the original input, with no simulated
    # receipt and no write to the learning or service ledgers.
    original=measured_response_operator(trials,contract.before,frame,exp.without.action,index;previous_repaint,domain_excluded)
    original.command!=contract.command && exp.changed_command || error("Unchanged observation experiment")
    return merge(result,(without=freeze_operator_judgment(memory,original),without_operator=original,unissued_outcome=nothing))
end
