# A request fixes only the incumbent program. Unequal outcomes become an
# irreflexive relation on the visible rows, never an answer column in a call.
function port_problem(rows,target,retained)
    width=length(first(rows))
    length(rows)==length(target)>1 && all(r->length(r)==width,rows) &&
        allunique(retained) && all(p->0<p<width,retained) || error("Invalid binding request")
    conflicts=NTuple{2,Int}[]
    for i in 2:length(rows),j in 1:i-1
        target[i]==target[j] && continue
        rows[i][1]==rows[j][1] && all(p->rows[i][p+1]==rows[j][p+1],retained) &&
            push!(conflicts,(i,j))
    end
    (;old=term_shape(Slot(0)),width,rows,conflicts,retained)
end

function port_flags(rows,prior,p)
    Bool[r[k+1]==r[p+1] for r in (first(rows),last(rows)) for k in [0;prior]]
end

# Only the two previous independently settled demonstrations supply a
# judgement about a hypothetical replacement. A bad fit on their original
# rows is already excluded by the ordinary conflict test.
function port_score(e,trial)
    found=false
    for i in eachindex(e.rows)
        r=e.rows[i]
        any(p->r[p+1]==-1,trial) && return 0
        for j in 1:i-1
            if e.target[i]!=e.target[j] && r[1]==e.rows[j][1] && all(p->r[p+1]==e.rows[j][p+1],trial)
                return 0
            end
        end
        if r[1]==e.query[1] && all(p->r[p+1]==e.query[p+1],trial) && e.target[i]==e.actual
            found=true
        end
    end
    found ? 1 : -1
end

retained_ports(e)=isnothing(get(e,:failure,nothing)) ? Int[] : e.failure.ports

function induce_port_search(a,b)
    keep=length(retained_ports(a))
    n=length(a.ports)
    all(e->length(retained_ports(e))==keep<length(e.ports)==n &&
        e.ports[1:keep]==retained_ports(e),(a,b)) || return nothing
    steps=NamedTuple[]
    for j in keep+1:n
        pos=map(e->port_flags(e.rows,e.ports[1:j-1],e.ports[j]),(a,b))
        negative=Vector{Bool}[]
        alternatives=Dict{Int,Int}()
        for e in (a,b), i in 1:length(first(e.rows))-1
            i in e.ports && continue
            trial=copy(e.ports)
            trial[j]=i
            score=port_score(e,trial)
            alternatives[i]=get(alternatives,i,0)+score
            score<0 && push!(negative,port_flags(e.rows,e.ports[1:j-1],i))
        end
        tests=Int[]
        for i in eachindex(first(pos))
            flag=pos[1][i]
            flag==pos[2][i] && any(x->x[i]!=flag,negative) || continue
            push!(tests,flag ? i : -i)
            filter!(x->x[i]==flag,negative)
        end
        anchor=a.ports[j]==b.ports[j] ? a.ports[j] : 0
        prefer=sort!(Int[i for (i,s) in alternatives if s==2])
        postpone=sort!(Int[i for (i,s) in alternatives if s== -2])
        push!(steps,(;anchor,tests,prefer,postpone))
    end
    scheme=(;keep,steps)
    for e in (a,b)
        trial=bind_revision_ports(scheme,port_problem(e.rows,e.target,retained_ports(e)))
        !isnothing(trial) && trial.ports==e.ports || return nothing
    end
    scheme
end

function port_agrees(rows,selected,p,test)
    n=abs(test)
    offset=length(selected)+1
    row=n>offset ? last(rows) : first(rows)
    i=mod1(n,offset)
    ref=i==1 ? 0 : selected[i-1]
    (row[ref+1]==row[p+1])==(test>0)
end

# The learned rule orders the candidate domain and tries to separate the
# remaining pairs. Work is bounded by slots × columns × conflict pairs.
# Unsolved cases fall through to existing concrete repair and deferral.
function bind_revision_ports(scheme,q;views=nothing,skip=Int[])
    selected=copy(q.retained)
    need=q.conflicts
    !isempty(need) && length(selected)==scheme.keep || return nothing
    probes=comparisons=predicates=0
    offered=Vector{NTuple{2,Int}}[]
    for step in scheme.steps
        best=(0,-1)
        port=0
        columns=Int[p for p in 1:q.width-1 if p ∉ selected]
        sort!(columns;by=p->(p!=step.anchor,p ∉ step.prefer,p in step.postpone,p))
        for p in columns
            probes+=1
            any(r->r[p+1]==-1,q.rows) && continue
            comparisons+=length(need)
            count_covered=count(ij->q.rows[ij[1]][p+1]!=q.rows[ij[2]][p+1],need)
            count_covered>0 || continue
            predicates+=length(step.tests)
            affinity=count(t->port_agrees(q.rows,selected,p,t),step.tests)
            rank=(count_covered,affinity)
            if rank>best
                best=rank
                port=p
                rank==(length(need),length(step.tests)) && break
            end
        end
        if port==0
            # An unresolved argument may also range
            # over the caller's original preimages. Never use a later frame.
            if !isnothing(views) && length(scheme.steps)==1
                images=views isa Function ? views() : views
                for site in 1:length(first(images))
                    site in skip && continue
                    probes+=1
                    comparisons+=length(need)
                    all(ij->revision_at(images[ij[1]],site)!=revision_at(images[ij[2]],site),need) || continue
                    return (;ports=[selected;q.width],probes,comparisons,predicates,site)
                end
            end
            return nothing
        end
        push!(selected,port)
        split(ij)=q.rows[ij[1]][port+1]!=q.rows[ij[2]][port+1]
        push!(offered,filter(split,need))
        need=filter(!split,need)
    end
    isempty(need) || return nothing
    for (i,edges) in enumerate(offered)
        later=selected[scheme.keep+i+1:end]
        any(ij->all(p->q.rows[ij[1]][p+1]==q.rows[ij[2]][p+1],later),edges) || return nothing
    end
    (;ports=selected,probes,comparisons,predicates,site=0)
end

function discover_arguments(history,scheme,r,frame;expand=false)
    q=port_problem(r.rows,r.target,r.ports)
    # A source image can be shared with other requests and is acquired
    # only when the ordinary projection search has no answer.
    function images()
        revision_views!(history,r.events,frame)
        [history.snapshots[e].frame for e in r.events]
    end
    skip=get(r,:sensors,Int[])
    bound=bind_revision_ports(scheme,q;views=expand ? images : nothing,skip)
    isnothing(bound) && return nothing
    if bound.site>0
        q=merge(q,(;images=String[history.snapshots[e].seal for e in r.events]))
        sensors=Int[skip;bound.site]
        rows=[Int[row;revision_at(history.snapshots[e].frame,bound.site)] for (row,e) in zip(r.rows,r.events)]
        r=merge(r,(;rows,sensors))
    end
    search=(;bound...,question=response_digest(q))
    scope=revision_scope(r,r.members,bound.ports)
    (;request=r,query=q,search,scope)
end

function restored_port_question(history,t,rule)
    search=t.search
    wide=search.site>0
    rows=wide ? [r[1:end-1] for r in t.rows] : t.rows
    q=port_problem(rows,t.target,retained_ports(t))
    if wide
        q=merge(q,(;images=String[history.snapshots[e].seal for e in t.events]))
        views=[history.snapshots[e].frame for e in t.events]
        bound=bind_revision_ports(rule.body.discovery,q;views,skip=t.sensors[1:end-1])
        last(t.sensors)==search.site || error("Changed projected site")
    else
        bound=bind_revision_ports(rule.body.discovery,q)
    end
    !isnothing(bound) && bound.ports==t.ports && search==(;bound...,question=response_digest(q)) ||
        error("Changed projection discovery")
    q
end
