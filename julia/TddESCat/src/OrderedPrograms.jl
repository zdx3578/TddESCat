# Indexed on the actual action, separately from phase numbers within a receipt.
# Frames and windows are shared with the effect archive and immutable evidence.
struct OrderedCase
    event::String
    command::Command
    prior::PublicImage
    windows::Vector{Vector{Edit}}
    endpoint::Vector{Edit}
    shape::Vector{Edit}
    colours::Vector{Address}
    origin::Address
    previous::Int
    menu::Vector{Int}
    parity::Int
end

# The archived frames and menus above are immutable. An index entry owns
# only row numbers. A reset changes the segment but retains same-level
# observations. Rebuilding a level reconstructs the index from its rows.
const OrderedCommands=Dict{Command,Vector{Int}}
const OrderedQuestions=Dict{Tuple{Vector{Int},PublicImage},OrderedCommands}
function index_ordered!(questions,row,i)
    commands=get!(OrderedCommands,questions,(row.menu,row.prior))
    push!(get!(Vector{Int},commands,row.command),i)
end

mutable struct OrderedBank
    cases::Vector{OrderedCase}
    previous::Int
    clock::Set{Address}
    projected::Vector{OrderedCase}
    questions::OrderedQuestions
end
function OrderedBank(cases,previous,clock,projected)
    questions=OrderedQuestions()
    for (i,r) in pairs(cases)
        index_ordered!(questions,r,i)
    end
    OrderedBank(cases,previous,clock,projected,questions)
end
OrderedBank()=OrderedBank(OrderedCase[],0,Set{Address}(),OrderedCase[])
ordered_break!(bank::OrderedBank)=(bank.previous=0;nothing)

function order_signature(net)
    origin=isempty(net) ? (0,0) : (minimum(first,net),minimum(e->e[2],net))
    shape=sort!(Edit[(x-origin[1],y-origin[2],a,b) for (x,y,a,b) in net])
    colours=sort!(Address[(a,b) for (_,_,a,b) in net])
    origin,shape,colours
end

function ordered_learn!(bank::OrderedBank,frame,change;menu=Int[])
    origin,shape,colours=order_signature(change.endpoint)
    push!(bank.cases,OrderedCase(change.event,change.command,frame,change.windows,
                                change.endpoint,shape,colours,origin,bank.previous,
                                sort!(unique!(collect(Int,menu))),bank.previous==0 ? 0 : 1-last(bank.cases).parity))
    index_ordered!(bank.questions,last(bank.cases),length(bank.cases))
    bank.previous=first(change.command)
    nothing
end

order_colour(frame,c)=first(c)==6 && checkbounds(Bool,frame,c[3]+1,c[2]+1) ?
    Int(frame[c[3]+1,c[2]+1]) : -1

function order_source(bank,frame,command,net,cases=bank.cases)
    origin,shape,colours=order_signature(net)
    clicked=order_colour(frame,command)
    best=0
    bestkey=nothing
    presented=cases!==bank.cases
    for (i,r) in pairs(cases)
        size(r.prior)==size(frame) && first(command)==first(r.command) || continue
        exact=r.command==command
        repeat=exact && r.prior==frame
        delta=0
        if !repeat && (isempty(net) || net==r.endpoint || shape==r.shape)
            # Search for a second compatible occurrence when an independent
            # counter masks a recurrent input.
            if presented
                delta=count(i->frame[i]!=r.prior[i],eachindex(frame))-
                    count(p->frame[p[2]+1,p[1]+1]!=r.prior[p[2]+1,p[1]+1],bank.clock)
            else
                delta=count(i->frame[i]!=r.prior[i],eachindex(frame))
            end
        elseif !repeat
            delta=length(frame)
        end
        same=shape==r.shape
        key=(repeat,delta==0 && exact,isempty(net)==isempty(r.endpoint),same,colours==r.colours,
             exact,order_colour(r.prior,r.command)==clicked,
             -abs(length(r.endpoint)-length(net)),-delta,r.previous==bank.previous,
             -sum(abs,origin.-r.origin))
        if isnothing(bestkey) || key>=bestkey
            best,bestkey=i,key
        end
    end
    best==0 ? nothing : cases[best]
end

# A path contains every observed change of a site, including the events
# which cancel before the endpoint. An absent entry in a phase is a hold.
function order_paths(r,clock)
    paths=Dict{Address,Vector{NTuple{3,Int}}}()
    for (i,window) in pairs(r.windows), (x,y,a,b) in window
        (x,y) in clock && continue
        push!(get!(()->NTuple{3,Int}[],paths,(x,y)),(i,a,b))
    end
    paths
end

function order_unknown(status;source=nothing)
    isnothing(source) ?
        (;status,count=nothing,windows=Vector{Edit}[],sources=String[]) :
        (;status,count=length(source.windows),windows=Vector{Edit}[],sources=[source.event])
end

function order_baseline(bank::OrderedBank,frame,command,net,hold)
    first(command) in 1:6 || return order_unknown(:isolated)
    r=order_source(bank,frame,command,net)
    isnothing(r) && return order_unknown(:no_source)
    n=length(r.windows)
    if isempty(net) && !hold && !isempty(r.endpoint)
        return order_unknown(:unknown_net;source=r)
    end
    if n==1
        return (;status=:direct,count=n,windows=[sort(net)],sources=[r.event])
    end
    order_bind(r,frame,command,net)
end

function order_bind(r,frame,command,net,clock=())
    n=length(r.windows)
    windows=[Edit[] for _ in 1:n]
    paths=order_paths(r,clock)
    pos=Dict(e[1:2]=>e[3:4] for e in net)
    old=Dict(e[1:2]=>e[3:4] for e in r.endpoint)
    shift=first(order_signature(net)).-r.origin
    isempty(r.endpoint) && (shift=command[2:3].-r.command[2:3])
    # All transient members use one common binding. Any conflict
    # invalidates that gluing; no subset of its phases is emitted.
    function applies(step)
        for (p,t) in paths
            haskey(old,p) && continue
            x,y=p.+step
            if !checkbounds(Bool,frame,y+1,x+1) || haskey(pos,(x,y)) || frame[y+1,x+1]!=first(t)[2]
                return false
            end
        end
        true
    end
    motion=nothing
    for candidate in unique([shift,command[2:3].-r.command[2:3],(0,0)])
        if applies(candidate)
            motion=candidate
            break
        end
    end
    isnothing(motion) && return order_unknown(:transient_conflict;source=r)
    for (p,t) in paths
        haskey(old,p) && continue
        x,y=p.+motion
        for (j,a,b) in t
            push!(windows[j],(x,y,a,b))
        end
    end
    bypair=Dict{Address,Address}()
    disputed=Set{Address}()
    common=isempty(old) ? nothing : first(keys(old))
    for e in r.endpoint
        p=e[1:2]
        pair=e[3:4]
        q=get!(bypair,pair,p)
        paths[p]==paths[q] || push!(disputed,pair)
        if !isnothing(common)
            base=paths[common]
            here=paths[p]
            if length(base)!=1 || length(here)!=1 || first(base)[1]!=first(here)[1]
                common=nothing
            end
        end
    end
    for (x,y,a,b) in net
        pair=(a,b)
        p=(x,y).-shift
        if get(old,p,nothing)!=pair
            p=(x,y)
        end
        if get(old,p,nothing)!=pair
            p=pair in disputed ? nothing : get(bypair,pair,nothing)
        end
        if isnothing(p)
            isnothing(common) && return order_unknown(:timing_conflict;source=r)
            push!(windows[first(paths[common])[1]],(x,y,a,b))
        else
            for (j,u,v) in paths[p]
                push!(windows[j],(x,y,u,v))
            end
        end
    end
    foreach(sort!,windows)
    (;status=:bound,count=n,windows,sources=[r.event])
end

function projected_orders!(bank,defs)
    clock=Set{Address}()
    for d in defs
        x,y,dx,dy,n,_,_=d.axis
        for i in 0:n-1
            push!(clock,(x+i*dx,y+i*dy))
        end
    end
    if clock!=bank.clock
        empty!(bank.projected)
        bank.clock=clock
    end
    for i in length(bank.projected)+1:length(bank.cases)
        r=bank.cases[i]
        net=filter(e->e[1:2] ∉ clock,r.endpoint)
        origin,shape,colours=order_signature(net)
        push!(bank.projected,OrderedCase(r.event,r.command,r.prior,r.windows,net,
                                        shape,colours,origin,r.previous,r.menu,r.parity))
    end
    bank.projected
end

function sample_schedule(bank,cmd,rate,edits)
    isempty(edits) && return nothing
    colours=Set(e[3:4] for e in edits)
    candidate=nothing
    best=0
    for r in Iterators.reverse(bank.cases)
        n=length(r.windows)
        k=n==rate ? (first(cmd)==first(r.command) ? 3 : 2) : 1
        k>best || continue
        remaining=copy(colours)
        when=0
        for (j,w) in pairs(r.windows), e in w
            e[1:2] in bank.clock && e[3:4] in colours || continue
            delete!(remaining,e[3:4])
            when=when==0 || when==j ? j : -1
        end
        isempty(remaining) && 1<=when<=rate || continue
        k==1 && when!=1 && continue
        candidate=(when,r.event)
        best=k
        k==3 && break
    end
    candidate
end

function order_attempt(bank::OrderedBank,frame,command,net,hold,defs)
    first(command) in 1:6 || return order_unknown(:isolated)
    isempty(defs) && return order_baseline(bank,frame,command,net,hold)
    cases=projected_orders!(bank,defs)
    body=filter(e->e[1:2] ∉ bank.clock,net)
    r=order_source(bank,frame,command,body,cases)
    isnothing(r) && return order_unknown(:no_source)
    n=length(r.windows)
    if isempty(net) && !hold && !isempty(r.endpoint)
        return order_unknown(:unknown_net;source=r)
    end
    if n==1
        return (;status=:direct,count=n,windows=[sort(net)],sources=[r.event])
    end
    q=order_bind(r,frame,command,body,bank.clock)
    isempty(q.windows) && return order_baseline(bank,frame,command,net,hold)
    ticks=filter(e->e[1:2] in bank.clock,net)
    if !isempty(ticks)
        schedule=sample_schedule(bank,command,n,ticks)
        isnothing(schedule) && return order_baseline(bank,frame,command,net,hold)
        j,k=schedule
        k==r.event || push!(q.sources,k)
        sort!(append!(q.windows[j],ticks))
    end
    merge(q,(;status=:separated))
end

function ordered_candidate(bank::OrderedBank,frame,command,net,hold,defs)
    q=order_attempt(bank,frame,command,net,hold,defs)
    if q.status==:no_source && !isempty(bank.cases) && (!isempty(net)||hold) &&
            all(r->length(r.windows)==1 && size(r.prior)==size(frame),bank.cases)
        sources=[r.event for r in bank.cases]
        return (;status=:shared,count=1,windows=[sort(net)],sources)
    end
    isempty(q.windows) && return q
    if !hold && isempty(net) && all(isempty,q.windows)
        repeated=String[]
        for r in bank.cases
            if command==r.command && frame==r.prior
                if length(r.windows)!=q.count || !all(isempty,r.windows)
                    return (;status=:conflict,count=q.count,windows=Vector{Edit}[],sources=unique([first(q.sources),r.event]))
                end
                push!(repeated,r.event)
            end
        end
        isempty(repeated) && return (;status=:uncertain,count=q.count,windows=Vector{Edit}[],q.sources)
        return merge(q,(;status=:repeat,sources=repeated))
    end
    q
end

# A deterministic trajectory must answer identically on a repeated
# command and input. A disagreement may only be resolved by a reading
# available before the issue. Keep the original endpoint forecast separate.
function ordered_predict(bank::OrderedBank,frame,command,net,hold,defs;candidate=nothing)
    q=isnothing(candidate) ? ordered_candidate(bank,frame,command,net,hold,defs) : candidate
    disputed=String[]
    if !isempty(q.windows)
        for r in bank.cases
            r.command==command && r.prior==frame || continue
            # The phase program is conditional on the separately frozen
            # net program. A different displayed counter may separate two
            # identical inputs; such a pair is not a path contradiction.
            length(r.endpoint)==length(net) && sort(r.endpoint)==sort(net) || continue
            if length(q.windows)!=length(r.windows) ||
                    any(rows->first(rows)!=sort(last(rows)),zip(q.windows,r.windows))
                push!(disputed,r.event)
            end
        end
        if !isempty(disputed)
            concordant=all(r->r.event ∉ disputed || length(r.windows)==q.count,bank.cases)
            q=(;status=:ambiguous,count=concordant ? q.count : nothing,
                windows=Vector{Edit}[],q.sources)
        end
    end
    unknown=isnothing(q.count) ? :duration_and_content : isempty(q.windows) ? :content : :none
    (;version=1,q...,unknown,counterexamples=disputed)
end
