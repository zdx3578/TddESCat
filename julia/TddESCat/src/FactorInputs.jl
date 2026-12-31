# The caller supplies actions and public readings. Report a gap at a masked
# or unoffered member even when none of the local alternatives could help.
function offered(order,base,signed,missing)
    rows=NamedTuple[]
    function submit(owner,p,values;extras=(),problem=p.problem,binding=p.binding,
            dependencies=get(p,:sources,String[]))
        sites=p.sites
        original=Int[signed[k] for k in sites]
        paths=["signed"]
        images=[original]
        function add(path,value)
            isnothing(value) && return
            push!(paths,path)
            push!(images,value isa Integer ? fill(Int(value),length(sites)) : Int[value...])
        end
        for (j,v) in pairs(values)
            add("candidate/$j",v)
        end
        # Baselines are competing executable images. Keep their identities
        # even on a group where their entire action currently agrees.
        add("identity",base[sites])
        for (name,v) in extras
            add(name,v)
        end
        isempty(values) && return
        definition=interface(sites,paths,images)
        id=T.semantic_hash((order.anchor,order.selected,owner,problem,definition.key))
        origins=unique(String[dependencies...])
        issubset(origins,order.reads) || error("A factor read escaped its prefix")
        push!(rows,(;id,owner,binding,problem,definition,candidates=length(values),origins))
    end
    if order.served
        p=order.choice
        submit("ballot",p,p.values;extras=(("reference",p.reference),("history",last(p.answers))))
    end
    if hasproperty(order,:factor_trial) && order.factor_admission.served
        p=order.factor_trial
        submit("rebound",p,[p.predicted];extras=(("removed",p.removed),))
    end
    for p in get(get(order,:predictions,(;)),:rows,())
        submit("read",p,p.values;extras=(("reference",p.reference),("latest",p.latest),
            ("history",last(p.answers)),("cold",p.fallback)))
    end
    for p in get(get(order,:recursive,(;)),:rows,())
        a=p.application
        a.path=="withdrawn" && continue
        values=Int[]
        isnothing(a.use) || push!(values,a.use.value)
        isnothing(p.trial) || push!(values,p.trial.value)
        append!(values,a.values)
        submit("composition",p,unique(values);extras=(("reference",p.reference),
            ("latest",p.latest),("cold",a.cold)))
    end
    placement=get(order,:placements,nothing)
    if !isnothing(placement) && placement.complete && !placement.control && placement.state=="checked"
        for p in placement.rows
            p.path=="withdrawn" && continue
            submit("placement",p,[p.value];dependencies=order.reads[2:end],
                extras=(("reference",p.reference),("latest",p.latest),
                ("history",p.domain_last),("cold",p.cold)))
        end
    end
    # Carry unresolved member obligations, not a prewritten group expansion.
    # Rebinding requires the same complete command. Previously unresolved
    # members stop competing here as soon as an ordinary producer covers them.
    covered=BitSet(k for r in rows for k in r.definition.sites)
    if !isnothing(missing)
        for g in missing.groups
            indices=findall(k->k ∉ covered,g.sites)
            isempty(indices) && continue
            sites=g.sites[indices]
            submit("uncovered",(;sites),[g.actual[indices]];problem=g.problem,binding=missing.event,
                dependencies=[missing.event])
        end
    end
    allunique(r.id for r in rows) || error("Different uses share a factor binding")
    rows
end

function member_gaps(order,uses,original,actual)
    length(original)==length(actual) || error("Inconsistent comparison surface")
    members=findall(original .!= actual)
    covered=BitSet()
    possible=BitSet()
    common=BitSet()
    for r in uses
        (;sites,images)=r.definition
        union!(covered,sites)
        subset=actual[sites]
        subset in images && union!(common,sites)
        for (i,k) in pairs(sites)
            any(v->v[i]==subset[i],images) && push!(possible,k)
        end
    end
    # The four disjoint preimages cover every error of the original. They
    # are not four independent payments for the same physical occurrence.
    domain=setdiff(members,covered)
    operation=intersect(members,setdiff(covered,possible))
    relation=intersect(members,setdiff(possible,common))
    selection=intersect(members,common)
    length(members)==length(domain)+length(operation)+length(relation)+length(selection) ||
        error("Missing member feedback")
    (;domain,operation,relation,selection)
end

function unresolved(order,gaps,truth)
    groups=NamedTuple[]
    for field in (:domain,:operation,:relation)
        sites=getproperty(gaps,field)
        isempty(sites) && continue
        problem=T.semantic_hash((order.anchor,order.selected,sites))
        push!(groups,(;problem,sites,actual=truth[sites]))
    end
    groups
end

# The masks compare complete observable results. Distinct syntax, another
# alias or more search never qualify without a new attainable outcome.
function reach(x,count)
    old=unique([x.images[1:1];x.images[2+count:end]])
    now=unique(x.images)
    without=unique(x.images[setdiff(eachindex(x.images),2:1+count)])
    old==without || error("Detached removal")
    added=setdiff(now,old)
    # This is a deletion comparison only. A difference alone is not the
    # first appearance of a capability.
    (;different=findall(i->x.images[i] in added,eachindex(x.images)),before=T.semantic_hash(old),
        current=T.semantic_hash(now),without=T.semantic_hash(without))
end

# Compose offers on the *whole* signed surface. Reject a conflict instead
# of making it disappear by choosing an order of application.
function surface(rows,uses,original,role)
    writes=Dict{Int,Int}()
    for (r,u) in zip(rows,uses)
        u.valid || continue
        for image in role(u)
            isnothing(image) && continue
            for (k,v) in zip(r.definition.sites,image)
                get!(writes,k,v)==v || return nothing
            end
        end
    end
    image=copy(original)
    for (k,v) in writes
        image[k]=v
    end
    image
end

function whole(rows,uses,base,signed,actual)
    score(image)=isnothing(image) ? nothing : count(image .!= actual)
    active=surface(rows,uses,signed,u->(u.execution.image,))
    removed=surface(rows,uses,signed,u->(isnothing(p.generated) ? p.old : p.generated.without for p in u.edits))
    candidate=surface(rows,uses,signed,u->(isnothing(p.generated) ? p.old : p.generated.image for p in u.edits))
    (;signed=score(signed),unchanged=score(base),active=score(active),removed=score(removed),
        proposed=score(candidate),control=false)
end
