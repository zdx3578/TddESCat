# A possible landing is a question, not an earned right to move. Only
# compare motions for a role which remains uniquely bound throughout the
# current public interval, including interventions by other commands.
function role_landings(rows,frame,box,ids)
    key=box[3:5]
    positions=Set{Pixel}([box[1:2]])
    shifts=Dict{Int,Set{Pixel}}()
    edges=Dict{Tuple{Pixel,Pixel},Vector{Tuple{Int,String}}}()
    out=Dict{Int,NamedTuple}()
    for r in rows
        a=get(r.left.roles,key,nothing)
        b=get(r.right.roles,key,nothing)
        (isnothing(a) || isnothing(b)) && return out
        u,v=a[1:2],b[1:2]
        push!(positions,u,v)
        id=first(r.command)
        1<=id<=5 && u!=v || continue
        push!(get!(Set{Pixel},shifts,id),v.-u)
        push!(get!(Vector{Tuple{Int,String}},edges,(u,v)),(id,r.event_id))
    end
    x,y,w,h,_=box
    function site(f,point)
        u,v=point
        0<=u && u+w<=size(f,2) && 0<=v && v+h<=size(f,1) || return nothing
        return @view f[v+1:v+h,u+1:u+w]
    end
    for id in ids
        haskey(shifts,id) && length(shifts[id])==1 || continue
        shift=only(shifts[id])
        target=(x,y).+shift
        contact=site(frame,target)
        isnothing(contact) && continue
        for r in rows
            first(r.command)==id || continue
            u=r.left.roles[key][1:2]
            v=r.right.roles[key][1:2]
            site(r.before,u.+shift)==contact || continue
            if u==v
                # Even a single measured hold at this contact invalidates
                # a simple transfer. Keep the ordinary experiment available.
                delete!(out,id)
                break
            end
            haskey(out,id) && continue
            for (other,inverse) in get(edges,(v,u),())
                other==id && continue
                out[id]=(;box,shift,target,example=r.event_id,inverse,visited=target in positions)
                break
            end
        end
    end
    return out
end

function motion_probes(rows,frame,screen,ids)
    results=Dict{Int,Vector{NamedTuple}}()
    length(ids)>=2 && length(rows)>=2 || return results
    # Index only actual displacements. A role needs two distinct offered
    # commands before either could improve on the other's destination.
    moved=Dict{NTuple{3,Int},Set{Int}}()
    for r in rows
        id=first(r.command)
        id in ids || continue
        for (key,a) in r.left.roles
            isnothing(a) && continue
            b=get(r.right.roles,key,nothing)
            (isnothing(b) || a==b) && continue
            push!(get!(Set{Int},moved,key),id)
        end
    end
    for key in sort!(collect(keys(moved)))
        length(moved[key])>=2 || continue
        box=get(screen.roles,key,nothing)
        isnothing(box) && continue
        probes=role_landings(rows,frame,box,ids)
        any(p->p.visited,values(probes)) && any(p->!p.visited,values(probes)) || continue
        for (id,proof) in probes
            push!(get!(Vector{NamedTuple},results,id),proof)
        end
    end
    return results
end

# Keep all higher priorities and the order among incomparable choices.
# No credit for omitting a role or predicting a landing we've seen already.
function motion_frontier(leaders,tied)
    length(tied)>=2 || return nothing
    base=leaders[first(tied)]
    hasproperty(base,:motion_probe) || return nothing
    all(tied) do key
        p=leaders[key]
        p.source==:intervention && !p.control && p.reason=="sample_action_alternative" && 1<=key[1]<=5
    end || return nothing
    known=Dict(p.box=>p.visited for p in base.motion_probe)
    any(values(known)) || return nothing
    for key in Iterators.drop(tied,1)
        tests=get(leaders[key],:motion_probe,())
        length(tests)==length(known) || continue
        all(p->haskey(known,p.box) && (!p.visited || known[p.box]),tests) || continue
        improved=sort!([p.box for p in tests if known[p.box] && !p.visited])
        isempty(improved) && continue
        trial=(;version=1,without=(;base.action,base.question),improved,
            changed_command=true,changed_question=true)
        return (;winner=key,trial)
    end
    return nothing
end
