# A click can affect separated components along a single alignment. Save
# the complete measured context between these components, including every
# unchanged pixel. A later application may change position and orientation.
struct AlignmentStencil
    clicks::RebindStencil
    patch::RebindStencil
end

mutable struct RebindAlignment
    views::Vector{AlignmentStencil}
    sources::Vector{RebindEvent}
    idle::Vector{RebindEvent}
    conflict::Union{Nothing,RebindEvent}
    idle_conflict::Union{Nothing,RebindEvent}
end

function alignment_parts(row)
    changed=row.before .!= row.after
    groups=Vector{RebindPoint}[]
    pending=RebindPoint[]
    for i in CartesianIndices(changed)
        changed[i] || continue
        changed[i]=false
        cells=RebindPoint[]
        push!(pending,(i[2],i[1]))
        while !isempty(pending)
            x,y=pop!(pending)
            push!(cells,(x-1,y-1))
            for u in x-1:x+1, v in y-1:y+1
                checkbounds(Bool,changed,v,u) && changed[v,u] || continue
                changed[v,u]=false
                push!(pending,(u,v))
            end
        end
        length(cells)>1 && push!(groups,cells)
    end
    groups
end

function alignment_enclosed(frame,cells)
    pigments=Dict{UInt8,Vector{RebindPoint}}()
    for (x,y) in cells
        group=get!(Vector{RebindPoint},pigments,frame[y+1,x+1])
        push!(group,(x,y))
    end
    any(g->!isnothing(widget_domain(g)),values(pigments))
end

function alignment_discover(row)
    groups=alignment_parts(row)
    length(groups)>1 || return nothing
    hubs=RebindPoint[]
    for g in groups
        lo,hi=extrema(first,g)
        top,bottom=extrema(last,g)
        lo<hi && top<bottom || return nothing
        push!(hubs,(lo+hi,top+bottom))
    end
    # Parallel centres alone do not explain an interaction. Also require
    # a closed marking witnessed on the activated or deactivated members.
    any(axis->all(h->h[axis]==first(hubs)[axis],hubs),(1,2)) || return nothing
    p=row.command[2:3]
    clicks=RebindPoint[]
    for g in groups
        domain=widget_domain(g)
        active=isnothing(domain) ? g : domain
        p in active || continue
        isempty(clicks) || return nothing
        append!(clicks,active)
    end
    isempty(clicks) && return nothing
    any(g->alignment_enclosed(row.before,g) || alignment_enclosed(row.after,g),groups) || return nothing
    cells=Iterators.flatten(groups)
    lo,hi=extrema(first,cells)
    top,bottom=extrema(last,cells)
    # Reject an unrelated single-cell change inside the interaction.
    count(i->row.before[i]!=row.after[i],CartesianIndices((top+1:bottom+1,lo+1:hi+1)))==
        sum(length,groups) || return nothing
    views=AlignmentStencil[]
    for turn in 0:3, flip in (false,true)
        place(x,y)=facing_rotate((flip ? -x : x,y),turn)
        sites=Tuple{Int,Int,UInt8,UInt8}[(place(x,y)...,row.before[y+1,x+1],row.after[y+1,x+1])
            for (x,y) in clicks]
        patch=Tuple{Int,Int,UInt8,UInt8}[(place(x,y)...,row.before[y+1,x+1],row.after[y+1,x+1])
            for x in lo:hi for y in top:bottom]
        sort!(patch;by=t->t[3]==t[4])
        push!(views,AlignmentStencil(sort!(sites),patch))
    end
    RebindAlignment(views,RebindEvent[],RebindEvent[],nothing,nothing)
end

function alignment_matches(visit,model,frame,command,staying)
    u,v=command[2:3]
    touched=frame[v+1,u+1]
    for view in model.views, (x,y,old,new) in view.clicks
        # A pigment replacement changes the role of the click. An
        # observed idle response belongs to an unchanged control.
        staying && old!=new && continue
        touched==old || continue
        dx,dy=u-x,v-y
        matches=true
        for (a,b,prior,value) in view.patch
            if !checkbounds(Bool,frame,b+dy+1,a+dx+1) ||
                    frame[b+dy+1,a+dx+1]!=(staying ? value : prior)
                matches=false
                break
            end
        end
        matches && visit(view.patch,dx,dy)
    end
end

function alignment_check!(model,row)
    first(row.command)==6 || return
    if isnothing(model.conflict)
        alignment_matches(model,row.before,row.command,false) do patch,dx,dy
            if all(t->row.after[t[2]+dy+1,t[1]+dx+1]==t[4],patch)
                if isempty(model.sources) || last(model.sources)!==row
                    push!(model.sources,row)
                end
            else
                model.conflict=row
            end
        end
    end
    if isnothing(model.idle_conflict)
        alignment_matches(model,row.before,row.command,true) do patch,dx,dy
            if all(t->row.after[t[2]+dy+1,t[1]+dx+1]==t[4],patch)
                if isempty(model.idle) || last(model.idle)!==row
                    push!(model.idle,row)
                end
            else
                model.idle_conflict=row
            end
        end
    end
end

function alignment_remember!(mem,row)
    first(row.command)==6 || return
    learned=false
    for model in mem.alignments
        alignment_check!(model,row)
        learned|=!isempty(model.sources) && last(model.sources)===row
    end
    learned && return
    model=alignment_discover(row)
    isnothing(model) && return
    for prior in mem.records
        alignment_check!(model,prior)
    end
    isempty(model.sources) || push!(mem.alignments,model)
    nothing
end

function alignment_predict!(taken,mem,frame,command,trace,held,requested,clock)
    isempty(mem.alignments) && return
    support=RebindEvent[]
    counter=RebindEvent[]
    targets=Set{RebindPoint}(e[1:2] for e in requested)
    proposals=Dict{RebindPoint,UInt8}[]
    for model in mem.alignments, staying in (false,true)
        staying && (isempty(model.idle) || isempty(targets)) && continue
        alignment_matches(model,frame,command,staying) do patch,dx,dy
            append!(support,model.sources)
            staying && append!(support,model.idle)
            conflict=staying ? model.idle_conflict : model.conflict
            if !isnothing(conflict)
                push!(counter,conflict)
                return
            end
            proposal=Dict{RebindPoint,UInt8}()
            for (x,y,a,b) in patch
                p=(x+dx,y+dy)
                haskey(clock,p[1]*size(frame,1)+p[2]+1) && return
                (!staying && a!=b || p in targets) && (proposal[p]=b)
            end
            isempty(proposal) || push!(proposals,proposal)
        end
    end
    isempty(support) && return
    rows=isnothing(trace) ? () : filter(r->first(r.command)==6,mem.records)
    if !isempty(counter)
        rebind_note!(trace,:alignment,:counterexample,rows;support,conflict=counter)
        return
    end
    isempty(proposals) && return
    result=first(proposals)
    if !all(p->p==result,proposals)
        rebind_note!(trace,:alignment,:ambiguous,rows;support)
        return
    end
    rebind_commit!(taken,result,trace,:alignment,frame,rows;held,support)
end
