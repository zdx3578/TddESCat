# A client supplies a frozen obligation, never its answer. Reusing an old
# computed endpoint and preserving an input for the entire execution have
# different falsifiers. Neither client can issue a second command.
function revision_clients(record,before,command,frame)
    requests=Dict{Tuple,Vector{Int}}()
    isnothing(record) && return requests,nothing
    cache=get(record,"generated_reads",nothing)
    if !isnothing(cache)
        cache.before==before && cache.command==command || error("Foreign read obligations")
        for r in cache.rows
            r.status=="known" && !isempty(r.causes) || continue
            all(n->1<=n<=length(frame) && revision_at(frame,n)==r.prior,r.sites) ||
                error("Detached cached read")
            append!(get!(Vector{Int},requests,(:reuse,r.value)),r.sites)
        end
    end
    route=get(record,"generated_route",nothing)
    if !isnothing(route)
        route.before==before && route.selected==command || error("Foreign control obligations")
        if route.served && route.offer.kind in ("prepare","continue")
            guard=route.offer.kind=="prepare" ? route.offer.plan.holds : get(route.offer.plan,:protected,())
            for (x,y,v) in guard
                0<=x<size(frame,2) && 0<=y<size(frame,1) || error("Invalid held site")
                n=1+y*size(frame,2)+x
                push!(get!(Vector{Int},requests,(:protection,v)),n)
            end
        end
    end
    foreach(s->sort!(unique!(s)),values(requests))
    # A reduction in the finite program exposes one billable total per
    # emitted output. Its current values do not yet exist. The learner sees
    # only the size and shape of the issued computation, never a root name.
    issued=get(record,"capability",nothing)
    profile=nothing
    if !isnothing(issued) && !isnothing(issued.proof.definition)
        issued.before==before && issued.command==command || error("Foreign computation")
        arity=length(issued.proof.program.roots)
        requested=Int[length.(issued.edits);issued.plan.needed]
        binding=(issued.proof.question,arity,length(requested))
        profile=(;before,issued.seal,issued.proof.definition,binding,requested)
        requests[(:aggregate,length(frame))]=collect(1:arity)
    end
    requests,profile
end

function client_signature(requests,profile)
    body=[(k...,requests[k]) for k in sort!(collect(keys(requests)))]
    response_digest(isnothing(profile) ? body : (;body,profile))
end

function client_available(requests,item,n,profile)
    item.purpose===:terminal && return true
    item.purpose===:aggregate && (isnothing(profile) || item.binding!=profile.binding) && return false
    group=(item.purpose,item.rows[1][1])
    haskey(requests,group) && insorted(n,requests[group])
end

function client_input(frame,n,command,earlier,purpose,required;delta=nothing,ports=nothing,profile=nothing,observed=nothing)
    if purpose===:aggregate
        prior=isnothing(earlier) ? -1 : revision_command(earlier)
        return Int[required;revision_command(command);profile.requested;prior]
    end
    raw=isnothing(ports) ? revision_observation(frame,n,command,earlier;delta) :
        revision_observation(frame,n,command,earlier;delta,ports,observed)
    purpose===:terminal && return raw
    # The operand forgotten by the cache is available for rediscovery.
    push!(raw,raw[1])
    raw[1]=required
    raw
end

function client_measurements(requests,frames,event,command,readings,route,profile,capability)
    answered=Dict{Tuple,Int}()
    isempty(requests) && return answered
    lastframe=last(frames)
    w=size(lastframe,2)
    if any(k->first(k)===:reuse,keys(requests))
        !isnothing(readings) && readings.event==event && readings.status=="settled" ||
            error("Unpaid cached read")
        for use in readings.uses
            use.phase==0 || continue
            for (x,y) in use.members
                n=1+y*w+x
                use.actual==revision_at(lastframe,n) &&
                    use.status==(use.expected==use.actual ? "supported" : "refuted") ||
                    error("Changed cached output")
                answered[(:reuse,use.expected,n)]=Int(use.expected==use.actual)
            end
        end
    end
    if any(k->first(k)===:protection,keys(requests))
        !isnothing(route) && route.selected==command && route.event==event &&
            route.boundary=="continuous" || error("Unpaid held input")
        damage=Set{NTuple{5,Int}}()
        for ((purpose,v),sites) in requests
            purpose===:protection || continue
            for n in sites
                y,x=divrem(n-1,w)
                intact=true
                for (i,f) in enumerate(frames)
                    actual=revision_at(f,n)
                    if actual!=v
                        push!(damage,(i,x,y,v,actual))
                        intact=false
                    end
                end
                answered[(purpose,v,n)]=Int(intact)
            end
        end
        damage==Set(route.damage) || error("Changed protection violation")
    end
    if !isnothing(profile)
        !isnothing(capability) && capability.event==event && capability.seal==profile.seal &&
            capability.before==profile.before && capability.definition==profile.definition ||
            error("Foreign count settlement")
        if capability.status=="settled"
            totals=capability.values.totals
            length(totals)==profile.binding[2] && all(x->x isa Int && 0<=x<=length(lastframe),totals) ||
                error("Mismatched count outputs")
            for (i,value) in pairs(totals)
                answered[(:aggregate,length(lastframe),i)]=value
            end
        end
    end
    retained=Dict{Tuple,Int}()
    for (role,sites) in requests, n in sites
        k=(role...,n)
        first(role)===:aggregate && !haskey(answered,k) && continue
        haskey(answered,k) || error("Missing requested outcome")
        retained[k]=answered[k]
    end
    retained
end

function client_requests!(knowledge,history,receipt,plan,frame,event,group,answers,profile,issued=nothing)
    isempty(answers) && return
    prev=history.previous
    earlier=prev.answers
    isempty(earlier) && return
    # Index only mismatches of an actual consumer. A list of research
    # topics, role names or expected failure cases is never a search input.
    clashes=Dict{Tuple,Vector{Int}}()
    blocked=Set((item.purpose,item.rows[1][1],n) for item in values(history.active)
        if item.purpose!==:terminal && (item.purpose!==:aggregate ||
            (!isnothing(profile) && item.binding==profile.binding)) for n in item.members
        if isnothing(issued) || item.at==2plan.sequence+1 || (item.id,n) in issued)
    for (k,y) in answers
        haskey(earlier,k) && earlier[k]!=y && k ∉ blocked || continue
        (purpose,value,n)=k
        purpose===:aggregate && (isnothing(prev.profile) || prev.profile.binding!=profile.binding) && continue
        a=client_input(frame,n,prev.command,prev.earlier,purpose,value;delta=prev.delta,profile=prev.profile)
        b=client_input(frame,n,plan.command,prev.command,purpose,value;profile)
        push!(get!(Vector{Int},clashes,(purpose,Tuple(a),Tuple(b),earlier[k],y)),n)
    end
    for key in sort!(collect(keys(clashes)))
        (purpose,a,b,old,new)=key
        members=sort!(clashes[key])
        request=(;events=[prev.event,event],groups=[prev.group,group],dependencies=[prev.before],
            at=2plan.sequence+1,rows=[collect(a),collect(b)],target=[old,new],members,
            purpose,ports=Int[],parent=nothing,failure=nothing)
        purpose===:aggregate && (request=merge(request,(;profile.binding)))
        push!(receipt.conflicts,(;members,request.events,purpose))
        revision_attempt!(knowledge,history,receipt,request,frame)
    end
end
