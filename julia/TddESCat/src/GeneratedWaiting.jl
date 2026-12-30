# A receipt monitor has no action field, dispatch offer or continuation right.
# The first command is supplied only after the original ballot has closed.
function waiting_use(d,frame,protected)
    e=d.e
    (e.phase==0 && e.prior!=e.value && !isempty(d.wanted)) || return nothing
    all(p->at(frame,p...)==e.value,e.members) && return nothing
    any(c->c[1:2] in e.members && c[3]!=e.value,protected) && return nothing
    held=sort!(unique([d.holds;protected]))
    all(c->visible(frame,c),held) && allunique(c[1:2] for c in [d.wanted;held]) || return nothing
    (;kind="prepare",program=e.id,goals=d.wanted,holds=held,consumer=d.caller,
      output=Clause[(p...,e.value) for p in e.members])
end

function waiting_receipt(mode,route,selected,d,use,refs,active,frame)
    groups=[active.groups[r] for r in refs]
    initial=semantic_hash([size(frame),vec(frame)])
    body=(;route.before,selected,mode,use,refs,groups,initial,route.reads,prior=d.e.prior,authority=false)
    merge(body,(;ticket=semantic_hash(body)))
end

function passive_bind(active,d)
    roles=Tuple{Command,Vector{String}}[(d.caller,d.e.sources)]
    for w in get(d.e,:guard_witnesses,())
        push!(roles,(d.caller,[w.counterexample]))
    end
    purpose_independence(active,roles)
end

# The same call, missing inputs and holds have the same predecessor relation,
# even if two possible output colours are being tested. Keep each proposed
# terminal value and each consumer proof distinct. Never rerun the CAP join.
function waiting(route,requirements,frame,observations,groups,selected::Command,remaining;
        withdrawn=Set{String}())
    selected in route.menu || error("Unissued first command")
    (remaining>1 && !isempty(observations) && !isempty(requirements)) || return nothing
    route.rebind.status=="withdrawn" && return nothing
    domain=Set(route.reads)
    (route.before in domain && isempty(intersect(domain,withdrawn))) || return nothing
    reserved=!isnothing(route.offer) && route.offer.kind=="prepare" ? route.offer.plan.holds : Clause[]
    all(c->visible(frame,c),reserved) || return nothing
    active=purpose_evidence(purpose_context(groups,reserved),domain,observations)
    isempty(active.groups) && return nothing
    reads=Set{String}()
    demands=tables(requirements,route.before,frame,Set(route.menu),reads;need=true)
    issubset(reads,domain) || error("Demand outside the original domain")
    basis=Dict((p.caller,p.wanted,p.holds)=>p for p in route.plans)
    producer=Dict(first(r.commands)=>i for (i,r) in pairs(route.predictions))
    index=nothing
    passive=conditional=nothing
    for r in demands,e in r.effects
        d=antecedent(frame,only(r.commands),e)
        use=waiting_use(d,frame,reserved)
        isnothing(use) && continue
        if isnothing(passive) && isnothing(conditional)
            refs=passive_bind(active,d)
            isnothing(refs) || (passive=(;d,use,refs))
        end
        plan=get(basis,(d.caller,d.wanted,d.holds),nothing)
        isnothing(plan) && continue
        for i in sort!(Int[producer[c] for c in plan.candidates if haskey(producer,c)])
            cmd=first(route.predictions[i].commands)
            certain=cmd in plan.universal
            certain || (isnothing(conditional) && cmd in plan.unknown && cmd ∉ plan.possible) || continue
            isnothing(index) && (index=support_index(route.predictions))
            table=index.by_point[i]
            protected_inputs(table,reserved) || continue
            p=(;command=cmd,effect=e,plan)
            if certain
                refs=completion_basis(p,table,active)
                isnothing(refs) || return waiting_receipt("universal",route,selected,d,use,refs,active,frame)
            else
                proof=conditional_basis(p,table,active,frame,observations,domain,reserved)
                isnothing(proof) || (conditional=(;d,use,proof.refs))
            end
        end
    end
    chosen=isnothing(conditional) ? passive : conditional
    isnothing(chosen) && return nothing
    name=isnothing(conditional) ? "passive" : "conditional"
    waiting_receipt(name,route,selected,chosen.d,chosen.use,chosen.refs,active,frame)
end

function revisit_wait(wait,previous,resulting,forecast,remaining;withdrawn=Set{String}(),ticket)
    raw=resulting.event
    event=raw["event_id"]
    after=resulting.observation
    prior=previous.observation
    use=wait.use
    result(status)=(;event,consumer=use.consumer,status,ready=status=="natural",authority=false)
    (ticket==wait.ticket==semantic_hash(Base.structdiff(wait,(;ticket))) &&
        !wait.authority && wait.before==previous.event["event_id"]==raw["before_ref"] &&
        wait.initial==semantic_hash([size(last(prior.frames)),vec(last(prior.frames))]) &&
        wait.selected==action_key(after.action) && raw["action"]==after.action &&
        raw["completion"]=="confirmed" && event ∉ wait.reads && event==forecast.before) ||
        return result("expired")
    receipt_query_boundary(prior,after).history==:continuous || return result("boundary")
    remaining>0 || return result("budget")
    allowed=Set(forecast.reads)
    (event in allowed && issubset(wait.reads,allowed) && isempty(intersect(withdrawn,allowed))) ||
        return result("withdrawn")
    (forecast.command==use.consumer && admissible(use.consumer,after)) || return result("unavailable")
    all(visible(f,c) for f in after.frames for c in use.holds) || return result("violated")
    frame=last(after.frames)
    all(c->visible(frame,c),use.goals) || return result("refuted")
    all(c->visible(frame,c),use.output) && return result("satisfied")
    members=Point[c[1:2] for c in use.output]
    expected=(;id=use.program,members,phase=0,wait.prior,value=last(first(use.output)))
    for e in forecast.effects
        (e.phase==0 && e.members==members) || continue
        validate(e,frame,allowed)
        return result(rebind_effect(expected,e).status)
    end
    result("missing")
end
