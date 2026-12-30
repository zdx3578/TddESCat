# A failed finite factorization can request a later search on its original
# preimages. Only a live caller starts the search. The next response never
# supplies a feature to it, and cannot pay the resulting program.
revision_version(history)=haskey(history,:fibre) ? 8 : haskey(history,:ordered) ? 7 : haskey(history,:visible_maps) ? 6 : haskey(history,:screen_totals) ? 5 : haskey(history,:repair_all) ? 4 : haskey(history,:learn_bindings) ? 3 : haskey(history,:gaps) ? 2 : 1

function revision_views!(history,events,frame)
    prev=history.previous
    for ref in events
        haskey(history.snapshots,ref) && continue
        image=copy(frame)
        if !isnothing(prev) && ref==prev.event
            for (n,value) in prev.delta
                image[revision_point(n,size(frame,2))...]=value
            end
        elseif ref!=last(events)
            error("Missing original revision preimage")
        end
        history.snapshots[ref]=(;frame=image,seal=content_hash(vec(image)))
    end
end

function revision_inputs(frame,n,command,earlier,item,profile;ports=nothing,observed=nothing)
    row=client_input(frame,n,command,earlier,item.purpose,item.rows[1][1];ports,profile,observed)
    if haskey(item,:sensors)
        for site in item.sensors
            push!(row,revision_at(frame,site))
        end
    end
    row
end

function deferred_revision!(knowledge,history,receipt,r,frame)
    revision_views!(history,r.events,frame)
    images=String[history.snapshots[e].seal for e in r.events]
    scope=revision_scope(r,r.members,r.ports)
    id="revision-gap/"*response_digest((;scope,images))
    index=knowledge.dependencies
    id in index.invalid && return
    order=(r.at,length(receipt.obstructions)+1)
    origin=(;kind=:revision_gap,scope,images,order,r.parent)
    reads=String[r.events;r.groups;r.dependencies]
    isnothing(r.parent) || push!(reads,r.parent)
    register_consumer!(index,id,origin;reads)
    history.gaps[id]=(;id,order,request=r)
    push!(receipt.obstructions,(;id,status=:waiting,r.events,r.purpose,r.members,r.ports,r.parent))
    nothing
end

function remaining_pairs(r)
    conflicts=NTuple{2,Int}[]
    for i in 2:length(r.rows),j in 1:i-1
        x,y=r.rows[i],r.rows[j]
        r.target[i]!=r.target[j] && x[1]==y[1] && all(p->x[p+1]==y[p+1],r.ports) &&
            push!(conflicts,(i,j))
    end
    isempty(conflicts) && error("An unblocked request cannot ask for another read")
    conflicts
end

# Every added coordinate distinguishes an actual conflicting pair. Scan
# columns on demand, stop at the first complete witness and then remove
# redundant reads. There is no Cartesian product of candidate coordinates.
function distinguishing_sites(r,images)
    pairs=remaining_pairs(r)
    separates(n,(i,j))=revision_at(images[i],n)!=revision_at(images[j],n)
    sites=Int[]
    rest=pairs
    while !isempty(rest)
        best=score=0
        for n in 1:length(first(images))
            n in get(r,:sensors,()) && continue
            covered=count(p->separates(n,p),rest)
            covered>score && (best=n;score=covered)
            score==length(rest) && break
        end
        score>0 || return Int[]
        push!(sites,best)
        rest=filter(p->!separates(best,p),rest)
    end
    for i in reverse(eachindex(sites))
        all(p->any(n->n!=sites[i] && separates(n,p),sites),pairs) && deleteat!(sites,i)
    end
    sites
end

function revision_wake(history,gap)
    r=gap.request
    images=[history.snapshots[e].frame for e in r.events]
    positions=distinguishing_sites(r,images)
    projection=[Int[revision_at(image,n) for n in positions] for image in images]
    status=isempty(positions) ? :indistinguishable : :distinguished
    (;gap.id,status,r.events,positions,projection)
end

function revision_wakes(history,invalid,requests,profile)
    wakes=NamedTuple[]
    for gap in sort!(collect(values(history.gaps));by=x->x.order)
        gap.id in invalid && continue
        r=gap.request
        any(n->client_available(requests,r,n,profile),r.members) || continue
        push!(wakes,revision_wake(history,gap))
    end
    wakes
end

function reopen_revisions!(k,history,receipt,plan,frame,continuous,independent)
    by_id=Dict(w.id=>w for w in plan.wakes)
    for gap in sort!(collect(values(history.gaps));by=x->x.order)
        id=gap.id
        reader=nothing
        if id in k.dependencies.invalid
            status=:withdrawn
        elseif !continuous
            status=:discontinuity
        elseif independent && haskey(by_id,id)
            wake=by_id[id]
            r=gap.request
            status=wake.status
            if status===:distinguished
                width=length(first(r.rows))
                rows=[Int[r.rows[i];wake.projection[i]] for i in eachindex(r.rows)]
                sensors=Int[get(r,:sensors,Int[]);wake.positions]
                ports=Int[r.ports;collect(width:width+length(wake.positions)-1)]
                dependencies=sort!(unique(String[r.dependencies;id]))
                request=merge(r,(;at=2plan.sequence+1,rows,sensors,dependencies))
                reader=revision_attempt!(k,history,receipt,request,frame;selected=ports)
                isnothing(reader) && error("Lost a valid new discriminator")
                status=:constructed
            end
        else
            continue
        end
        delete!(history.gaps,id)
        push!(receipt.reopened,(;id,status,reader))
    end
end

function revision_source_ids(history)
    refs=Set{String}()
    for item in values(history.active)
        if revision_version(history)>=4 || !isnothing(item.method) || haskey(item,:sensors)
            union!(refs,item.events)
        end
    end
    for gap in values(history.gaps)
        union!(refs,gap.request.events)
    end
    refs
end

function verify_revision_gaps(k,h)
    revision_source_ids(h)==Set(keys(h.snapshots)) || error("Changed preimage coverage")
    for snapshot in values(h.snapshots)
        size(snapshot.frame)==h.previous.size && content_hash(vec(snapshot.frame))==snapshot.seal ||
            error("Changed revision preimage")
    end
    allunique(g.order for g in values(h.gaps)) || error("Repeated gap order")
    for (id,gap) in h.gaps
        r=gap.request
        scope=revision_scope(r,r.members,r.ports)
        images=String[h.snapshots[e].seal for e in r.events]
        origin=(;kind=:revision_gap,scope,images,gap.order,r.parent)
        entry=get(k.dependencies.owners,id,nothing)
        sources=String[r.events;r.groups;r.dependencies]
        isnothing(r.parent) || push!(sources,r.parent)
        revision_edges(k.dependencies,id,entry,sort!(unique!(sources))) && entry.origin==origin &&
            gap.id==id=="revision-gap/"*response_digest((;scope,images)) &&
            last(gap.order)>0 && 0<first(gap.order)==r.at<=2h.sequence+1 && isnothing(revision_extension(r.rows,r.target,r.ports)) &&
            !isempty(remaining_pairs(r)) || error("Changed revision obstruction")
    end
    for t in values(h.active)
        haskey(t,:sensors) || continue
        allunique(t.sensors) || error("Duplicate late observation")
        for (row,e) in zip(t.rows,t.events)
            original=h.snapshots[e].frame
            row[end-length(t.sensors)+1:end]==[revision_at(original,n) for n in t.sensors] ||
                error("Late read no longer bound to its source")
        end
    end
    true
end
