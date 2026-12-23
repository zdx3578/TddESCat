# The planner reads the initial display and the path used to reach the
# current site. This second derivation may use only ordinary transitions:
# RESET proves the left boundary, never a motion, field or confirmation.
# All ordinary frames in the prefix are retained, including negative cases.
function exposed_mover(a,b,role,start,finish)
    # Recover the old silhouette by flood fill on the uncovered background.
    # Require that its complete coloured component moved, without occlusion.
    start==finish && return false
    x,y=start
    u,v,_=first(role)
    ink=b[y+v+1,x+u+1]
    queue=Pixel[(x+u,y+v)]
    seen=Set(queue)
    for (i,j) in queue, (dx,dy) in FOUR_NEIGHBORS
        p=(i+dx,j+dy)
        p in seen && continue
        xx,yy=p .+ 1
        checkbounds(Bool,a,yy,xx) && a[yy,xx]!=ink && b[yy,xx]==ink || continue
        push!(seen,p)
        push!(queue,p)
    end
    length(seen)==length(role) && all(role) do (dx,dy,c)
        (x+dx,y+dy) in seen && c!=ink && b[y+dy+1,x+dx+1]==ink &&
            a[finish[2]+dy+1,finish[1]+dx+1]==ink
    end
end

"""Follow actual predecessors before freezing, including every intervening counterexample.

The planner's sparse source set remains separate. A missing predecessor,
new level, reset, isolation or changed display domain cuts the derivation.
"""
function spatial_replication_basis(use,read_event,read_obs)
    d=use.definition
    t=d.target
    d.owner==:spatial && isempty(d.ports) && isempty(t.orientations) && !isempty(t.role) &&
        isnothing(t.orientation) && d.action["id"] ∉ (0,6,7) && t.destination!=t.binding.point || return String[]
    refs=String[]
    ref=use.before_ref
    next=nothing
    limit=use.cutoff
    while !isnothing(ref)
        row=read_event(ref)
        row["event_id"]==ref && row["completion"]=="confirmed" &&
            (isempty(refs) ? row["sequence"]==limit : row["sequence"]<limit) || return String[]
        row["action"]["id"]==7 && return String[]
        obs=read_obs(row)
        isnothing(next) || receipt_query_boundary(obs,next).history==:continuous || return String[]
        push!(refs,ref)
        if row["action"]["id"]==0
            length(refs)>=3 && issubset(use.training,refs) || return String[]
            return sort!(refs)
        end
        limit=row["sequence"]
        next=obs
        ref=row["before_ref"]
    end
    return String[]
end

function replicated_spatial_transition(use,read_event,read_obs)
    d=use.definition
    t=d.target
    basis=get(use,:replication_basis,use.training)
    d.owner==:spatial && isempty(d.ports) && isempty(t.orientations) && !isempty(t.role) &&
        isnothing(t.orientation) && d.action["id"] ∉ (0,6,7) && t.destination!=t.binding.point &&
        length(basis)>=3 && issubset(use.training,basis) || return nothing
    # Missing links cannot be repaired by selecting a convenient subset.
    rows=sort!(map(read_event,basis);by=e->e["sequence"])
    boundary=first(rows)
    boundary["action"]["id"]==0 && last(rows)["event_id"]==use.before_ref &&
        last(rows)["sequence"]==use.cutoff && all(i->rows[i]["before_ref"]==rows[i-1]["event_id"] &&
            rows[i]["sequence"]>rows[i-1]["sequence"] && rows[i]["action"]["id"] ∉ (0,7),2:length(rows)) ||
        return nothing
    ordinary=rows[2:end]
    any(r->r["action"]==d.action,@view ordinary[2:end]) || return nothing
    samples=map(read_obs,ordinary)
    hasproperty(use,:replication_basis) &&
        receipt_query_boundary(read_obs(boundary),first(samples)).history!=:continuous && return nothing
    now=last(samples)
    all(i->receipt_query_boundary(samples[i-1],samples[i]).history==:continuous,2:length(samples)) &&
        now.state=="NOT_FINISHED" && all(o->o.full_reset!==true,samples) &&
        d.context==control_input_context(d,now) || return nothing
    origin=t.binding.point
    delta=t.destination .- origin
    frame=last(now.frames)
    spatial_binding(frame,t.role,())==t.binding || return nothing
    signal(f)=isnothing(t.signal) ? nothing : visual_control_value(visual_value(f,t.signal.field))
    expected=isnothing(t.signal) ? nothing : t.signal.expected
    signal(frame)==expected || return nothing
    terrain(f,p)=map(t.role) do (x,y,_)
        u,v=(p .+ delta .+ (x,y)) .+ 1
        checkbounds(Bool,f,v,u) ? Int(f[v,u]) : -1
    end
    site=terrain(frame,origin)
    -1 in site && return nothing
    witnesses=String[]
    for i in 2:length(samples)
        prior,next=samples[i-1],samples[i]
        next.action==d.action || continue
        a,b=last(prior.frames),last(next.frames)
        start=locate_role(a,t.role)
        isnothing(start) && return nothing
        terrain(a,start)==site && signal(a)==expected || continue
        finish=locate_role(b,t.role)
        # An unread trial, alternative landing or changed companion port
        # prevents this derivation. Never count a transient as a second trial.
        finish==start .+ delta && signal(b)==expected &&
            all(f->!isnothing(locate_role(f,t.role)),next.frames) &&
            exposed_mover(a,b,t.role,start,finish) || return nothing
        push!(witnesses,ordinary[i]["event_id"])
    end
    isempty(witnesses) && return nothing
    if hasproperty(t,:meter_motion)
        replicated_metered_motion(d,rows,[read_obs(boundary);samples],witnesses) || return nothing
    end
    return (;version=1,scope=use.scope,boundary=boundary["event_id"],
        reads=String[r["event_id"] for r in ordinary],witnesses,delta)
end

function freeze_spatial_replications!(uses,store;application=nothing)
    events=Dict{String,Any}()
    observations=Dict{String,PublicObservation}()
    read_event(ref)=get!(()->experiment_event(store,ref),events,ref)
    read_obs(row)=get!(()->experiment_entry(store,row).observation,observations,row["event_id"])
    for (key,use) in uses
        use.definition.owner==:spatial || continue
        basis=spatial_replication_basis(use,read_event,read_obs)
        extended=merge(use,(;replication_basis=basis))
        replication=replicated_spatial_transition(extended,read_event,read_obs)
        frozen=merge(extended,(;replication))
        if !isnothing(application) && motion_application_use(frozen)
            binding=freeze_motion_application(frozen,application.index,application.groups,read_event,read_obs;
                members=get(application,:members,nothing),repaint=get(application,:repaint,false))
            frozen=merge(frozen,(application=binding,))
        end
        uses[key]=frozen
    end
end

function replicated_motion_sources(use)
    p=get(use,:replication,nothing)
    isnothing(p) && return nothing
    d=use.definition
    basis=get(use,:replication_basis,use.training)
    d.owner==:spatial && p.version==1 && p.scope==use.scope && p.boundary ∉ p.reads &&
        allunique(p.reads) && length(p.reads)>=2 && last(p.reads)==use.before_ref &&
        sort([p.boundary;p.reads])==basis && issubset(use.training,basis) && !isempty(p.witnesses) &&
        all(in(@view(p.reads[2:end])),p.witnesses) &&
        p.delta==d.target.destination .- d.target.binding.point || error("Detached spatial replication")
    return p.reads
end
