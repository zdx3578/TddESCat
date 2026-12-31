# A complete prediction is the unit of selection. Slots only identify
# executable suppliers. They have no lexical weight or preferred ordering.
const SELECTOR=SPACE*"selector"
const INITIAL="signed"

function outcomes(rows,uses,base,signed)
    bindings=Dict{String,Dict{Int,Int}}()
    bad=Set{String}()
    function project(path,sites,v)
        isnothing(v) && return
        port=get!(Dict{Int,Int},bindings,path)
        for (k,a) in zip(sites,v)
            get!(port,k,a)==a || push!(bad,path)
        end
    end
    for (r,u) in zip(rows,uses)
        u.valid || continue
        x=r.definition
        for j in 2:length(x.paths)
            project("slot/"*x.paths[j],x.sites,x.images[j])
        end
        project("factor",x.sites,u.execution.image)
        for p in u.edits
            isnothing(p.generated) || project("editor",x.sites,p.generated.image)
        end
    end
    images=Dict(INITIAL=>signed,"unchanged"=>base)
    for (key,links) in bindings
        key in bad && continue
        image=copy(signed)
        for (k,v) in links
            image[k]=v
        end
        images[key]=image
    end
    images
end

# Reuse the common constrained factor. Read the caller, the available
# methods, their coequal outputs and their producers as opaque identities.
# No proposal value from a different task is used as an observation.
function comparison_context(command,rows,keys,classes)
    owners=sort!(unique(String[r.owner for r in rows]))
    String[T.semantic_hash(t) for t in (command,keys,(keys,classes),owners)]
end

function selection_factor!(work,snap,history,context,keys)
    domain=sort!(unique([keys;String[k for h in history for k in h.best]]))
    ids=Dict(name=>i for (i,name) in pairs(domain))
    columns=[N.labels([String[h.context[j] for h in history];context[j]]) for j in eachindex(context)]
    read(i)=Int[col[i] for col in columns]
    evidence=NamedTuple[(;h.event,readings=[read(i)],allowed=[Int[ids[k] for k in h.best]])
        for (i,h) in pairs(history)]
    purpose=T.semantic_hash((snap.prefix,snap.anchor,"complete",context))
    solution=factor!(work,snap,purpose,evidence,1,read(length(history)+1))
    (;purpose,domain,solution)
end

function instruction(scores,names,values,excluded)
    # Evaluate the same unmodified original on every occurrence. A local
    # correction may not trade lost complete answers for more right cells.
    best=(0,0)
    options=String[]
    for id in names
        id in excluded && continue
        score=get(scores,id,(0,0))
        min(score...)<0 && continue
        if score>best
            best=score
            empty!(options)
        end
        score==best && push!(options,id)
    end
    isempty(options) && error("Lost unmodified alternative")
    agreed=allequal(values[k] for k in options)
    id=agreed ? first(options) : INITIAL
    (;id,options,agreed,best)
end

function standing(history,context,axis)
    scores=Dict{String,Tuple{Int,Int}}()
    for h in history
        axis>0 && h.context[axis]!=context[axis] && continue
        for (id,a,b) in h.rewards
            scores[id]=get(scores,id,(0,0)) .+ (a,b)
        end
    end
    scores
end

# Each selector is itself a program. Its output was committed before the
# observation, so a later decision can compare it with its own inputs.
function selection!(work,snap,book,order,rows,uses,base,signed)
    order.mode in ("shadow","no_retention","no_discovery") && return nothing
    images=outcomes(rows,uses,base,signed)
    names=sort!(collect(keys(images)))
    classes=N.labels([images[k] for k in names])
    allequal(classes) && return nothing
    prior=cleared(book,SELECTOR,work.dependencies.invalid)
    history=isnothing(prior) ? NamedTuple[] : prior.history
    sources=String[h.event for h in history]
    allunique(sources) && issubset(sources,order.reads) && (isnothing(prior) || prior.anchor==order.anchor) ||
        error("Crossed comparison history")
    context=comparison_context(order.selected,rows,names,classes)
    factor=selection_factor!(work,snap,history,context,names)
    # Suspended programs remain observable but cannot advise this caller.
    blocked=String[]
    for h in history
        first(h.context)==first(context) && (blocked=h.blocked)
    end
    scores=standing(history,context,0)
    target=Dict(k=>k for k in names)
    label=Dict(k=>j for (k,j) in zip(names,classes))
    direct=instruction(scores,names,label,String[])
    generated=NamedTuple[]
    for axis in 0:length(context)
        table=axis==0 ? scores : standing(history,context,axis)
        limit=instruction(table,names,label,blocked)
        key="selector/"*string(axis)
        target[key]=limit.id
        label[key]=label[limit.id]
        push!(generated,(;key,axis,limit))
    end
    peers=factor.domain[factor.solution.options]
    if !isempty(peers) && all(k->haskey(label,k) && k ∉ blocked,peers) &&
            allequal(label[k] for k in peers)
        target["selector/joint"]=first(peers)
        label["selector/joint"]=label[first(peers)]
    end
    programs=sort!(collect(keys(target)))
    active=instruction(scores,programs,label,blocked)
    selected=target[active.id]
    # Removing the constructor excludes all of its advice and descendants.
    # The paired losses of its inputs were measured before that choice and
    # have no incoming edge from the chosen program.
    concrete=String[target[k] for k in programs]
    digest=T.semantic_hash([images[names[findfirst(==(j),classes)]] for j in 1:maximum(classes)])
    (;names,classes,digest,context,sources,history=T.semantic_hash(history),blocked,factor,
        direct,generated,programs,concrete,active,selected,signature=T.semantic_hash(images[selected]),
        changed=images[selected]!=signed,different=images[selected]!=images[direct.id],control=false)
end

function settle_selection!(k,book,order,plan,rows,base,signed,actual,event,group,retain)
    s=get(plan,:selection,nothing)
    isnothing(s) && return nothing
    invalid=k.dependencies.invalid
    prior=cleared(book,SELECTOR,invalid)
    history=isnothing(prior) ? NamedTuple[] : prior.history
    s.history==T.semantic_hash(history) || return (;state="withdrawn")
    images=outcomes(rows,plan.uses,base,signed)
    names=sort!(collect(keys(images)))
    names==s.names && !s.control && T.semantic_hash(images[s.selected])==s.signature ||
        error("Changed whole prediction")
    losses=Dict(name=>count(images[name] .!= actual) for name in names)
    best=minimum(values(losses))
    allowed=String[n for n in names if losses[n]==best]
    original=losses[INITIAL]
    target=Dict(zip(s.programs,s.concrete))
    selected=losses[s.selected]
    direct=losses[s.direct.id]
    rewards=Tuple{String,Int,Int}[]
    blocked=copy(s.blocked)
    restored=String[]
    for id in s.programs
        loss=losses[target[id]]
        push!(rewards,(id,Int(iszero(loss))-Int(iszero(original)),original-loss))
        if retain && id in blocked && iszero(loss) && original>0
            push!(restored,id)
        end
    end
    setdiff!(blocked,restored)
    # A destructive complete-frame reversal restricts only the chosen
    # procedure on this complete command. Fresh evidence may reprove it.
    retired=retain && selected>0 && iszero(original) ?
        String[id for id in s.active.options if images[target[id]]==images[s.selected]] : String[]
    append!(blocked,retired)
    sort!(blocked)
    replayed=s.changed && any(h->first(h.context)==first(s.context) && s.active.id in h.restored,history)
    all(iszero, (selected,direct)) && s.different && error("Distinct full answers both correct")
    if retain
        any(h->h.group==group || h.event==event,history) && error("Repeated selection confirmation")
        row=(;event,group,s.context,best=allowed,rewards,blocked,restored)
        roots=unique(String[isnothing(prior) ? String[] : prior.roots;event;group])
        support=unique(String[isnothing(prior) ? String[] : prior.support;order.seal;plan.seal;
            String[u.binding for u in plan.uses];String[p.generated.id for u in plan.uses for p in u.edits
                if !isnothing(p.generated)]])
        book.stats[SELECTOR]=(;order.anchor,roots,support,history=NamedTuple[history;row])
    end
    gain(m)=Int(iszero(selected))-Int(iszero(m))
    (;state="measured",original,selected,direct,best=allowed,rewards,retired,restored,replayed,
        net=gain(original),intervention=gain(direct),positions=original-selected)
end
