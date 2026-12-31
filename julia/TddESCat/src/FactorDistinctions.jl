# Abstract counterexamples do not enter the action stream. A dispute can
# only be observed when a real consumer supplies a new, matching interface.
const DISPUTES=SPACE*"distinctions/"
disputes(book,schema)=get(book.stats,DISPUTES*schema,(;entries=NamedTuple[])).entries

function remember_dispute!(book,j,graphs,certificate,snap)
    (;classes,values,owners)=certificate
    ids=[representative(graphs,cls) for cls in classes]
    codes=isempty(values) ? Int[] : Int[values[findfirst(==(i),owners)] for i in ids]
    support=unique([j.support;j.id])
    d=(;job=merge(j,(;pending=nothing)),j.id,graphs,classes,ids,codes,j.roots,support,through=snap.at,
        parents=[j.a.parent,j.b.parent],decisions=NamedTuple[])
    entries=disputes(book,j.schema)
    any(e->e.id==j.id,entries) && error("Repeated binding dispute")
    book.stats[DISPUTES*j.schema]=(;entries=NamedTuple[entries;d])
end

struct BindingChallenge
    kind::Symbol
    origin::String
    d::NamedTuple
    view::NamedTuple
    parent::String
    roots::Vector{String}
    at::Int
end

function T.search_step!(k,s,e::BindingChallenge)
    (;d,view,at,parent,roots)=e
    s.phase===:before && s.prefix==e.origin && d.through<at==2length(s.permissions) &&
        parent ∉ d.parents && live(d,k.dependencies.invalid) && !isempty(roots) &&
        isdisjoint(roots,d.roots) && isdisjoint(roots,k.dependencies.invalid) ||
        throw(ArgumentError("Unbound discrimination question"))
    d.job.seal==binding_seal(d.job) || error("Changed binding application")
    projected=binding_input(d.job.a,d.job.b,view,1,d.job.ports)
    cases=isempty(d.codes) ? Int[] : T.binding_indices(projected)
    masks=BitVector[]
    counts=Dict{BitVector,Int}()
    changed=first(view.inputs)
    for (i,id) in pairs(d.ids)
        mask=T.execute_relation(d.graphs[id],view,1)
        if !isempty(cases)
            mask==T.binding_projection(UInt32(d.codes[i]),cases) || error("Changed parent substitution")
        end
        observable=mask .& changed
        counts[observable]=get(counts,observable,0)+1
        push!(masks,observable)
    end
    guaranteed=length(masks)-maximum(values(counts))
    body=(;d.id,parent,at,d.through,d.ids,cases,masks,guaranteed)
    (;body...,binding=T.semantic_hash((s.prefix,body)))
end

function distinction_requests(k,book,r,view,schema,id,prior,at,snap)
    entries=disputes(book,schema)
    requests=NamedTuple[]
    isempty(entries) && return requests
    roots=unique([r.binding;r.origins;isnothing(prior) ? String[] : prior.roots])
    for d in entries
        d.through<at && id ∉ d.parents && live(d,k.dependencies.invalid) &&
            isdisjoint(roots,d.roots) && isdisjoint(roots,k.dependencies.invalid) || continue
        e=BindingChallenge(:before_use,snap.prefix,d,view,id,roots,at)
        push!(requests,T.advance_search!(k,snap,e))
    end
    requests
end

# Make at most one elimination per job per independent confirmation.
# A sibling may have been previewed on the same prefix. Keep the most
# discriminating opportunity, with stable issue order for ties.
function chosen_distinctions(rows,uses)
    selected=NamedTuple[]
    slot=Dict{String,Int}()
    for (r,use) in zip(rows,uses), step in use.edits, q in step.distinctions
        iszero(q.guaranteed) && continue
        i=get!(slot,q.id,length(slot)+1)
        trial=(;r,step,q)
        if i>length(selected)
            push!(selected,trial)
        elseif selected[i].q.guaranteed<q.guaranteed
            selected[i]=trial
        end
    end
    selected
end

function settle_distinction!(k,book,snap,trial,actual,group)
    (;r,step,q)=trial
    entries=copy(disputes(book,step.schema))
    i=findfirst(d->d.id==q.id,entries)
    isnothing(i) && error("Unknown frozen dispute")
    d=entries[i]
    j=d.job
    answer(state;kept=Int[],link=nothing)=(;q.id,q.parent,q.binding,state,kept,link)
    live(d,k.dependencies.invalid) && issubset(d.roots,snap.permissions) || return answer("withdrawn")
    version=isnothing(j.ancestor) ? nothing : last(j.ancestor.chain).id
    active=cleared(book,EDITS*j.schema,k.dependencies.invalid)
    (isnothing(active) ? nothing : last(active.chain).id)==version || return answer("superseded")
    q.through==d.through<q.at==snap.at-1 && q.parent==step.id && q.ids==d.ids &&
        q.guaranteed>0 && length(q.masks)==length(d.ids) || error("Changed discrimination issue")
    origins=unique([snap.prefix,group])
    isdisjoint(origins,d.roots) || return answer("overlap")
    x=r.definition
    view=mask_view(x,step.index)
    isnothing(step.extension) || (view=refine_view(view,step.extension.columns))
    # Rebind the signed prefix without including the newly observed answer.
    n=q.at÷2
    request=merge(snap,(;phase=:before,permissions=snap.permissions[1:n],prefix=snap.permissions[n]))
    prior_roots=unique([r.binding;r.origins])
    rebound=BindingChallenge(:before_use,request.prefix,d,view,q.parent,prior_roots,q.at)
    q==T.advance_search!(T.joint_workspace(k),request,rebound) || error("Changed observable masks")
    truth=BitVector((x.images[step.index] .== actual[x.sites]) .& first(view.inputs))
    kept=findall(==(truth),q.masks)
    length(d.ids)-length(kept)>=q.guaranteed || error("Invalid elimination guarantee")
    witness=(;parent=q.parent,issued=q.at,settled=snap.at,roots=origins,
        sample=T.relation_example(view,1,truth))
    support=unique([d.support;r.binding;r.origins;q.binding;q.parent])
    decisions=NamedTuple[d.decisions;witness]
    if length(kept)>1
        codes=isempty(d.codes) ? Int[] : d.codes[kept]
        entries[i]=merge(d,(;through=snap.at,classes=d.classes[kept],ids=d.ids[kept],codes,
            support,roots=unique([d.roots;origins]),parents=[d.parents;q.parent],decisions))
    else
        deleteat!(entries,i)
    end
    book.stats[DISPUTES*j.schema]=(;entries)
    isempty(kept) && return answer("refuted")
    length(kept)>1 && return answer("ambiguous";kept)
    parent=isnothing(j.ancestor) ? nothing : last(j.ancestor.chain)
    graph=d.graphs[d.ids[only(kept)]]
    rule=T.induce_relation_editor(j.a,j.b;ancestor=parent,composition=graph,
        published=snap.at,decisions)
    rule.status==:generated || return answer(String(rule.status);kept)
    link=publish!(k,book,j.schema,j.portable,rule,j.ancestor,support)
    isnothing(link) && return answer("withdrawn";kept)
    answer("generated";kept,link)
end
