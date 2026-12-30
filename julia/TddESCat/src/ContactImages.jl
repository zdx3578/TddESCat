# Join a -> b to b -> r on the same command's actual occurrence rows.
# A second inverse-image problem gives candidate shifts even if the
# original support was missing the source of some a -> b arrival.
function contact_inputs(frame,donors,delta,b)
    height,width=size(frame)
    Int[j for j in donors if begin
        k=move_site(j,delta,height,width)
        !iszero(k) && D.ink(frame,k)==b
    end]
end

function contact_preimages(d,g,pair,budget,parent)
    height,width=size(d.frame)
    b,r=pair
    # The first inverse search already proved both inclusions. Reuse
    # its actual sources. Conditional or disputed pivots confer no right.
    if parent.status=="defined" && parent.context.state=="consistent" &&
       !hasproperty(parent.context,:timing)
        delta=parent.offset
        budget[]-=length(parent.targets)
        budget[]<0 && return nothing
        pivots=[move_site(t,(-delta[1],-delta[2]),height,width) for t in parent.targets]
        return (;candidates=parent.matched,viable=[(;delta,pivots)])
    end
    raw=hasproperty(parent,:continuation) ? parent.continuation.parent : parent.status
    raw=="ambiguous" || return (;candidates=parent.matched,viable=NamedTuple[])
    positive=g.incident[pair]
    empty=Int[]
    donors(i)=get(g.index,(i,r),empty)
    i,t=positive[argmin([length(donors(i)) for (i,_) in positive])]
    budget[]-=length(donors(i))+length(positive)
    budget[]<0 && return nothing
    shifts=[D.point(width,t).-D.point(width,j) for j in donors(i)]
    for (i,k) in positive
        isempty(shifts) && break
        budget[]-=length(shifts)
        budget[]<0 && return nothing
        filter!(shifts) do delta
            j=move_site(k,(-delta[1],-delta[2]),height,width)
            j in g.active && D.ink(d.samples[i].frame,j)==r
        end
    end
    viable=NamedTuple[]
    for delta in shifts
        budget[]-=length(donors(0))
        budget[]<0 && return nothing
        pivots=contact_inputs(d.frame,donors(0),delta,b)
        isempty(pivots) && continue
        # Count the entire image, including rows without an arrival.
        total=0
        for i in g.exact
            budget[]-=length(donors(i))+1
            budget[]<0 && return nothing
            total+=length(contact_inputs(d.samples[i].frame,donors(i),delta,b))
            total>length(positive) && break
        end
        total==length(positive) || continue
        ctx=position_context(d,merge(g,(;arrivals=g.incident)),pair,delta,budget)
        isnothing(ctx) && return nothing
        ctx.state=="consistent" && push!(viable,(;delta,pivots))
    end
    (;candidates=length(shifts),viable)
end

# Read only components of b adjacent to verified r inputs.
function contact_image(frame,a,b,pivots,delta,budget;writes=nothing)
    height,width=size(frame)
    pending=copy(pivots)
    seen=BitSet(pivots)
    targets=Int[]
    for j in pending
        budget[]-=length(T.FOUR_NEIGHBORS)+1
        budget[]<0 && return nothing
        for step in T.FOUR_NEIGHBORS
            k=move_site(j,step,height,width)
            (iszero(k) || k in seen || D.ink(frame,k)!=b) && continue
            push!(seen,k)
            push!(pending,k)
            t=move_site(k,delta,height,width)
            (iszero(t) || D.ink(frame,t)!=a) && continue
            isnothing(writes) || D.paint(get(writes,t,0),a)==b || return false
            push!(targets,t)
        end
    end
    sort!(targets)
end

# A component is fixed by the row and its exact starting sites. After
# deletion recompute the pivots before considering a previous traversal.
function incidence_component(g,i,frame,a,b,starts,delta,budget;writes=nothing)
    isnothing(g.projection) && return contact_image(frame,a,b,starts,delta,budget;writes)
    budget[]-=1+length(starts)
    budget[]<0 && return nothing
    key=(i,a,b,delta,starts)
    memo=g.projection.components
    haskey(memo,key) && return memo[key]
    image=contact_image(frame,a,b,starts,delta,budget;writes)
    isnothing(image) || (memo[key]=image)
    image
end

# The anchor equation already proved the empty rows empty. Check
# equality on every positive row, down to each position.
function contact_substitution(d,g,a,b,actual,expected,hits,delta,budget)
    reverse=(-delta[1],-delta[2])
    h,w=size(d.frame)
    l=m=1
    for i in hits
        starts=Int[]
        while l<=length(actual) && first(actual[l])==i
            push!(starts,move_site(last(actual[l]),reverse,h,w))
            l+=1
        end
        s=d.samples[i]
        image=incidence_component(g,i,s.frame,a,b,starts,delta,budget;writes=s.writes)
        isnothing(image) && return nothing
        image===false && return false
        for k in image
            m<=length(expected) && expected[m]==(i,k) || return false
            m+=1
        end
        m<=length(expected) && first(expected[m])==i && return false
    end
    m==length(expected)+1
end

# Before reading a component, reject a shift that lacks even a raw
# predecessor of a required output. A witness may be outside g.active.
function contact_possible(d,f,expected,delta,budget)
    reverse=(-delta[1],-delta[2])
    h,w=size(d.frame)
    for (i,k) in expected
        budget[]-=1
        budget[]<0 && return nothing
        j=move_site(k,reverse,h,w)
        !iszero(j) && D.ink(d.samples[i].frame,j)==f.value || return false
    end
    true
end

function contact_fit(d,g,f,links,hits,cache,budget,parents)
    a,b=f.prior,f.value
    expected=g.arrivals[(a,b)]
    related=tried=verified=0
    answer=nothing
    trace(state)=(;parent=f.status,state,related,tried,verified)
    for r in links
        r==a && continue
        pair=(b,r)
        hits[pair]==hits[(a,b)] || continue
        related+=1
        choice=get(cache,pair,nothing)
        if isnothing(choice)
            # A budget stop is neither an empty image nor a reusable result.
            choice=contact_preimages(d,g,pair,budget,parents[pair])
            isnothing(choice) && return nothing
            cache[pair]=choice
        end
        tried+=choice.candidates
        for (;delta,pivots) in choice.viable
            verified+=1
            if f.offset!=delta
                possible=contact_possible(d,f,expected,delta,budget)
                isnothing(possible) && return nothing
                possible || continue
            end
            targets=incidence_component(g,0,d.frame,a,b,pivots,delta,budget)
            isnothing(targets) && return nothing
            # A working parent retains all its ports. Demand a strict extension.
            length(targets)>length(f.targets) && issubset(f.targets,targets) || continue
            ok=contact_substitution(d,g,a,b,g.incident[pair],expected,hits[pair],delta,budget)
            isnothing(ok) && return nothing
            ok || continue
            isnothing(answer) || return merge(f,(;contact=trace("ambiguous")))
            context=(;state="contact",via=r,pivots,hits=hits[pair],covered=f.targets,
                      misses=Int[],missing=Int[])
            answer=merge(f,(;offset=delta,context,targets,status="defined"))
        end
    end
    iszero(related) && return f
    isnothing(answer) && return merge(f,(;contact=trace("unresolved")))
    merge(answer,(;contact=trace("defined")))
end

function complete_contacts!(d,g,fits,budget;repair=true)
    hits=Dict{Tuple{Int,Int},Vector{Int}}()
    links=Dict{Int,Vector{Int}}()
    for (pair,events) in g.incident
        budget[]-=length(events)+1
        budget[]<0 && return false
        hits[pair]=unique(first.(events))
        push!(get!(Vector{Int},links,first(pair)),last(pair))
    end
    foreach(sort!,values(links))
    cache=Dict{Tuple{Int,Int},NamedTuple}()
    extra=NamedTuple[]
    parents=Dict((p.prior,p.value)=>p for p in fits)
    for (slot,f) in pairs(fits)
        haskey(g.arrivals,(f.prior,f.value)) || continue
        live=f.status=="defined" && f.context.state in ("consistent","repaired") &&
             !hasproperty(f.context,:timing)
        live || (repair && arrival_gap(f)) || continue
        haskey(links,f.value) || continue
        v=contact_fit(d,g,f,links[f.value],hits,cache,budget,parents)
        isnothing(v) && return false
        if live && v.context.state=="contact"
            push!(extra,v)
        else
            fits[slot]=v
        end
    end
    append!(fits,extra)
    true
end

# Both tables descend on the observed image. The first one applies to
# the current command as a whole. The second reads membership at a port.
function contact_program(d,graph,fit,budget)
    a,b=fit.prior,fit.value
    ctx=fit.context
    counts=NTuple{2,Int}[]
    present=Int[]
    actual=Int[]
    flags=Int[]
    labels=Int[]
    for i in graph.exact
        s=d.samples[i]
        donors=get(graph.index,(i,ctx.via),Int[])
        budget[]-=length(donors)
        budget[]<0 && return nothing
        pivots=contact_inputs(s.frame,donors,fit.offset,b)
        targets=contact_image(s.frame,a,b,pivots,fit.offset,budget)
        isnothing(targets) && return nothing
        inside=BitSet(targets)
        pos=neg=0
        for k in graph.active
            D.ink(s.frame,k)==a || continue
            seen=D.paint(get(s.writes,k,0),a)==b
            seen==(k in inside) || error("Contact substitution failed")
            if seen
                pos+=1
            else
                neg+=1
            end
        end
        pos==length(targets) || error("Unexpected contact arrival")
        push!(counts,(neg,pos))
        push!(present,Int(!isempty(pivots)))
        push!(actual,Int(pos>0))
        for (v,n) in ((0,neg),(1,pos))
            iszero(n) && continue
            push!(flags,v)
            push!(labels,v*(b+1))
        end
    end
    present==actual || error("Detached contact support")
    queries=[(;columns=[present],answers=actual,query=[1]),
             (;columns=[flags],answers=labels,query=[1])]
    replies=Native.structure_factors!(Native.CHANNEL[],queries)
    condition=proved_factor(queries,replies,1,collect(eachindex(present)))
    proof=proved_factor(queries,replies,2,collect(eachindex(flags)))
    condition.status==proof.status=="defined" && condition.value==1 &&
        proof.value==b+1 && !isempty(condition.eligible) || error("Unproved contact image")
    reverse=(-fit.offset[1],-fit.offset[2])
    sources=Int[move_site(k,reverse,size(d.frame)...) for k in fit.targets]
    all(k->!iszero(k) && D.ink(d.frame,k)==b,sources) || error("Invalid contact source")
    (;sources,counts,proof,condition)
end

function invoke_contact(d,g,fit,old,program,budget)
    test=old.test
    test.via==fit.context.via || error("Changed connecting role")
    donors=get(g.index,(0,test.via),Int[])
    budget[]-=length(donors)
    budget[]<0 && return nothing
    pivots=contact_inputs(d.frame,donors,old.offset,old.value)
    gate=T.finite_table(test.body.domain,test.body.values)
    pivots==fit.context.pivots && gate([Int(!isempty(pivots))])==program.condition.value==1 ||
        error("Unlicensed contact")
    targets=contact_image(d.frame,fit.prior,old.value,pivots,old.offset,budget)
    isnothing(targets) && return nothing
    targets==fit.targets || error("Changed contact image")
    reverse=(-old.offset[1],-old.offset[2])
    Int[move_site(k,reverse,size(d.frame)...) for k in targets]
end

# The same member answer can survive with a different action. Reopen
# every competitor and distinguish recovery of the entire image from
# survival of its original construction.
function contact_masks(fits,programs)
    entries=NamedTuple[]
    for (slot,p) in pairs(programs)
        p.context.state=="contact" || continue
        defined=retained=alternative=false
        for f in fits
            f.prior==p.prior && f.value==p.value || continue
            defined=true
            f.targets==p.targets && placement_supported(f.context) || continue
            if f.context.state=="contact" && f.context.via==p.context.via && f.offset==p.offset
                retained=true
            else
                alternative=true
            end
        end
        push!(entries,(;slot,retained=defined ? retained : nothing,alternative=defined ? alternative : nothing))
    end
    entries
end
