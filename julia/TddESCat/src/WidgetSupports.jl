# Infer a clickable domain from an exchanged pair of supports, then
# check all members of the associated response in each public prefix.
struct WidgetPart
    old::UInt8
    new::UInt8
    cells::Vector{RebindPoint}
end

struct WidgetVisit
    row::RebindEvent
    parts::Vector{WidgetPart}
    effects::Vector{WidgetPart}
    support::Vector{RebindEvent}
end

struct WidgetPair
    first::Set{RebindPoint}
    second::Set{RebindPoint}
    visit::WidgetVisit
end

mutable struct WidgetRule
    support::Vector{RebindEvent}
    domain::Set{RebindPoint}
    guard::Dict{RebindPoint,UInt8}
    writes::Dict{RebindPoint,UInt8}
    disputed::Union{Nothing,RebindEvent}
end

mutable struct WidgetMark
    colors::Tuple{UInt8,UInt8}
    ground::UInt8
    shape::Vector{RebindPoint}
    examples::Vector{Tuple{WidgetVisit,WidgetPart}}
    confirmed::Bool
    endpoints::Set{UInt8}
    disputed::Dict{Tuple{UInt8,Bool},RebindEvent}
    fixed::Dict{Tuple{UInt8,UInt8},RebindEvent}
    changed::Dict{Tuple{UInt8,UInt8},RebindEvent}
end

include("EnclosureSupports.jl")
include("SeamSupports.jl")

struct RebindWidget
    visits::Vector{WidgetVisit}
    pairs::Vector{WidgetPair}
    rules::Vector{WidgetRule}
    marks::Vector{WidgetMark}
    enclosures::Vector{Enclosure}
    seams::Vector{SeamRule}
end

function widget_parts(row)
    before=row.before
    after=row.after
    seen=falses(size(before))
    queue=RebindPoint[]
    parts=WidgetPart[]
    for index in CartesianIndices(before)
        seen[index] && continue
        a,b=before[index],after[index]
        a==b && continue
        seen[index]=true
        push!(queue,(index[2],index[1]))
        points=RebindPoint[]
        while !isempty(queue)
            x,y=pop!(queue)
            push!(points,(x-1,y-1))
            for (u,v) in ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
                checkbounds(Bool,before,v,u) && !seen[v,u] && before[v,u]==a && after[v,u]==b || continue
                push!(queue,(u,v))
                seen[v,u]=true
            end
        end
        push!(parts,WidgetPart(a,b,sort!(points)))
    end
    parts
end

function widget_shift(a,b)
    length(a)==length(b) || return nothing
    step=first(b) .- first(a)
    all(a[i] .+ step == b[i] for i in eachindex(a)) ? step : nothing
end

# A recurring translated component can be independent of the selected
# control. Separate it only on two equal nonzero shifts with an input
# that does not follow the same translation.
function widget_sweep(first_visit,last_visit,row,part)
    last_visit.row.continuous && row.continuous || return false
    for previous in last_visit.parts
        part.old==previous.old && part.new==previous.new || continue
        step=widget_shift(previous.cells,part.cells)
        (isnothing(step) || step==(0,0)) && continue
        row.command[2:3] .- last_visit.row.command[2:3] == step && continue
        for earlier in first_visit.parts
            part.old==earlier.old && part.new==earlier.new || continue
            widget_shift(earlier.cells,previous.cells)==step || continue
            first_visit.row.command[2:3] in earlier.cells && continue
            last_visit.row.command[2:3] in previous.cells && continue
            row.command[2:3] in part.cells || return true
        end
    end
    false
end

function widget_visit(mem,model,row)
    parts=widget_parts(row)
    effects=WidgetPart[]
    support=RebindEvent[row]
    if length(model.visits)>=2 && model.visits[end-1].row===mem.records[end-2] &&
            last(model.visits).row===mem.records[end-1]
        a,b=model.visits[end-1],last(model.visits)
        for part in parts
            widget_sweep(a,b,row,part) || push!(effects,part)
        end
        length(effects)==length(parts) || append!(support,(a.row,b.row))
    else
        append!(effects,parts)
    end
    WidgetVisit(row,parts,effects,support)
end

function widget_isometric(a,b)
    length(a)==length(b) || return false
    !isnothing(widget_shift(a,b)) && return true
    for swapped in (false,true), xsign in (-1,1), ysign in (-1,1)
        trial=sort!(RebindPoint[swapped ? (xsign*y,ysign*x) : (xsign*x,ysign*y) for (x,y) in a])
        !isnothing(widget_shift(trial,b)) && return true
    end
    false
end

# Find finite holes by flooding the exterior of the measured support.
# A bounding box alone would incorrectly include open notches.
function widget_domain(cells)
    left,right=extrema(first,cells)
    top,bottom=extrema(last,cells)
    left<right && top<bottom || return nothing
    field=trues(right-left+3,bottom-top+3)
    for (x,y) in cells
        field[x-left+2,y-top+2]=false
    end
    pending=RebindPoint[(1,1)]
    field[1,1]=false
    while !isempty(pending)
        x,y=pop!(pending)
        for (u,v) in ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
            checkbounds(Bool,field,u,v) && field[u,v] || continue
            field[u,v]=false
            push!(pending,(u,v))
        end
    end
    any(field) || return nothing
    domain=Set(cells)
    for p in findall(field)
        push!(domain,(p[1]+left-2,p[2]+top-2))
    end
    domain
end

function widget_exchange(visit)
    clicked=visit.row.command[2:3]
    result=nothing
    for a in visit.effects
        left,right=extrema(first,a.cells)
        left<=clicked[1]<=right || continue
        top,bottom=extrema(last,a.cells)
        top<=clicked[2]<=bottom || continue
        primary=widget_domain(a.cells)
        !isnothing(primary) && clicked in primary || continue
        for b in visit.effects
            a.old==b.new && a.new==b.old || continue
            !isnothing(widget_shift(a.cells,b.cells)) || continue
            secondary=widget_domain(b.cells)
            !isnothing(secondary) && isdisjoint(primary,secondary) || continue
            isnothing(result) || return nothing
            result=WidgetPair(primary,secondary,visit)
        end
    end
    result
end

function widget_matches(rule,frame,command)
    size(frame)==size(first(rule.support).before) && command[2:3] in rule.domain &&
        all(frame[y+1,x+1]==v for ((x,y),v) in rule.guard)
end

function widget_check!(rule,row)
    isnothing(rule.disputed) && widget_matches(rule,row.before,row.command) || return
    if any(row.after[y+1,x+1]!=v for ((x,y),v) in rule.writes)
        rule.disputed=row
    end
    nothing
end

# Before applying the response backwards, require every coupled
# component to have a companion. Leave a unique, unexplained residual
# unresolved instead of inverting it along with the observed exchange.
function widget_coupled(effects)
    groups=Dict{Tuple{UInt8,UInt8,Int},Vector{WidgetPart}}()
    for part in effects
        key=(minmax(part.old,part.new)...,length(part.cells))
        push!(get!(Vector{WidgetPart},groups,key),part)
    end
    for group in values(groups), part in group
        any(q->q!==part && widget_isometric(part.cells,q.cells),group) || return false
    end
    true
end

function widget_install!(model,pair,visit,domain,reverse)
    widget_coupled(visit.effects) || return
    row=visit.row
    a,b=reverse ? (row.after,row.before) : (row.before,row.after)
    guard=Dict((x,y)=>a[y+1,x+1] for (x,y) in union(pair.first,pair.second))
    writes=Dict{RebindPoint,UInt8}()
    for part in visit.effects, (x,y) in part.cells
        guard[(x,y)]=a[y+1,x+1]
        writes[(x,y)]=b[y+1,x+1]
    end
    any(r->r.domain==domain && r.guard==guard && r.writes==writes,model.rules) && return
    rule=WidgetRule(unique!(vcat(visit.support,pair.visit.support)),domain,guard,writes,nothing)
    for prior in model.visits
        widget_check!(rule,prior.row)
    end
    push!(model.rules,rule)
end

# A formerly unexplained response can belong to an already-selected
# control. Its unchanged domain and all changed sites must bind together.
function widget_external!(model,pair,visit)
    isempty(visit.effects) && return
    row=visit.row
    size(row.before)==size(pair.visit.row.before) || return
    clicked=row.command[2:3]
    domain=clicked in pair.first ? pair.first : clicked in pair.second ? pair.second : nothing
    isnothing(domain) && return
    for part in visit.effects, point in part.cells
        (point in pair.first || point in pair.second) && return
    end
    for a in visit.effects, b in visit.effects
        a.old==b.new && a.new==b.old && widget_isometric(a.cells,b.cells) || continue
        widget_install!(model,pair,visit,domain,false)
        return
    end
end

function widget_remember!(mem,row)
    row.command[1]==6 || return
    if isnothing(mem.widget)
        mem.widget=RebindWidget(WidgetVisit[],WidgetPair[],WidgetRule[],WidgetMark[],Enclosure[],SeamRule[])
    end
    model=mem.widget
    visit=widget_visit(mem,model,row)
    push!(model.visits,visit)
    enclosure_remember!(model,visit)
    seam_remember!(model,visit)
    widget_mark_remember!(model,visit)
    for rule in model.rules
        widget_check!(rule,row)
    end
    pair=widget_exchange(visit)
    if !isnothing(pair)
        if !any(p->(p.first==pair.first && p.second==pair.second) ||
                (p.second==pair.first && p.first==pair.second),model.pairs)
            push!(model.pairs,pair)
            for prior in model.visits
                widget_external!(model,pair,prior)
            end
        end
        widget_install!(model,pair,visit,pair.first,false)
        widget_install!(model,pair,visit,pair.second,true)
    else
        for p in model.pairs
            widget_external!(model,p,visit)
        end
    end
    nothing
end

function widget_predict!(taken,mem,frame,command,trace,held,clock)
    model=mem.widget
    isnothing(model) && return
    enclosure_predict!(taken,model,frame,command,trace,held,clock)
    seam_predict!(taken,model,frame,command,trace,held,clock)
    widget_mark_predict!(taken,model,frame,command,trace,held,clock)
    rules=filter(r->widget_matches(r,frame,command),model.rules)
    isempty(rules) && return
    rows=RebindEvent[v.row for v in model.visits]
    support=unique!(RebindEvent[r for rule in rules for r in rule.support])
    dst=first(rules).writes
    disputed=RebindEvent[r.disputed for r in rules if !isnothing(r.disputed)]
    if !isempty(disputed) || !all(r->r.writes==dst,rules)
        rebind_note!(trace,:widget,:counterexample,rows;support,conflict=disputed)
        return
    end
    any(haskey(clock,x*size(frame,1)+y+1) for (x,y) in keys(dst)) && return
    rebind_commit!(taken,dst,trace,:widget,frame,rows;support)
end

# Isolated controls can exchange their state under repeated clicks.
# Recover the stable, single-colour exterior and the entire support.
function widget_halo(part,row)
    cells=Set(part.cells)
    ground=nothing
    for (x,y) in cells, (u,v) in ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
        (u,v) in cells && continue
        checkbounds(Bool,row.before,v+1,u+1) || return nothing
        a=row.before[v+1,u+1]
        a==row.after[v+1,u+1] && a!=part.old && a!=part.new || return nothing
        !isnothing(ground) && a!=ground && return nothing
        ground=a
    end
    ground
end

function widget_member(frame,command,mark)
    _,x,y=command
    a=frame[y+1,x+1]
    a in mark.colors || return nothing
    pending=RebindPoint[(x,y)]
    seen=Set(pending)
    ground=nothing
    while !isempty(pending)
        i,j=pop!(pending)
        for (u,v) in ((i+1,j),(i-1,j),(i,j+1),(i,j-1))
            (u,v) in seen && continue
            checkbounds(Bool,frame,v+1,u+1) || return nothing
            value=frame[v+1,u+1]
            if value!=a
                isnothing(ground) || value==ground || return nothing
                ground=value
                continue
            end
            length(seen)<length(mark.shape) || return nothing
            push!(seen,(u,v))
            push!(pending,(u,v))
        end
    end
    result=sort!(collect(seen))
    widget_isometric(mark.shape,result) && !isnothing(ground) || return nothing
    (;points=result,ground)
end

function widget_component(frame,command,mark)
    member=widget_member(frame,command,mark)
    !isnothing(member) && member.ground==mark.ground ? member.points : nothing
end

# Exhausting a support class can change the response. A claim for the
# last remaining member needs an earlier transition at that boundary.
function widget_last(mark,frame,points,color)
    for site in CartesianIndices(frame)
        frame[site]==color || continue
        y,x=Tuple(site)
        x>1 && y>1 && frame[y,x-1]==frame[y-1,x]==mark.ground || continue
        (x-1,y-1) in points && continue
        isnothing(widget_component(frame,(6,x-1,y-1),mark)) || return false
    end
    true
end

function widget_mark_check!(mark,row)
    member=widget_member(row.before,row.command,mark)
    isnothing(member) && return
    points=member.points
    _,x,y=row.command
    a=row.before[y+1,x+1]
    if member.ground!=mark.ground
        # The same shape can be passive in another surround. Require a
        # complete observed hold there and withdraw it on a single change.
        key=(a,member.ground)
        if widget_member(row.after,row.command,mark)==member &&
                all(row.after[v+1,u+1]==a for (u,v) in points)
            get!(mark.fixed,key,row)
        else
            get!(mark.changed,key,row)
        end
        return
    end
    b=mark.colors[1]==a ? mark.colors[2] : mark.colors[1]
    if any(row.after[j+1,i+1]!=b for (i,j) in points)
        get!(mark.disputed,(a,widget_last(mark,row.before,points,a)),row)
    end
end

function widget_mark_remember!(model,visit)
    row=visit.row
    _,x,y=row.command
    for mark in model.marks
        mark.confirmed && widget_mark_check!(mark,row)
    end
    for part in visit.effects
        if !((x,y) in part.cells)
            length(visit.effects)==1 || continue
            xs=extrema(first,part.cells)
            ys=extrema(last,part.cells)
            span=max(xs[2]-xs[1],ys[2]-ys[1])
            minimum((i-x)^2+(j-y)^2 for (i,j) in part.cells)<=span^2 || continue
        end
        ground=widget_halo(part,row)
        isnothing(ground) && continue
        colors=minmax(part.old,part.new)
        idx=findfirst(r->r.colors==colors && r.ground==ground &&
            widget_isometric(r.shape,part.cells),model.marks)
        if isnothing(idx)
            push!(model.marks,WidgetMark(colors,ground,part.cells,Tuple{WidgetVisit,WidgetPart}[],false,Set{UInt8}(),Dict(),Dict(),Dict()))
            idx=length(model.marks)
        end
        mark=model.marks[idx]
        if !mark.confirmed && any(mark.examples) do (prior,prev)
                prior.row.command==row.command && part.old==prev.new && part.cells==prev.cells
            end
            mark.confirmed=true
            for prior in model.visits
                widget_mark_check!(mark,prior.row)
            end
        end
        widget_last(mark,row.before,part.cells,part.old) && push!(mark.endpoints,part.old)
        push!(mark.examples,(visit,part))
    end
end

function widget_mark_predict!(taken,model,frame,command,trace,held,clock)
    _,x,y=command
    a=frame[y+1,x+1]
    options=Tuple{WidgetMark,Vector{RebindPoint},UInt8}[]
    for mark in model.marks
        member=widget_member(frame,command,mark)
        isnothing(member) && continue
        if member.ground==mark.ground || haskey(mark.fixed,(a,member.ground))
            push!(options,(mark,member.points,member.ground))
        end
    end
    length(options)==1 || return
    mark,points,ground=only(options)
    mark.confirmed || return
    any(haskey(clock,i*size(frame,1)+j+1) for (i,j) in points) && return
    rows=RebindEvent[v.row for v in model.visits]
    support=unique!(RebindEvent[r for (v,_) in mark.examples for r in v.support])
    if ground!=mark.ground
        key=(a,ground)
        push!(support,mark.fixed[key])
        if haskey(mark.changed,key)
            rebind_note!(trace,:widget,:counterexample,rows;support,conflict=(mark.changed[key],))
            return
        end
        dst=Dict(p=>a for p in points)
        rebind_commit!(taken,dst,trace,:widget,frame,rows;support,held)
        return
    end
    endpoint=widget_last(mark,frame,points,a)
    endpoint && !(a in mark.endpoints) && return
    if haskey(mark.disputed,(a,endpoint))
        rebind_note!(trace,:widget,:counterexample,rows;support,conflict=(mark.disputed[(a,endpoint)],))
        return
    end
    b=mark.colors[1]==a ? mark.colors[2] : mark.colors[1]
    dst=Dict(p=>b for p in points)
    rebind_commit!(taken,dst,trace,:widget,frame,rows;support)
end
