# A belief is a non-empty set of *persistent* explanation IDs. Transitions
# are provided by the caller, including their actual observation keys.
# Unknown coverage can witness possibility, never a universal step.
function continuations_for(states,key,step,mode)
    groups=Vector{Int}[]
    observations=Any[]
    by_read=Dict{Any,Int}()
    missing=false
    failed=false
    for source in states
        row=step(source,key)
        if isnothing(row) || !row.legal
            failed=true
            isnothing(row) && (missing=true)
            mode==:possible ? continue : break
        end
        verified=row.complete && !row.failed && !isempty(row.outcomes)
        if !verified
            missing|=!row.complete
            failed=true
            mode==:possible || break
        end
        for out in row.outcomes
            observation=mode==:feedback ? out.read : mode==:possible ? out.state : nothing
            index=get!(by_read,observation) do
                push!(groups,Int[])
                push!(observations,observation)
                length(groups)
            end
            push!(groups[index],out.state)
        end
    end
    if failed && mode!=:possible
        empty!(groups)
        empty!(observations)
    end
    for group in groups
        sort!(unique!(group))
    end
    (;groups,observations,missing,failed)
end

# Solve the backward AND/OR equations over the *union* of solved
# levels. A secondary step count makes progress strict on zero-cost
# edges. Each branch must be identifiable before choosing a new command.
function belief_control(initial,menu,step,goal;mode=:feedback,costs=ones(Int,length(menu)),
        limit=SLOT_SEARCH_LIMIT)
    mode in (:possible,:feedback,:frozen) || throw(ArgumentError("unknown control question"))
    length(menu)==length(costs) && allunique(menu) && all(c->c isa Int && c>=0,costs) ||
        throw(ArgumentError("invalid legal cost domain"))
    root=sort!(unique(Int.(collect(initial))))
    isempty(root) && return (;status=:conflict,mode,keys=Int[],plan=Int[])
    beliefs=[root]
    ids=Dict(root=>1)
    actions=[NamedTuple[]]
    incoming=[BitSet()]
    accepted=BitSet()
    unresolved=blocked=generated=0
    cut=false
    for (i,states) in enumerate(beliefs)
        if mode==:possible ? any(goal,states) : all(goal,states)
            push!(accepted,i)
            continue
        end
        for (a,k) in pairs(menu)
            if generated+length(states)>limit
                cut=true
                break
            end
            generated+=length(states)
            r=continuations_for(states,k,step,mode)
            unresolved+=r.missing
            blocked+=r.failed
            isempty(r.groups) && continue
            next=Int[]
            for group in r.groups
                j=get!(ids,group) do
                    push!(beliefs,group)
                    push!(actions,NamedTuple[])
                    push!(incoming,BitSet())
                    length(beliefs)
                end
                push!(next,j)
            end
            if mode==:possible
                for j in unique(next)
                    push!(actions[i],(;key=k,cost=costs[a],next=[j],reads=Any[]))
                end
            else
                push!(actions[i],(;key=k,cost=costs[a],next,reads=r.observations))
            end
            for j in next
                push!(incoming[j],i)
            end
        end
        cut && break
    end
    n=length(beliefs)
    value=Union{Nothing,Tuple{Int,Int}}[i in accepted ? (0,0) : nothing for i in 1:n]
    optimal=[Int[] for _ in beliefs]
    queue=collect(accepted)
    pending=copy(accepted)
    for child in queue
        delete!(pending,child)
        for i in incoming[child]
            scores=Tuple{Int,Int}[]
            choices=Int[]
            for (a,edge) in pairs(actions[i])
                all(j->!isnothing(value[j]),edge.next) || continue
                # The cost and horizon bounds hold for every successor.
                price=Base.Checked.checked_add(edge.cost,maximum(j->first(value[j]),edge.next))
                height=1+maximum(j->last(value[j]),edge.next)
                push!(scores,(price,height))
                push!(choices,a)
            end
            isempty(scores) && continue
            best=minimum(scores)
            optimal[i]=choices[findall(==(best),scores)]
            value[i]==best && continue
            value[i]=best
            if i ∉ pending
                push!(pending,i)
                push!(queue,i)
            end
        end
    end
    known=!cut && unresolved==0
    status=isnothing(value[1]) ? (known ? :unreachable : :unknown) :
        mode==:possible ? :possible : :guaranteed
    keys=unique([actions[1][k].key for k in optimal[1]])
    policy=NamedTuple[]
    plan=Int[]
    nodes=[1]
    visited=BitSet(nodes)
    if !isnothing(value[1])
        for i in nodes
            i in accepted && continue
            edge=actions[i][first(optimal[i])]
            push!(policy,(;id=i,edge.key,edge.reads,edge.next))
            mode==:feedback || push!(plan,edge.key)
            for j in edge.next
                j in visited && continue
                push!(visited,j)
                push!(nodes,j)
            end
        end
    end
    (;status,mode,keys,plan,cost=isnothing(value[1]) ? nothing : first(value[1]),
        depth=isnothing(value[1]) ? nothing : last(value[1]),complete=known,cut,blocked,unresolved,
        states=n,generated,policy,beliefs,accepted=collect(accepted))
end

# Preserve the binding ID when the same action appears at different
# depths. Only observable occupancy partitions the feedback branches,
# never the hidden choice of explanation.
function binding_control(variants,q;mode=:feedback,limit=2048)
    isempty(variants) && return (;status=:conflict,mode,keys=Int[],plan=Int[])
    states=[(i,Tuple(q.start)) for i in eachindex(variants)]
    identifiers=Dict(state=>i for (i,state) in pairs(states))
    function step(i,k)
        variant,values=states[i]
        values==Tuple(q.targets) && return (;legal=false,complete=true,failed=false,outcomes=NamedTuple[])
        positions=Tuple(canonical(q,[variants[variant][k][p] for p in values]))
        pair=(variant,positions)
        target=get!(identifiers,pair) do
            push!(states,pair)
            length(states)
        end
        (;legal=true,complete=true,failed=false,outcomes=[(;state=target,read=positions)])
    end
    goal(i)=last(states[i])==Tuple(q.targets)
    belief_control(eachindex(variants),eachindex(first(variants)),step,goal;mode,limit)
end

function scope_answer(report)
    (;report.status,report.keys,report.cost,report.depth,report.complete,report.cut,report.states,
        report.generated,report.unresolved,report.blocked)
end

# A terminal reading alone does not warrant an open-loop prediction.
# All intermediate occupancies must agree with the pre-committed trace.
function trace_guarantee(model,question,path,trace,answer,projection;limit=65536)
    if !isempty(projection.fields)
        return (;status=:conditional,reason=:dependent_read,work=0)
    elseif answer.status!=:yes
        return (;status=answer.status,reason=:terminal_disagreement,work=0)
    elseif all(i->model.maps[i].alternatives==1,path)
        return (;status=:unanimous,reason=:unique_binding,work=0)
    elseif length(path)*length(question.start)>4096
        return (;status=:pending,reason=:work_limit,work=0)
    end
    evidence=A.path_answers(model.maps,path,question.start,question.targets;
        limit,sizes=role_sizes(question),expected=trace)
    (;status=evidence.status==:yes ? :unanimous : evidence.status,reason=:all_prefixes,
        evidence.work,yes=string(evidence.yes),no=string(evidence.no),remaining=string(evidence.remaining))
end
