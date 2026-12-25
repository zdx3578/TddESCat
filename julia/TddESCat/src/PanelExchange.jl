# Re-use the recorded preimage of an isolated colour substitution. This
# is a testable inverse hypothesis for a *forward* click on the same support.
function exchange_matches(frame,cells,halo,value,ground)
    all(p->frame[p[2]+1,p[1]+1]==value,cells) &&
        all(p->frame[p[2]+1,p[1]+1]==ground,halo)
end

function exchange_predict!(taken,mem,frame,command,trace,held,clock)
    model=mem.widget
    isnothing(model) && return
    idx=findlast(v->v.row.command==command,model.visits)
    isnothing(idx) && return
    visit=model.visits[idx]
    row=visit.row
    h=size(frame,1)
    onclock(point)=haskey(clock,point[1]*h+point[2]+1)
    changes=filter(p->!all(onclock,p.cells),visit.parts)
    length(changes)==1 || return
    part=only(changes)
    cells=Set(part.cells)
    length(cells)>1 && !any(onclock,cells) || return
    ground=widget_halo(part,row)
    isnothing(ground) && return
    halo=Set((x+u,y+v) for (x,y) in cells for (u,v) in ((1,0),(-1,0),(0,1),(0,-1))
        if (x+u,y+v) ∉ cells)
    command[2:3] in union(cells,halo) || return
    exchange_matches(frame,cells,halo,part.new,ground) || return
    original=findlast(r->r===row,mem.records)
    isnothing(original) && return
    for i in original+1:length(mem.records)
        r=mem.records[i]
        r.continuous && exchange_matches(r.after,cells,halo,part.new,ground) || return
    end
    support=RebindEvent[row]
    for candidate in model.visits
        r=candidate.row
        r.command==command || continue
        exchange_matches(r.before,cells,halo,part.new,ground) || continue
        if !exchange_matches(r.after,cells,halo,part.old,ground)
            rebind_note!(trace,:exchange,:counterexample,mem.records;support,conflict=(r,))
            return
        end
        push!(support,r)
    end
    dst=Dict(p=>part.old for p in cells)
    rebind_commit!(taken,dst,trace,:exchange,frame,mem.records;support)
end

# The previous provisional forecast can be silent before a new binding
# is known. Advance only the already verified independent display.
function exchange_meter!(values,defs,frame,bindings,body)
    isempty(defs) && return
    proof=get(first(defs),:quantized,nothing)
    (isnothing(proof) || proof.external || !proof.gated) && return
    exchange=findfirst(b->b.kind==:exchange && b.status==:issued && !isempty(b.edits) &&
        all(e->Base.tail(e) in body,b.edits),bindings)
    isnothing(exchange) && return
    for (i,r) in pairs(defs)
        x,y,dx,dy,n,_,v=r.axis
        delta=fld((proof.phase+1)*(n÷r.stride),proof.duration)*r.stride-r.q
        for j in r.q:r.q+delta-1
            values[(x+dx*j)*size(frame,1)+y+dy*j+1]=v
        end
        defs[i]=merge(r,(;delta))
    end
    defs[1]=merge(defs[1],(;quantized=merge(proof,(;trigger=exchange))))
end
