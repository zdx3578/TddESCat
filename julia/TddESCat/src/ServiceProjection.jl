# The offer set is immutable during one decision. A supplier withdrawal
# creates a new set and always gets a different index.
function command_groups(offers)
    groups=Dict{PublicActionKey,Vector{NamedTuple}}()
    for p in offers
        push!(get!(Vector{NamedTuple},groups,action_key(p.action)),p)
    end
    groups
end

# planning_service selects an ordinary companion independently of the
# leader, except for receipt, program and public-goal tickets. Exclusive
# receipt/history duties additionally test equality to the leader's question.
# Do not read a candidate's other fields or expand its group before this cut.
function service_owners(offers,leaders,exclusive,project)
    isnothing(project) && return collect(eachindex(leaders))
    actions=PublicActionKey[]
    tickets=Tuple{Bool,Symbol,String,Bool}[]
    questions=Union{Nothing,String}[]
    for i in leaders
        p=offers[i]
        own=hasproperty(p,:planning_service) && p.source in (:program,:public_goal)
        linked=own && p.source==:public_goal && p.planning_service.linked
        push!(actions,action_key(p.action))
        push!(tickets,(hasproperty(p,:receipt_goal),own ? p.source : :ordinary,own ? p.question : "",linked))
        push!(questions,p.question in exclusive ? p.question : nothing)
    end
    n=length(actions)
    length(unique(actions))==n && return collect(1:n)
    labels=NativeActionCategory.labels
    project(labels(actions),labels(tickets),labels(questions)).representative
end

# Domain and eligibility are fixed for this call. Only duty-bearing
# questions can contribute to its columns. Keep an entry for each leader
# so the original order, source witnesses and deletion checks survive.
function service_obligations(offers,grouped,ready,inputs,labels,duties,exclusive)
    leaders=findall(p->p.question in ready,offers)
    columns=Dict{String,BitSet}()
    for (j,d) in pairs(duties),q in labels[d]
        push!(get!(BitSet,columns,q),j)
    end
    required=Dict{PublicActionKey,Vector{NamedTuple}}()
    planned=Set{PublicActionKey}()
    for i in leaders
        t=offers[i]
        haskey(columns,t.question) || continue
        key=action_key(t.action)
        push!(get!(Vector{NamedTuple},required,key),t)
        hasproperty(t,:planning_service) && push!(planned,key)
    end
    # A command outside the image of the duty relation omits all duties.
    # Its leaders need neither a planning ticket nor a CAP diagram.
    active=findall(i->haskey(required,action_key(offers[i].action)),leaders)
    owners=service_owners(offers,leaders[active],exclusive,get(inputs,:service_projection,nothing))
    all_missing=BitSet(eachindex(duties))
    missing=fill(all_missing,length(leaders))
    worker=NativeActionCategory.CHANNEL[]
    bound=Dict{Int,NamedTuple}()
    if !isnothing(worker) && !isempty(planned)
        requested=Int[slot for (i,slot) in pairs(active) if owners[i]==i &&
            action_key(offers[leaders[slot]].action) in planned]
        if !isempty(requested)
            # Only the plan is demanded here. Non-ticket providers
            # cannot change it except for a leader's receipt obligation.
            # Keep the full group for the actual vote later.
            owners_by_kind=Dict{Tuple{PublicActionKey,Int,Bool},Int}()
            tickets=Dict{PublicActionKey,Vector{NamedTuple}}()
            groups=Vector{NamedTuple}[]
            choices=NamedTuple[]
            indices=Int[]
            for slot in requested
                p=offers[leaders[slot]]
                command=action_key(p.action)
                group=get!(tickets,command) do
                    filter(s->hasproperty(s,:planning_service),grouped[command])
                end
                idx=hasproperty(p,:planning_service) ? something(findfirst(t->t===p,group)) : 0
                signature=(command,idx,hasproperty(p,:receipt_goal))
                n=length(owners_by_kind)
                id=get!(owners_by_kind,signature,n+1)
                if id>n
                    push!(choices,p)
                    push!(groups,idx==0 ? push!(copy(group),p) : group)
                end
                push!(indices,id)
            end
            companion=native_plans(worker,groups,choices,ready,ready,true)
            for (slot,id) in zip(requested,indices)
                bound[slot]=companion.results[id].plan
            end
        end
    end
    for (i,slot) in pairs(active)
        if owners[i]!=i
            missing[slot]=missing[active[owners[i]]]
            continue
        end
        p=offers[leaders[slot]]
        key=action_key(p.action)
        plan=key ∉ planned ? nothing : isnothing(worker) ? planning_service(grouped[key],p,ready) : bound[slot]
        gaps=copy(all_missing)
        for t in required[key]
            q=t.question
            (hasproperty(t,:receipt_goal) || q in inputs.history) && q!=p.question && continue
            hasproperty(t,:planning_service) && q ∉ plan.questions && continue
            setdiff!(gaps,columns[q])
            isempty(gaps) && break
        end
        missing[slot]=gaps
    end
    (;leaders,missing)
end
