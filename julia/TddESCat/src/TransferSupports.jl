# Recover an exchange of equal, opposite boundary displacements. Index
# each band by its directly observed frontier and retain coloured members
# at offsets from that frontier. Sites occupied by a control are read as a
# separate support and remain visible when a boundary passes underneath.
struct TransferBand
    lines::UnitRange{Int}
    lower::Int
    start::Vector{Int}
    markings::Dict{RebindPoint,UInt8}
end

struct RebindTransfer
    sites::Matrix{Int}
    colors::Tuple{UInt8,UInt8}
    controls::BitSet
    trigger::UInt8
    ports::Dict{Int,RebindPoint}
    bands::Vector{TransferBand}
    step::Int
    evidence::Vector{RebindEvent}
    refuted::Dict{RebindPoint,RebindEvent}
    quiet::Set{UInt8}
    active_elsewhere::Set{UInt8}
end

function transfer_phase(sites,colors,controls,frame,lines)
    left,right=colors
    phase=nothing
    for line in lines
        stop=size(sites,2)
        sites[line,stop] in controls && continue
        while stop>0 && frame[sites[line,stop]]==right
            stop-=1
        end
        any(k->frame[sites[line,k]]==left,1:stop) || continue
        !isnothing(phase) && stop!=phase && return nothing
        phase=stop
    end
    phase
end

function transfer_phases(model,frame)
    result=Int[]
    for band in model.bands
        v=transfer_phase(model.sites,model.colors,model.controls,frame,band.lines)
        isnothing(v) && return nothing
        push!(result,v)
    end
    result
end

function transfer_band(sites,colors,controls,frame,lines)
    phase=transfer_phase(sites,colors,controls,frame,lines)
    isnothing(phase) && return nothing
    markings=Dict{RebindPoint,UInt8}()
    start=Int[]
    for j in lines
        initial=findfirst(k->frame[sites[j,k]]==first(colors),1:phase)
        isnothing(initial) && return nothing
        push!(start,initial)
        for k in initial:phase
            site=sites[j,k]
            site in controls && continue
            value=frame[site]
            value ∉ colors && (markings[(j,k-phase)]=value)
        end
    end
    # The two bands must remain distinguishable along their common
    # separator. Measure where the separator ends from the public image.
    lower=0
    for j in (first(lines)-1,last(lines)+1)
        j in axes(sites,1) || continue
        k=size(sites,2)
        while k>0 && frame[sites[j,k]] ∉ colors
            k-=1
        end
        lower=max(lower,k)
    end
    lower=max(lower,maximum(start)-1)
    lower<=phase ? TransferBand(lines,lower,start,markings) : nothing
end

transfer_start(band,line)=band.start[line-first(band.lines)+1]

function transfer_lines(sites,frame,colors,controls)
    zones=UnitRange{Int}[]
    start=0
    for j in axes(sites,1)
        site=sites[j,end]
        if site in controls || frame[site] in colors
            start==0 && (start=j)
        elseif start!=0
            push!(zones,start:j-1)
            start=0
        end
    end
    start==0 || push!(zones,start:size(sites,1))
    zones
end

# Bind matched control supports on opposite sides of the same gap.
function transfer_layout(sites,groups,colors,trigger,clicked,frame)
    controls=BitSet(i for g in groups for i in g)
    zones=transfer_lines(sites,frame,colors,controls)
    length(zones)>1 || return nothing
    controls_at=Dict(i=>g for g in groups for i in g)
    pairs=Tuple{Int,Int,Vector{Int},Vector{Int}}[]
    for i in 1:length(zones)-1
        a=sites[last(zones[i]),end]
        b=sites[first(zones[i+1]),end]
        haskey(controls_at,a) && haskey(controls_at,b) || continue
        push!(pairs,(i,i+1,controls_at[a],controls_at[b]))
    end
    isempty(pairs) && return nothing
    selected=sort!(unique!(Int[i for pair in pairs for i in pair[1:2]]))
    bands=TransferBand[]
    remap=Dict{Int,Int}()
    for i in selected
        band=transfer_band(sites,colors,controls,frame,zones[i])
        isnothing(band) && return nothing
        push!(bands,band)
        remap[i]=length(bands)
    end
    ports=Dict{Int,RebindPoint}()
    for (i,j,a,b) in pairs
        for (source,target,members) in ((i,j,a),(j,i,b))
            for site in members
                p=(remap[source],remap[target])
                get(ports,site,p)==p || return nothing
                ports[site]=p
            end
        end
    end
    haskey(ports,clicked) || return nothing
    (;controls,ports,bands,sites,colors,trigger)
end

function transfer_site(frame,cmd)
    cmd[1]==6 ? cmd[2]*size(frame,1)+cmd[3]+1 : 0
end

function transfer_destination(model,phases,port)
    a,b=port
    next=copy(phases)
    next[a]+=model.step
    next[b]-=model.step
    for i in port
        model.bands[i].lower<=next[i]<=size(model.sites,2) || return phases
    end
    next
end

function transfer_paint(model,phases,next)
    dst=Dict{Int,UInt8}()
    for i in eachindex(phases)
        u,v=phases[i],next[i]
        u==v && continue
        band=model.bands[i]
        for j in band.lines, k in min(u,v)+1:max(u,v)
            site=model.sites[j,k]
            site in model.controls && continue
            dst[site]=k<=v ? first(model.colors) : last(model.colors)
        end
        for ((j,d),_) in band.markings
            k=u+d
            k in axes(model.sites,2) || return nothing
            site=model.sites[j,k]
            site in model.controls && continue
            dst[site]=k<=v ? first(model.colors) : last(model.colors)
        end
        for ((j,d),value) in band.markings
            k=v+d
            transfer_start(band,j)<=k<=size(model.sites,2) || return nothing
            site=model.sites[j,k]
            site in model.controls || (dst[site]=value)
        end
    end
    dst
end

function transfer_matches(model,frame,phases)
    all(i->frame[i]==model.trigger,model.controls) || return false
    for (i,band) in pairs(model.bands)
        face=phases[i]
        band.lower<=face<=size(model.sites,2) || return false
        for (line,d) in keys(band.markings)
            transfer_start(band,line)<=face+d<=size(model.sites,2) || return false
        end
        for j in band.lines, k in transfer_start(band,j):size(model.sites,2)
            site=model.sites[j,k]
            site in model.controls && continue
            substrate=model.colors[k<=face ? 1 : 2]
            frame[site]==get(band.markings,(j,k-face),substrate) || return false
        end
    end
    true
end

function transfer_exact(model,row,phases,next)
    prediction=transfer_paint(model,phases,next)
    isnothing(prediction) && return false
    for band in model.bands, j in band.lines, k in transfer_start(band,j):size(model.sites,2)
        site=model.sites[j,k]
        get(prediction,site,row.before[site])==row.after[site] || return false
    end
    true
end

function transfer_candidate(layout,row,clicked)
    a=transfer_phases(layout,row.before)
    b=transfer_phases(layout,row.after)
    (isnothing(a) || isnothing(b)) && return nothing
    port=layout.ports[clicked]
    step=b[first(port)]-a[first(port)]
    step==0 && return nothing
    model=RebindTransfer(layout.sites,layout.colors,layout.controls,layout.trigger,layout.ports,
        layout.bands,step,RebindEvent[],Dict(),Set(),Set())
    transfer_matches(model,row.before,a) && transfer_matches(model,row.after,b) || return nothing
    transfer_destination(model,a,port)==b && transfer_exact(model,row,a,b) || return nothing
    model
end

function transfer_discover(roles,row)
    row.command[1]==6 || return nothing
    frame=row.before
    h,w=size(frame)
    clicked=transfer_site(frame,row.command)
    trigger=frame[clicked]
    trigger==row.after[clicked] || return nothing
    selected=nothing
    for (body,key) in roles
        (body.mixed || key[3]<=1 || body.primary!=trigger) && continue
        if any(p->(body.column+p[1],body.row+p[2])==row.command[2:3],body.form)
            selected=body
            break
        end
    end
    isnothing(selected) && return nothing
    changes=Set{Tuple{UInt8,UInt8}}()
    for i in eachindex(frame)
        a,b=frame[i],row.after[i]
        a!=b && a!=trigger && b!=trigger && push!(changes,(a,b))
    end
    filter!(t->reverse(t) in changes,changes)
    isempty(changes) && return nothing
    family=Vector{Int}[]
    for (body,_) in roles
        !body.mixed && body.form==selected.form || continue
        sites=Int[(body.column+x)*h+body.row+y+1 for (x,y,_) in body.form]
        all(i->row.after[i]==trigger,sites) && push!(family,sites)
    end
    length(family)>1 || return nothing
    result=nothing
    group=findfirst(g->clicked in g,family)
    isnothing(group) && return nothing
    for swap in (false,true), reverse_axis in (false,true)
        axis=reshape(collect(1:h*w),h,w)
        swap && (axis=permutedims(axis))
        reverse_axis && reverse!(axis;dims=2)
        position(i)=swap ? rem(i-1,h)+1 : div(i-1,h)+1
        orient(i)=reverse_axis ? size(axis,2)+1-position(i) : position(i)
        limit=maximum(orient,family[group])
        groups=filter(g->maximum(orient,g)==limit,family)
        length(groups)>1 || continue
        sites=axis[:,1:limit]
        for colors in changes
            layout=transfer_layout(sites,groups,colors,trigger,clicked,frame)
            isnothing(layout) && continue
            model=transfer_candidate(layout,row,clicked)
            isnothing(model) && continue
            isnothing(result) || return nothing
            result=model
        end
    end
    result
end


function transfer_observe!(model,row)
    phases=transfer_phases(model,row.before)
    !isnothing(phases) && transfer_matches(model,row.before,phases) || return false
    push!(model.evidence,row)
    clicked=transfer_site(row.before,row.command)
    clicked==0 && return true
    port=get(model.ports,clicked,nothing)
    if isnothing(port)
        registry=transfer_exact(model,row,phases,phases) ? model.quiet : model.active_elsewhere
        push!(registry,row.before[clicked])
    else
        next=transfer_destination(model,phases,port)
        transfer_exact(model,row,phases,next) || (model.refuted[port]=row)
    end
    true
end

function transfer_remember!(memory,row,roles)
    model=memory.transfer
    if !isnothing(model)
        if size(row.before)==size(first(model.evidence).before) && transfer_observe!(model,row)
            return
        end
        memory.transfer=nothing
    end
    row.before==row.after && return
    model=transfer_discover(roles,row)
    isnothing(model) && return
    # An earlier counterexample may precede the first positive transfer.
    for prior in memory.records
        size(prior.before)==size(row.before) && transfer_observe!(model,prior)
    end
    memory.transfer=model
end

function transfer_witness(model,records,phases,i,line,k,site,value)
    any(r->r.before[site]==r.after[site]==value,records) && return true
    band=model.bands[i]
    for row in records
        prior=transfer_phase(model.sites,model.colors,model.controls,row.before,band.lines)
        isnothing(prior) && continue
        d=k-phases[i]+prior
        d in axes(model.sites,2) || continue
        member=model.sites[line,d]
        member in model.controls && continue
        row.before[member]==row.after[member]==value && return true
    end
    false
end

function transfer_predict!(taken,memory,frame,command,trace,held,requested,clock)
    model=memory.transfer
    isnothing(model) && return
    site=transfer_site(frame,command)
    port=get(model.ports,site,nothing)
    isnothing(port) && isempty(requested) && return
    phases=transfer_phases(model,frame)
    !isnothing(phases) && transfer_matches(model,frame,phases) || return
    records=model.evidence
    if isnothing(port)
        value=frame[site]
        value!=model.trigger && value in model.quiet && value ∉ model.active_elsewhere || return
        next=phases
    else
        if haskey(model.refuted,port)
            conflict=(model.refuted[port],)
            isnothing(trace) || rebind_note!(trace,:transfer,:counterexample,records;support=(),conflict)
            return
        end
        next=transfer_destination(model,phases,port)
    end
    prediction=transfer_paint(model,phases,next)
    isnothing(prediction) && return
    h=size(frame,1)
    dst=Dict{RebindPoint,UInt8}()
    for (index,value) in prediction
        frame[index]==value && continue
        dst[(div(index-1,h),rem(index-1,h))]=value
    end
    queried=BitSet(x*h+y+1 for (x,y,a,_) in requested if checkbounds(Bool,frame,y+1,x+1) &&
        frame[y+1,x+1]==a && !haskey(clock,x*h+y+1) && !haskey(dst,(x,y)))
    if !isnothing(port) && next==phases
        # A rejected joint displacement also contests a one-sided proposal.
        # Demand observed holds, just as for external requested writes.
        for (i,d) in zip(port,(model.step,-model.step))
            band=model.bands[i]
            a,b=minmax(phases[i],phases[i]+d)
            for j in band.lines, k in max(1,a+1):min(size(model.sites,2),b)
                push!(queried,model.sites[j,k])
            end
            for ((j,offset),_) in band.markings
                push!(queried,model.sites[j,phases[i]+offset])
            end
        end
    end
    if !isempty(queried)
        for (i,band) in pairs(model.bands), j in band.lines, k in transfer_start(band,j):size(model.sites,2)
            index=model.sites[j,k]
            index in queried && !haskey(clock,index) || continue
            value=frame[index]
            transfer_witness(model,records,phases,i,j,k,index,value) || continue
            dst[(div(index-1,h),rem(index-1,h))]=value
        end
    end
    isempty(dst) || rebind_commit!(taken,dst,trace,:transfer,frame,records;held)
end
