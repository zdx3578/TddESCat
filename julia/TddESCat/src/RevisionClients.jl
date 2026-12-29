# A client supplies a frozen obligation, never its answer. Reusing an old
# computed endpoint and preserving an input for the entire execution have
# different falsifiers. Neither client can issue a second command.
function revision_clients(record,before,command,frame)
    requests=Dict{Tuple,Vector{Int}}()
    isnothing(record) && return requests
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
        if route.served && route.offer.kind=="prepare"
            for (x,y,v) in route.offer.plan.holds
                0<=x<size(frame,2) && 0<=y<size(frame,1) || error("Invalid held site")
                n=1+y*size(frame,2)+x
                push!(get!(Vector{Int},requests,(:protection,v)),n)
            end
        end
    end
    foreach(s->sort!(unique!(s)),values(requests))
    requests
end

function client_signature(requests)
    response_digest([(k...,requests[k]) for k in sort!(collect(keys(requests)))])
end

function client_available(requests,item,n)
    item.purpose===:terminal && return true
    group=(item.purpose,item.rows[1][1])
    haskey(requests,group) && insorted(n,requests[group])
end

function client_input(frame,n,command,earlier,purpose,required;delta=nothing,ports=nothing)
    raw=isnothing(ports) ? revision_observation(frame,n,command,earlier;delta) :
        revision_observation(frame,n,command,earlier;delta,ports)
    purpose===:terminal && return raw
    # The operand forgotten by the cache is available for rediscovery.
    push!(raw,raw[1])
    raw[1]=required
    raw
end

function client_measurements(requests,frames,event,command,readings,route)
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
    retained=Dict{Tuple,Int}()
    for (role,sites) in requests, n in sites
        k=(role...,n)
        haskey(answered,k) || error("Missing requested outcome")
        retained[k]=answered[k]
    end
    retained
end

function client_requests!(knowledge,history,receipt,plan,frame,event,group,answers)
    isempty(answers) && return
    prev=history.previous
    earlier=prev.answers
    isempty(earlier) && return
    # Index only mismatches of an actual consumer. A list of research
    # topics, role names or expected failure cases is never a search input.
    clashes=Dict{Tuple,Vector{Int}}()
    blocked=Set((item.purpose,item.rows[1][1],n) for item in values(history.active)
        if item.purpose!==:terminal for n in item.members)
    for (k,y) in answers
        haskey(earlier,k) && earlier[k]!=y && k ∉ blocked || continue
        (purpose,value,n)=k
        a=client_input(frame,n,prev.command,prev.earlier,purpose,value;delta=prev.delta)
        b=client_input(frame,n,plan.command,prev.command,purpose,value)
        push!(get!(Vector{Int},clashes,(purpose,Tuple(a),Tuple(b),earlier[k],y)),n)
    end
    for key in sort!(collect(keys(clashes)))
        (purpose,a,b,old,new)=key
        members=sort!(clashes[key])
        request=(;events=[prev.event,event],groups=[prev.group,group],dependencies=[prev.before],
            at=2plan.sequence+1,rows=[collect(a),collect(b)],target=[old,new],members,
            purpose,ports=Int[],parent=nothing,failure=nothing)
        push!(receipt.conflicts,(;members,request.events,purpose))
        revision_attempt!(knowledge,history,receipt,request)
    end
end
