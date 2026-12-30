# Relate the targets of a public change to earlier *inputs* on the
# observed support. Positions name ports, never output colours. A candidate
# survives only if its image is exactly the arrival set on EVERY comparable
# row, including unchanged cells and commands with no such arrival.
const PLACEMENT="experiment-search/placement/"
placement_key(problem)=PLACEMENT*problem

function move_site(k,offset,height,width)
    x,y=D.point(width,k).+offset
    0<=x<width && 0<=y<height ? D.site(width,x,y) : 0
end

function position_constraints(d,c,kept,budget;focus=nothing,basis=nothing,ordered=false,
                              projection=nothing,removed=nothing)
    active=BitSet()
    exact=Int[]
    arrivals=Dict{Tuple{Int,Int},Vector{Tuple{Int,Int}}}()
    incident=ordered && !isnothing(focus) ? empty(arrivals) : arrivals
    history=ordered && !isnothing(focus) ? Dict{Tuple{Int,Int},Dict{Int,Vector{Int}}}() : nothing
    if !isnothing(projection)
        part=retained_incidence(projection,removed,kept,arrivals,incident,focus,budget)
        isnothing(part) && return nothing
        (;active,exact,history)=part
    else
        for i in kept
            s=d.samples[i]
            budget[]-=length(s.writes)+1
            budget[]<0 && return nothing
            union!(active,keys(s.writes))
            same=s.command==c
            same && push!(exact,i)
            same || !isnothing(history) || continue
            for k in sort!(collect(keys(s.writes)))
                pair=D.ends(s.writes[k])
                if isnothing(focus) || first(pair) in focus
                    same && push!(get!(Vector{Tuple{Int,Int}},arrivals,pair),(i,k))
                elseif ordered && same
                    push!(get!(Vector{Tuple{Int,Int}},incident,pair),(i,k))
                end
                if !isnothing(history)
                    times=get!(Dict{Int,Vector{Int}},history,pair)
                    push!(get!(Vector{Int},times,i),k)
                end
            end
        end
    end
    frames=[exact;0]
    index=Dict{Tuple{Int,Int},Vector{Int}}()
    colours=BitSet(last(t) for t in keys(arrivals))
    if incident!==arrivals
        # A focused answer a -> b may depend on any b -> r. Keep
        # these exact rows when reopening competitors after deletion.
        rows=Set((b,unique(first.(events))) for ((_,b),events) in arrivals)
        filter!(p->first(first(p)) in colours && (first(first(p)),unique(first.(last(p)))) in rows,incident)
        merge!(incident,arrivals)
        union!(colours,(last(p) for p in keys(incident)))
    end
    if isnothing(basis)
        budget[]-=length(frames)*length(active)
        budget[]<0 && return nothing
        for i in frames
            frame=iszero(i) ? d.frame : d.samples[i].frame
            for k in active
                v=D.ink(frame,k)
                v in colours && push!(get!(Vector{Int},index,(i,v)),k)
            end
        end
    else
        # Only raw frame positions are shared. Dropping rows can remove
        # active positions but never introduce new ones. Reopen every
        # candidate, even when the entire source index is still usable.
        budget[]-=length(frames)*length(colours)
        budget[]<0 && return nothing
        if length(active)==length(basis.active)
            index=basis.index
        else
            for i in frames, v in colours
                points=get(basis.index,(i,v),nothing)
                isnothing(points) && continue
                budget[]-=length(points)
                budget[]<0 && return nothing
                index[i,v]=Int[k for k in points if k in active]
            end
        end
    end
    positives=Dict{NTuple{2,Int},Tuple{Int,Vector{NTuple{2,Int}}}}()
    (;active,exact,arrivals,index,history,incident,projection,removed,positives)
end

# An input that passes the positive equations can still add spurious
# targets. A command-wide condition cannot silence a positive row without
# losing its required targets. On an empty row such a repair is possible.
function projected_offsets(d,pair,positive,exact,donors,candidates,budget,diagram,basis)
    prior,value=pair
    height,width=size(d.frame)
    required=BitSet(i for (i,_) in positive)
    silent=Int[i for i in exact if i ∉ required]
    viable=empty(candidates)
    offset=nothing
    for delta in candidates
        viable_here=true
        extra=false
        for rows in (required,silent)
            extra=false
            for i in rows
                if !isnothing(diagram.projection)
                    hit=excess_witness(d,diagram.projection,diagram.active,basis.index,pair,delta,i,budget)
                    isnothing(hit) && return nothing
                    extra=hit
                    extra && break
                    continue
                end
                s=d.samples[i]
                for k in donors(i)
                    budget[]-=1
                    budget[]<0 && return nothing
                    t=move_site(k,delta,height,width)
                    iszero(t) && continue
                    D.ink(s.frame,t)==prior || continue
                    if D.paint(get(s.writes,t,0),prior)!=value
                        extra=true
                        break
                    end
                end
                extra && break
            end
            if extra
                viable_here=rows===silent
                break
            end
        end
        viable_here || continue
        push!(viable,delta)
        extra && continue
        isnothing(offset) || return (;status="ambiguous",viable,offset=nothing)
        offset=delta
    end
    (;status="checked",viable,offset)
end

function position_fibre(d,diagram,pair,budget;repair=true,screen=false,basis=nothing)
    (;active,exact,arrivals,index)=diagram
    prior,value=pair
    height,width=size(d.frame)
    positive=arrivals[pair]
    empty=Int[]
    donors(i)=get(index,(i,value),empty)
    # Any solution transports some input to this witness. Start with
    # the smallest inverse image, then intersect the other constraints.
    i,target=positive[argmin([length(donors(i)) for (i,_) in positive])]
    initial=length(donors(i))
    previous=isnothing(diagram.projection) ? nothing : basis.positives[pair]
    if !isnothing(previous) && length(positive)==first(previous)
        candidates=last(previous)
        budget[]-=length(candidates)+1
        budget[]<0 && return nothing
        if length(active)!=length(basis.active)
            candidates=retained_offsets(diagram.projection,diagram.removed,d,pair,positive,candidates,budget)
            isnothing(candidates) && return nothing
        end
    else
        budget[]-=length(donors(i))
        budget[]<0 && return nothing
        candidates=[D.point(width,target).-D.point(width,k) for k in donors(i)]
        for (j,k) in positive
            isempty(candidates) && break
            budget[]-=length(candidates)
            budget[]<0 && return nothing
            filter!(candidates) do shift
                source=move_site(k,(-shift[1],-shift[2]),height,width)
                source in active && D.ink(d.samples[j].frame,source)==value
            end
        end
    end
    isnothing(basis) && (diagram.positives[pair]=(length(positive),candidates))
    matched=length(candidates)
    offset=context=nothing
    function result(status;targets=Int[])
        (;prior,value,initial,matched,arrivals=length(positive),status,offset,targets,context)
    end
    if screen
        tested=projected_offsets(d,pair,positive,exact,donors,candidates,budget,diagram,basis)
        isnothing(tested) && return nothing
        tested.status=="ambiguous" && return result("ambiguous")
        offset=tested.offset
        candidates=tested.viable
    else
        for delta in candidates
            # The positive inclusion is already proven. A single additional
            # prediction disproves the reverse inclusion.
            hits=0
            for j in exact
                points=donors(j)
                budget[]-=length(points)
                budget[]<0 && return nothing
                for k in points
                    t=move_site(k,delta,height,width)
                    !iszero(t) && D.ink(d.samples[j].frame,t)==prior && (hits+=1)
                end
                hits>length(positive) && break
            end
            hits==length(positive) || continue
            if !isnothing(offset)
                offset=nothing
                return result("ambiguous")
            end
            offset=delta
        end
    end
    if isnothing(offset)
        iszero(matched) && return result("missing")
        repair || return result("conflict")
        revised=repair_position(d,diagram,pair,candidates,budget)
        isnothing(revised) && return nothing
        revised isa String && return result(revised)
        offset,context=revised.delta,revised.context
        context.state=="repaired" || return result(context.state)
    end
    budget[]-=length(donors(0))
    budget[]<0 && return nothing
    targets=Int[]
    for k in donors(0)
        t=move_site(k,offset,height,width)
        !iszero(t) && D.ink(d.frame,t)==prior && push!(targets,t)
    end
    isempty(targets) && return result("outside")
    if isnothing(context)
        context=position_context(d,diagram,pair,offset,budget)
        isnothing(context) && return nothing
        context===false && error("Placement contradicts exact image")
    end
    result("defined";targets)
end

function position_solve(d,c,kept,budget;repair=true,ordered=false,origins=nothing,
                        focus=nothing,basis=nothing,projection=nothing,removed=nothing,endpoint=nothing)
    graph=position_constraints(d,c,kept,budget;focus,basis,ordered,projection,removed)
    isnothing(graph) && return nothing
    fits=NamedTuple[]
    allpairs=graph.incident===graph.arrivals ? graph : merge(graph,(;arrivals=graph.incident))
    for pair in sort!(collect(keys(graph.incident)))
        r=position_fibre(d,allpairs,pair,budget;repair=repair && haskey(graph.arrivals,pair),screen=!isnothing(focus),basis)
        isnothing(r) && return nothing
        push!(fits,r)
    end
    if ordered
        complete_arrivals!(d,graph,kept,origins,fits,budget;repair) || return nothing
        complete_contacts!(d,graph,fits,budget;repair) || return nothing
        repair && !complete_reciprocals!(d,graph,fits,budget,endpoint) && return nothing
        isnothing(focus) || filter!(f->f.prior in focus,fits)
    end
    (;graph,fits)
end

# Compile the surviving relation on its measured image. Quotient targets
# by the incident preimage and actual effect on each observation. Duplicate
# points within a class remain in the count and in the source digest.
function position_program(d,graph,fit,budget=Ref(COMMAND_BUDGET))
    fit.context.state=="contact" && return contact_program(d,graph,fit,budget)
    fit.context.state=="successor" && return successor_program(d,graph,fit)
    (;prior,value,offset,targets)=fit
    height,width=size(d.frame)
    input=Int[]
    labels=Int[]
    counts=NTuple{2,Int}[]
    reciprocal=fit.context.state=="reciprocal"
    eligible(j)=reciprocal ? !iszero(j) : j in graph.active
    source(k)=move_site(k,(-offset[1],-offset[2]),height,width)
    for i in graph.exact
        s=d.samples[i]
        pos=neg=0
        for k in graph.active
            D.ink(s.frame,k)==prior || continue
            j=source(k)
            read=i ∉ fit.context.misses && eligible(j) && D.ink(s.frame,j)==value
            seen=D.paint(get(s.writes,k,0),prior)==value
            read==seen || error("Position image failed substitution")
            if seen
                pos+=1
            else
                neg+=1
            end
        end
        push!(counts,(neg,pos))
        for (v,n) in ((0,neg),(1,pos))
            iszero(n) && continue
            push!(input,v)
            push!(labels,iszero(v) ? 0 : value+1)
        end
    end
    sources=source.(targets)
    all(j->eligible(j) && D.ink(d.frame,j)==value,sources) || error("Unknown source")
    q=(;columns=[input],answers=labels,query=[1])
    proof=proved_factor([q],Native.structure_factors!(Native.CHANNEL[],[q]),1,collect(eachindex(input)))
    proof.status=="defined" && proof.value==value+1 || error("No supported translation")
    condition=position_condition_proof(fit.context)
    base=(;sources,counts,proof,condition)
    hasproperty(fit.context,:timing) || return base
    merge(base,(;alternative=timing_test(d,graph,fit.context.timing)))
end

placement_supported(ctx)=isempty(ctx.missing) && !hasproperty(ctx,:timing) && get(ctx,:guard,true)

# Compare the same pair of whole images after re-solving. If the nonempty
# alternative has itself changed, the old question is no longer available.
function timing_masks(fits,programs)
    comparisons=NamedTuple[]
    for (slot,p) in pairs(programs)
        hasproperty(p.context,:timing) || continue
        k=findfirst(f->f.prior==p.prior && f.value==p.value && f.targets==p.targets,fits)
        retained=isnothing(k) ? nothing : hasproperty(fits[k].context,:timing)
        push!(comparisons,(;slot,retained))
    end
    comparisons
end

function position_answers(fits,targets)
    answers=Dict{Int,Int}()
    for f in fits, k in f.targets
        get!(answers,k,f.value)==f.value || (answers[k]=-1)
    end
    [get(answers,k,-1) for k in targets]
end

function placement_masks(d,c,origins,rows;repair=true,ordered=false,basis=nothing,programs=(),endpoint=nothing)
    masks=NamedTuple[]
    budget=Ref(COMMAND_BUDGET)
    # A competing answer at k must start at its current colour. Rebuild
    # support from every retained write, keeping ALL results at these colours.
    focus=BitSet(p.prior for p in rows)
    groups=filter(!isnothing,unique(origins))
    projection=length(groups)>1 && !isnothing(basis) && ordered ?
        incidence_projection(d,c,origins,budget) : nothing
    for origin in groups
        kept=findall(x->x!=origin,origins)
        budget[]-=sum(length(p.sites) for p in rows)
        budget[]<0 && break
        result=position_solve(d,c,kept,budget;repair,ordered,origins,focus,basis,projection,endpoint,removed=origin)
        isnothing(result) && break
        sites=Int[k for p in rows for k in p.sites]
        table=Dict(zip(sites,position_answers(result.fits,sites)))
        answers=map(rows) do p
            values=Int[table[k] for k in p.sites]
            allequal(values) && first(values)>=0 ? first(values) : nothing
        end
        # Reopen every competitor after deletion. A repaired application
        # must survive on a common domain, not just as a possible trial.
        live=[f for f in result.fits if !isempty(f.targets) && placement_supported(f.context)]
        qualified=Dict(zip(sites,position_answers(live,sites)))
        admitted=map(rows) do p
            all(k->qualified[k]==p.value && table[k]==p.value,p.sites)
        end
        contrast=timing_masks(result.fits,programs)
        entry=(;origin,answers,admitted)
        contacts=contact_masks(result.fits,programs)
        isempty(contrast) || (entry=merge(entry,(;contrast)))
        isempty(contacts) || (entry=merge(entry,(;contacts)))
        push!(masks,entry)
    end
    (;masks,spent=COMMAND_BUDGET-max(budget[],0),complete=budget[]>=0)
end
