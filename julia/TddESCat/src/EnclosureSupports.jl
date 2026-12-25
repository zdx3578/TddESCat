# Learn a clickable interior from the support of a change. The changed
# members need not include the command point, or have a prescribed shape.
struct Enclosure
    old::UInt8
    new::UInt8
    ground::UInt8
    edge::Vector{RebindPoint}
    inner::Vector{RebindPoint}
    halo::Vector{RebindPoint}
    support::Vector{RebindEvent}
    rejected::Dict{Tuple{UInt8,Bool},RebindEvent}
end

function enclosure_example(visit)
    length(visit.effects)==1 || return nothing
    part=only(visit.effects)
    domain=widget_domain(part.cells)
    isnothing(domain) && return nothing
    row=visit.row
    Base.tail(row.command) in domain || return nothing
    inside=setdiff(domain,part.cells)
    exterior=Set{RebindPoint}()
    for (x,y) in part.cells, p in ((x-1,y),(x+1,y),(x,y-1),(x,y+1))
        p in domain || push!(exterior,p)
    end
    isempty(exterior) && return nothing
    stable(points)=begin
        x,y=first(points)
        checkbounds(Bool,row.before,y+1,x+1) || return nothing
        color=row.before[y+1,x+1]
        all(checkbounds(Bool,row.before,j+1,i+1) &&
            row.before[j+1,i+1]==row.after[j+1,i+1]==color for (i,j) in points) ? color : nothing
    end
    ground=stable(exterior)
    ground in (part.old,part.new) || return nothing
    core=stable(inside)
    core in (nothing,part.old,part.new) && return nothing
    left,top=first(part.cells)
    relative(points)=sort!(RebindPoint[(x-left,y-top) for (x,y) in points])
    Enclosure(part.old,part.new,ground,relative(part.cells),relative(inside),
        relative(exterior),copy(visit.support),Dict())
end

function enclosure_bind(rule,frame,command)
    _,x,y=command
    selected=frame[y+1,x+1]
    selected==rule.new && return
    onedge=selected==rule.old
    options=onedge ? rule.edge : rule.inner
    answer=nothing
    for (u,v) in options
        dx,dy=x-u,y-v
        i,j=first(rule.inner)
        checkbounds(Bool,frame,dy+j+1,dx+i+1) || continue
        core=frame[dy+j+1,dx+i+1]
        core in (rule.old,rule.new) && continue
        !onedge && core!=selected && continue
        uniform(points,color)=all(checkbounds(Bool,frame,dy+t+1,dx+s+1) &&
            frame[dy+t+1,dx+s+1]==color for (s,t) in points)
        uniform(rule.edge,rule.old) && uniform(rule.inner,core) && uniform(rule.halo,rule.ground) || continue
        isnothing(answer) || return
        answer=(dx,dy,(core,onedge))
    end
    answer
end

function enclosure_check!(rule,row)
    binding=enclosure_bind(rule,row.before,row.command)
    isnothing(binding) && return
    dx,dy,key=binding
    all(row.after[dy+y+1,dx+x+1]==rule.new for (x,y) in rule.edge) &&
        all(row.after[dy+y+1,dx+x+1]==first(key) for (x,y) in rule.inner) && return
    get!(rule.rejected,key,row)
end

function enclosure_remember!(model,visit)
    for rule in model.enclosures
        enclosure_check!(rule,visit.row)
    end
    sample=enclosure_example(visit)
    isnothing(sample) && return
    for rule in model.enclosures
        rule.edge==sample.edge && rule.old==sample.old && rule.new==sample.new &&
            rule.ground==sample.ground || continue
        unique!(append!(rule.support,sample.support))
        return
    end
    for prior in model.visits
        enclosure_check!(sample,prior.row)
    end
    push!(model.enclosures,sample)
end

function enclosure_predict!(taken,model,frame,command,trace,held,clock)
    dst=Dict{RebindPoint,UInt8}()
    support=RebindEvent[]
    conflict=RebindEvent[]
    for rule in model.enclosures
        binding=enclosure_bind(rule,frame,command)
        isnothing(binding) && continue
        dx,dy,key=binding
        append!(support,rule.support)
        if haskey(rule.rejected,key)
            push!(conflict,rule.rejected[key])
            continue
        end
        writes=Dict((dx+x,dy+y)=>rule.new for (x,y) in rule.edge)
        for (x,y) in rule.inner
            writes[(dx+x,dy+y)]=first(key)
        end
        !isempty(dst) && dst!=writes && return
        dst=writes
    end
    isempty(support) && return
    rows=RebindEvent[v.row for v in model.visits]
    if !isempty(conflict)
        rebind_note!(trace,:widget,:counterexample,rows;support,conflict)
        return
    end
    any(haskey(clock,x*size(frame,1)+y+1) for (x,y) in keys(dst)) && return
    rebind_commit!(taken,dst,trace,:widget,frame,rows;support,held)
end
