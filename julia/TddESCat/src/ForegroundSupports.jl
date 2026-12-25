# An independently turned support and repeatedly observed translations
# identify which members the current command carries. Complete a first
# contact only where that transported member has one distinct backing.
# The learned surface takes over after an actual overlap observation.
function foreground_contact!(dst,layer,frame,plan,new,clock)
    isempty(new.uncertain) && return
    backing=Dict{RebindPoint,UInt8}()
    ambiguous=Set{RebindPoint}()
    for (i,p) in pairs(plan.parts)
        i==plan.active && continue
        for (u,v,c) in p.off
            point=(p.x+u,p.y+v)
            point in new.uncertain || continue
            x,y=point
            if haskey(backing,point) || layer.scene[y+1,x+1]!=layer.ground
                push!(ambiguous,point)
            end
            backing[point]=c
        end
    end
    active=plan.parts[plan.active]
    for (u,v,c) in active.on
        point=(active.x+u,active.y+v)
        point in new.uncertain && !(point in ambiguous) || continue
        pos=point[1]*size(frame,1)+point[2]+1
        haskey(clock,pos) && continue
        low=get(backing,point,layer.scene[pos])
        # Equal pigments may produce a third visible value. Their first
        # overlap provides no evidence about that value.
        low==c || frame[pos]==c || (dst[point]=c)
    end
end

# A smaller disconnected homologue may generate its own motion after the
# full pose has been applied. Ask only about that proposal. Require two
# matching same-command observations of the unchanged site before issuing
# any hold. Members of either pose and independent strips are excluded.
function foreground_exterior!(taken,context,frame,body,localmove,proposal,trace,held,clock)
    (;layer,old,new,witnesses,reads,support)=context
    all(body.form) do (x,y,_)
        p=(x+body.column,y+body.row)
        !haskey(old.paint,p) && !haskey(new.paint,p)
    end || return
    requests=RebindStencil()
    for ((x,y),v) in proposal
        a=frame[y+1,x+1]
        a==v || push!(requests,(x,y,a,v))
    end
    dst=Dict{RebindPoint,UInt8}()
    rebind_stable_exterior!(dst,frame,layer,old,new,witnesses,requests,clock)
    isempty(dst) && return
    sources=isnothing(trace) ? reads : vcat(reads,localmove.cases)
    proof=isnothing(trace) ? support : vcat(support,localmove.support)
    for r in witnesses
        r.before==frame || continue
        if any(p->r.after[p[2]+1,p[1]+1]!=dst[p],keys(dst))
            rebind_note!(trace,:foreground,:counterexample,sources;body,support=proof,conflict=(r,))
            return
        end
    end
    rebind_commit!(taken,dst,trace,:foreground,frame,sources;
        body,held,support=proof,motion=localmove.motion)
end

function foreground_begin!(taken,layer,frame,command,trace,held,clock,old,new,plan,rows,reads,support)
    layer.issued_turn && plan.kind==:motion && first(plan.motion)==0 || return nothing
    isempty(old.uncertain) && isempty(layer.disputed) || return nothing
    hits=findall(r->r.action==command && r.kind==:motion,layer.receipts)
    length(hits)>=2 || return nothing
    witnesses=view(rows,hits)
    ctx=(;layer,old,new,witnesses,reads,support)
    isempty(new.uncertain) && return ctx
    dst=Dict{RebindPoint,UInt8}()
    foreground_contact!(dst,layer,frame,plan,new,clock)
    isempty(dst) && return ctx
    for r in witnesses
        r.before==frame || continue
        if any(p->r.after[p[2]+1,p[1]+1]!=dst[p],keys(dst))
            rebind_note!(trace,:foreground,:counterexample,reads;support,conflict=(r,))
            return ctx
        end
    end
    rebind_commit!(taken,dst,trace,:foreground,frame,reads;held,support,motion=plan.motion)
    ctx
end
