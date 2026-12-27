# Only a pure ordering and non-transferable positions cross this boundary.
# The numerical identifiers have no meaning outside one call.
function residual_request_order(items)
    n=length(items)
    n==0 && return Int[],NTuple{2,Int}[]
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Window ordering requires native solver")
        order=collect(1:n)
        moves=NTuple{2,Int}[]
        for index in 2:n
            k=index
            while k>1
                a,b=order[k-1],order[k]
                l,r=items[a],items[b]
                l.ready && r.ready && l.scope==r.scope && l.kind==r.kind &&
                    length(r.groups)>length(l.groups) && issubset(l.domains,r.domains) || break
                order[k-1],order[k]=b,a
                push!(moves,(a,b))
                k-=1
            end
        end
        return order,moves
    end
    domain=Dict{Any,Int}()
    ordinal(x)=get!(domain,x,length(domain)+1)
    input=IOBuffer()
    println(input,"61 ",n)
    for item in items
        ws=Int[ordinal((:group,g)) for g in item.groups]
        ds=sort!(Int[ordinal((:domain,d)) for d in item.domains])
        println(input,ordinal((:scope,item.scope)),' ',ordinal((:kind,item.kind)),' ',
                Int(item.pressure),' ',Int(item.missing),' ',length(ws),' ',length(ds))
        println(input,join(ws,' '))
        println(input,join(ds,' '))
    end
    raw=NativeActionCategory.exchange(worker,input,"window_order")
    length(raw)>=n && iseven(length(raw)-n) || error("Invalid residual request receipt")
    order=raw[1:n]
    sort(order)==1:n || error("Window solver dropped an obligation")
    moves=NTuple{2,Int}[(raw[i],raw[i+1]) for i in n+1:2:length(raw)]
    # Verify the returned permutation is exactly the recorded adjacent moves.
    current=collect(1:n)
    at=copy(current)
    for (a,b) in moves
        1<=a<=n && 1<=b<=n && at[b]==at[a]+1 || error("Detached promotion")
        u,v=at[a],at[b]
        current[u],current[v]=b,a
        at[a],at[b]=v,u
    end
    current==order || error("Incorrect window trace")
    return order,moves
end

function window_demand(rows)
    n=length(rows)
    n==0 && return (0,Int[])
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing window demand solver")
        blocked=Int[something(findfirst(iszero,row),0) for row in rows]
        chosen=something(findfirst(iszero,blocked),0)
        for j in chosen+1:n
            iszero(blocked[j]) && (blocked[j]=7)
        end
        return chosen,blocked
    end
    input=IOBuffer()
    width=length(first(rows))
    width in (2,4,6) && all(r->length(r)==width,rows) || error("Invalid demand width")
    println(input,"62 ",n)
    println(input,width)
    for row in rows
        println(input,join(Int.(row),' '))
    end
    answer=NativeActionCategory.exchange(worker,input,"window_demand")
    length(answer)==n+1 && 0<=answer[1]<=n || error("Missing demand disposition")
    chosen=answer[1]
    blocked=answer[2:end]
    for (i,reason) in pairs(blocked)
        valid=if reason==0
            chosen==i && all(rows[i])
        elseif reason==7
            0<chosen<i && all(rows[i])
        else
            1<=reason<=width && !rows[i][reason] && all(rows[i][j] for j in 1:reason-1)
        end
        valid || error("Changed attention prerequisites")
    end
    count(iszero,blocked)==Int(chosen>0) || error("Window selection multiplicity")
    count_work!("window_demand_checked",n)
    chosen>0 && count_work!("window_demand_selected")
    return chosen,blocked
end

function window_history_gate(probe,free,uncommitted,starts)
    # Do not materialize an observational start until it could change a vote.
    compatible=!(free && uncommitted && starts) || probe()
    _,blocked=window_demand([(free,uncommitted,starts,compatible)])
    guards=(:continuing_history,:committed_control,:no_history_start,:incompatible_history_start)
    pos=only(blocked)
    iszero(pos) ? nothing : guards[pos]
end

function window_review(intervention,ranked,ordinary,confirmed)
    worker=NativeActionCategory.CHANNEL[]
    reasons=(:ordinary_not_intervention,:same_action,:previously_confirmed)
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing history intervention solver")
        return !intervention ? reasons[1] : ranked==ordinary ? reasons[2] : confirmed ? reasons[3] : nothing
    end
    a,b=action_key(ranked),action_key(ordinary)
    (a==b)==(ranked==ordinary) || error("Ambiguous public command in history review")
    row=(Int(intervention),a...,b...,Int(confirmed))
    input=IOBuffer()
    println(input,"72 1")
    println(input,join(row,' '))
    status=only(NativeActionCategory.exchange(worker,input,"window_review"))
    0<=status<=3 || error("Invalid history decision")
    valid=(intervention && a!=b && !confirmed,!intervention,intervention && a==b,intervention && a!=b && confirmed)
    valid[status+1] || error("Unwitnessed history displacement")
    count_work!(iszero(status) ? "history_review_proposed" : "history_review_wait")
    iszero(status) ? nothing : reasons[status]
end

function construction_slice(n,position,current)
    worker=NativeActionCategory.CHANNEL[]
    at=something(position,0)
    0<=at<=n && n>0 || throw(ArgumentError("Invalid construction position"))
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing construction selection solver")
        !current || at==0 ? (1,1) : (at,at==1 ? 2 : 3)
    else
        input=IOBuffer()
        println(input,"73 ",n)
        println(input,at,' ',Int(current))
        result=NativeActionCategory.exchange(worker,input,"construction_slice")
        length(result)==2 || error("Unbound construction choice")
        chosen,code=result
        (code==1 && chosen==1 && (!current || at==0) || code==2 && chosen==at==1 && current ||
            code==3 && chosen==at>1 && current) || error("Invalid construction displacement")
        count_work!(code==3 ? "construction_reordered" : "construction_unchanged")
        chosen,code
    end
end
