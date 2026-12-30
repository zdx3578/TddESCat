# The journal contains only issued receipts. Preparation and arbitration,
# including the replay with this supplier removed, are read-only.
Base.@kwdef mutable struct GeneratedRouteJournal
    last::String=""
    anchor::String=""
    live::Union{Nothing,NamedTuple}=nothing
    pending::Dict{String,NamedTuple}=Dict()
    stats::Dict{String,NamedTuple}=Dict()
    opportunities::Dict{String,NamedTuple}=Dict()
    failed::Dict{String,String}=Dict()
    returned::Dict{Tuple{Command,Command,String},NamedTuple}=Dict()
    attempted::Dict{String,Int}=Dict()
    paid::Dict{String,Int}=Dict()
end
const Memory=GeneratedRouteJournal

function admissible(c,obs)
    first(c) in obs.available_actions && first(c)!=7 || return false
    1<=first(c)<=5 && c[2:3]==(-1,-1) && return true
    screen=first(c)==6 ? grid_to_screen((0,0),1,c[2:3],1) : nothing
    !isnothing(screen) && screen.point==c[2:3] &&
        checkbounds(Bool,last(obs.frames),c[3]+1,c[2]+1) || error("Unbound generated command")
    true
end
action(c)=first(c)==6 ? click_action(c[2:3]) : Dict("id"=>first(c))
at(f,x,y)=Int(f[y+1,x+1])
visible(f,(x,y,v))=at(f,x,y)==v
decision(c,e)=semantic_hash((c,e.members,e.phase,e.prior,sort!(unique(e.guards))))
support(e)=sort!(unique!(String[s for a in e.evidence for s in a.sources]))
function validate(e,frame,reads;need=false)
    !isempty(e.id) && !isempty(e.members) && allunique(e.members) && e.phase>=0 &&
        all(p->checkbounds(Bool,frame,p[2]+1,p[1]+1),e.members) &&
        !isempty(e.sources) && issubset(e.sources,reads) && sort(e.sources)==support(e) &&
        all(a->!isempty(a.sources) && allunique(a.sources),e.evidence) &&
        sort([e.value;e.rivals])==sort!([a.value for a in e.evidence]) &&
        allunique([e.value;e.rivals]) || error("Incomplete generated effect")
    conditions=Dict{Point,Int}(p=>e.prior for p in e.members)
    for (x,y,v) in e.guards
        checkbounds(Bool,frame,y+1,x+1) && get!(conditions,(x,y),v)==v ||
            error("Inconsistent generated guard")
    end
    need || all(at(frame,p...)==v for (p,v) in conditions) ||
        error("Generated effect bound to another observation")
    nothing
end

# Unseen clicks may have one and the same, immutable prediction table. Index
# that table once. Keep the complete command fibre, including its coordinates.
function tables(rows,before,frame,allowed,reads;need=false,observed=())
    seen=Set{Command}()
    shared=IdDict{Any,Int}()
    domains=IdDict{Any,Set{String}}()
    out=NamedTuple[]
    for row in rows
        c=row.command
        row.before==before && c ∉ seen || error("Wrong generated prefix or duplicate command")
        c in allowed || (need ? continue : error("Generated offer was never admitted"))
        push!(seen,c)
        domain=get!(domains,row.reads) do
            union!(reads,row.reads)
            Set(row.reads)
        end
        reusable=!need && c ∉ observed
        if reusable && haskey(shared,row.effects)
            t=out[shared[row.effects]]
            t.domain==domain || error("Different source domain for a shared prediction")
            push!(t.commands,c)
            continue
        end
        ids=Dict{String,NamedTuple}()
        effects=NamedTuple[]
        for e in row.effects
            validate(e,frame,domain;need)
            if haskey(ids,e.id)
                ids[e.id]==e || error("Ambiguous generated program")
                continue
            end
            push!(effects,e)
            ids[e.id]=e
        end
        push!(out,(;commands=Command[c],effects,domain))
        reusable && (shared[row.effects]=length(out))
    end
    out
end

function statistic(book,key)
    get(book.stats,key,(;closed=0,used=0,avoided=0,events=String[]))
end

# One observation can distinguish several readers, but it pays for just one
# future decision on this common domain. Equal duplicate observations are
# discarded before assigning weights. Overlapping supports are uncalibrated.
function experiment(book,c,e,cache)
    key=decision(c,e)
    haskey(book.pending,key) && return nothing
    evidence=sort(e.evidence;by=r->r.value)
    answers=[r.value for r in evidence]
    weights=Int[length(r.sources) for r in evidence]
    weighted=sum(weights)==length(e.sources)
    length(answers)>1 || return nothing
    n=length(e.members)
    risk=get!(cache,(n,weighted,Tuple(weights))) do
        losses=[Int[a==b ? 0 : n for b in answers] for a in answers]
        information(answers,losses;weights=weighted ? weights : nothing)
    end
    risk.changes || return nothing
    stat=statistic(book,key)
    chance=stat.closed==0 ? nothing : stat.used/stat.closed
    prior=isnothing(chance) || isnothing(risk.gain) ? nothing : chance*risk.gain
    # These are different estimates: prospective value of a reading and the
    # realised, signed change from first reuse. Never debit arbitrary time
    # costs in units of pixels.
    realised=stat.used==0 ? nothing : stat.avoided/stat.used
    (;key,command=c,id=e.id,answers,weights=weighted ? weights : nothing,risk,
        chance,expected=prior,realised,stat.closed,stat.used,stat.events)
end

function proposal(kind,command,e;plan=nothing,trial=nothing,opened=nothing)
    scope=semantic_hash((kind,command,e.members,e.guards,e.phase,e.prior,e.value,
        isnothing(plan) ? nothing : plan.caller))
    proof=semantic_hash((scope,e.sources,isnothing(plan) ? nothing : plan.sources))
    (;kind,command,scope,proof,effect=e,plan,trial,opened)
end

function offer_for(before,p)
    identity=("generated_route",p.command,p.scope)
    question=service_question_key(:effect_discrimination,identity)
    probe=(;question,before,p.command,p.kind,p.scope,p.proof,p.fresh)
    (;action=action(p.command),probe,identity)
end

# Calculate conditional value only on a common loss scale. Unpriced needs
# remain separate. Within a class, rotate paid scopes and prefer measured
# downstream impact. A bound next step has just one opportunity to execute.
function priority(book,p)
    # Multiplicity of available antecedents is not evidence of utility.
    # Distinct uses compete by actual service, never by step parity.
    service=get(book.paid,p.kind,0)
    attempted=get(book.attempted,p.scope,0)
    t=p.trial
    if !isnothing(t)
        negative=!isnothing(t.realised) && t.realised<0
        return (false,!negative,-service,-attempted,true,something(t.realised,0.0),
            something(t.expected,t.risk.gain,0.0),t.risk.groups)
    end
    # Prefer a jointly supported preparation over an unknown guard when the
    # consumer and remaining opportunities are otherwise equally available.
    (p.kind=="continue",true,-service,-attempted,false,0.0,0.0,
        Int(p.command in p.plan.universal))

end

function prepare(book,obs,before,commands,forecasts,requirements,remaining;invalid=Set{String}(),
        observations=(),assess_returns=false,purpose=nothing,assess_value=false,review_sources=false)
    assess_value && (assess_returns || !isnothing(purpose)) &&
        error("Diagnostic routes cannot request production ranking")
    menu=unique(Command[c for c in commands if admissible(c,obs)])
    allowed=Set(menu)
    frame=last(obs.frames)
    domain=Set{String}()
    observed=review_sources ? Set(s.command for s in observations) : ()
    predictions=tables(forecasts,before,frame,allowed,domain;observed)
    demands=tables(requirements,before,frame,allowed,domain;need=true)
    experiments=NamedTuple[]
    plans=NamedTuple[]
    offered=NamedTuple[]
    rebind=(;status="absent")
    joins=(;demands=0,reachable=0,paths=0,conflicts=0,unknown=0)
    valid=isempty(intersect(domain,invalid))
    if valid && remaining>0 && obs.state=="NOT_FINISHED"
        rebind=continue_plan!(offered,book,predictions,before,frame,allowed,invalid)
        if remaining>1
            cache=Dict{Any,NamedTuple}()
            for r in predictions, e in r.effects
                isempty(e.rivals) && continue
                # Equivalent readings compete once. Keep the representative
                # that survived the original ranking and its full coordinates.
                c=first(r.commands)
                t=experiment(book,c,e,cache)
                isnothing(t) && continue
                push!(experiments,t)
                push!(offered,proposal("experiment",c,e;trial=t))
            end
            joins=build_plans!(plans,offered,predictions,demands,frame;
                observations=review_sources ? observations : nothing)
        end
    elseif !valid
        empty!(predictions)
        empty!(domain)
        rebind=(;status="withdrawn")
    end
    filter!(p->!haskey(book.failed,p.proof) && (isnothing(p.trial) ||
        isempty(intersect(p.trial.events,invalid))),offered)
    answered=resolved!(book,offered,predictions,domain)
    rested=observed_uses(book,offered,domain,observations)
    ordinary=choose(book,offered,rested)
    winner,reconsidered=assess_returns ? reconsider(book,ordinary,offered,frame,domain) : (ordinary,nothing)
    audit=nothing
    if !isnothing(purpose)
        assess_returns && error("Independent diagnostic selectors cannot share one vote")
        selector=get(purpose,:conditional,false) ? conditional_purpose : repurpose
        winner,audit=selector(book,winner,offered,frame,domain,purpose,predictions,observations,rested)
    end
    if assess_value
        winner,valuation=price_route(book,winner,offered,rested,obs,before,domain)
    end
    offer=isnothing(winner) ? nothing : merge(winner,(fresh=winner.kind=="continue" ||
        !haskey(book.attempted,winner.scope),))
    offers=isnothing(offer) ? () : (offer_for(before,offer),)
    if !isnothing(offer)
        isnothing(offer.trial) || union!(domain,offer.trial.events)
        isnothing(offer.opened) || union!(domain,book.live.sources)
    end
    route=(;before,menu,predictions,experiments,plans,joins,offers,offer,rebind,answered,rested,
        reads=sort!(collect(domain)))
    assess_value && return merge(route,(;valuation))
    isnothing(purpose) || return merge(route,(purpose=audit,))
    assess_returns ? merge(route,(;reconsidered)) : route
end

function freeze(route,ar;lookup=nothing)
    hasproperty(route,:purpose) && error("A diagnostic comparison has no dispatch authority")
    replay=get(ar,:source_replay,nothing)
    contrast=isnothing(replay) ? nothing :
        findfirst(r->r.source===:generated_route,replay.contrasts)
    row=isnothing(contrast) ? nothing : replay.contrasts[contrast]
    selected=action_key(ar.choice.action)
    first(selected)==7 && return nothing
    question=isempty(route.offers) ? nothing : only(route.offers).probe.question
    served=!isnothing(question) && question in ar.served
    served && route.offer.command!=selected && error("Served another generated command")
    without=isnothing(row) ? nothing : action_key(row.replay.choice.action)
    changed=!isnothing(row) && row.changed_command
    companion=served && ar.compatible_service_votes && question ∉ ar.ranking_ready
    !companion || (route.offer.kind=="experiment" && without==selected && !changed) ||
        error("Generated companion voted or claimed another command")
    predictions=NamedTuple[]
    for r in route.predictions
        for c in unique((selected,without,isnothing(route.offer) ? nothing : route.offer.command))
            isnothing(c) || c ∉ r.commands || push!(predictions,(;command=c,before=route.before,effects=r.effects))
        end
    end
    # Another supplier can bind a legal coordinate absent from the original
    # ranking. Ask for just those missing arms before any response is read.
    if !isnothing(lookup) && route.rebind.status!="withdrawn"
        extra=Command[c for c in unique((selected,without)) if !isnothing(c) && first(c)!=7 &&
            !any(p->p.command==c,predictions)]
        if !isempty(extra)
            for r in lookup(extra)
                r.before==route.before && r.command in extra && issubset(r.reads,route.reads) ||
                    error("Unsealed alternative source")
                push!(predictions,(;r.command,r.before,r.effects))
            end
        end
    end
    issue=(;version=3,route.before,selected,without,changed,served,companion,question,route.offer,route.rebind,
        route.joins,route.answered,route.rested,experiments=length(route.experiments),plans=length(route.plans),
        predictions,route.reads,scope=semantic_hash(route.reads))
    hasproperty(route,:valuation) && return merge(issue,(;version=5,route.valuation))
    hasproperty(route,:reconsidered) ? merge(issue,(;version=4,route.reconsidered)) : issue
end
