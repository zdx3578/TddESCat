# A producer already proposes an image. Its exact remaining task is to
# discover which changes to keep. Only pre-action comparisons are ports.
# No permission to edit the original commitment is part of this interface.
function mask_view(x,index)
    original=first(x.images)
    selected=x.images[index]
    inputs=BitVector[selected .!= original]
    for (j,v) in pairs(x.images)
        j in (1,index) && continue
        push!(inputs,v .== original,v .== selected)
    end
    (;phase="before",domain=(length(original),1),headers=ones(Int,length(inputs)),
        roles=collect(eachindex(inputs)),inputs,complete=true)
end

function initial_mask(view)
    # Reify the registered caller's actual unfiltered edit, not a target.
    rule=only(r for r in T.relation_catalog(view.headers,1) if r.port==1)
    NamedTuple[(;rule.symbol,rule.port,args=Int[])]
end

function predicted_mask(xs,view)
    isempty(xs) && return nothing
    adapters=T.relation_adapters(view.headers,1)
    masks=[T.execute_relation(g,view,1;adapters) for g in xs]
    allequal(masks) ? first(masks) : nothing
end
function apply_mask(x,index,mask)
    isnothing(mask) && return nothing
    original=first(x.images)
    chosen=x.images[index]
    length(mask)==length(original) || error("Incomplete member mask")
    ifelse.(mask,chosen,original)
end

# A lost definition, receipt, confirmation group or editor invalidates
# every transfer downstream of it. No negative result is learned here.
function live(state,invalid)
    isnothing(state) || isdisjoint(state.roots,invalid) && isdisjoint(state.support,invalid)
end
function cleared(book,key,invalid)
    item=get(book.stats,key,nothing)
    live(item,invalid) ? item : nothing
end

function preview_edit(book,r,index,snap,at,invalid;work,prefix)
    x=r.definition
    view=mask_view(x,index)
    id=T.semantic_hash((r.id,index))
    # Role names, values, case identifiers and coordinates are excluded
    # from transferable bodies. The caller still checks port order/types.
    prior=cleared(book,WORK*id,invalid)
    extension=language(work,prefix,x,snap,prior)
    ports=isnothing(extension) ? Tuple{Int,Int}[] : extension.ports
    isnothing(extension) || (view=refine_view(view,extension.columns))
    base=(view.headers,view.phase,x.paths[index],x.paths[2:end])
    schema=T.semantic_hash(isempty(ports) ? base : (base,ports))
    parent=initial_mask(view)
    known=isnothing(prior) ? nothing : prior.repair
    current=isnothing(known) ? first(view.inputs) : predicted_mask(known.programs,view)
    old=apply_mask(x,index,current)
    generated=nothing
    archive=cleared(book,EDITS*schema,invalid)
    # Bind only an earlier, complete definition. If this parent has its
    # own proof, it remains in the removal replay.
    if !isnothing(archive) && archive.through<at && r.binding ∉ invalid &&
            (isnothing(prior) || prior.retired!=last(archive.chain).id) &&
            isdisjoint(archive.roots,r.origins) &&
            isdisjoint(archive.roots,unique([r.binding;isnothing(prior) ? String[] : prior.roots]))
        fresh=T.reconstruct_editors(archive.chain,view,parent;at,parent=id,
            roots=[r.binding],invalid)
        if fresh.status==:generated
            last_rule=last(archive.chain)
            image=apply_mask(x,index,fresh.value)
            others=unique(copy(x.images))
            isnothing(old) || push!(others,old)
            for stage in fresh.stages[1:end-1]
                push!(others,apply_mask(x,index,stage.value))
            end
            unique!(others)
            before=T.semantic_hash(others)
            # Delete the new edge and its descendants on the same parent.
            # The fixed portfolio and all ancestors remain competitors.
            again=T.reconstruct_editors(archive.chain,view,parent;at,parent=id,
                roots=[r.binding],invalid=union(invalid,[last_rule.id]))
            again.status==:withdrawn && again.stages==fresh.stages[1:end-1] ||
                error("Deletion kept a dependent operator")
            without=isempty(again.stages) ? old : apply_mask(x,index,last(again.stages).value)
            same=!isnothing(prior) && prior.tested==last_rule.id
            generated=(;last_rule.id,last_rule.definition,last_rule.depth,graph=fresh.graph,
                image,without,different=image!=without,before,after=T.semantic_hash(unique([others;[image]])),
                opportunity=!same && image ∉ others)
        end
    end
    previous=isnothing(prior) ? nothing : prior.event
    program=isnothing(known) ? nothing : known.id
    distinctions=distinction_requests(work,book,r,view,schema,id,prior,at,snap)
    (;id,index,schema,previous,program,old,generated,extension,distinctions)
end

function new_edits(book,r,snap,at,invalid;work,prefix)
    unique_images=Set{Vector{Int}}([first(r.definition.images)])
    items=NamedTuple[]
    for index in 2:r.candidates+1
        v=r.definition.images[index]
        v in unique_images && continue
        push!(unique_images,v)
        push!(items,preview_edit(book,r,index,snap,at,invalid;work,prefix))
    end
    items
end

# At most one maintenance ticket per original occurrence. Keep a pending
# typed frontier with the original sources (never a restarted search).
function search_edit(k,snap,id,examples,prior,budget)
    if isnothing(prior)
        work=T.joint_workspace(k)
        e=T.RelationEditUse(snap.prefix,id,examples;budget)
    else
        work=merge(T.joint_workspace(k),(;constructions=deepcopy(prior.constructions)))
        snap=prior.snap
        e=T.RelationEditUse(snap.prefix,id,prior.examples;budget,resume=prior.token)
    end
    result=T.advance_search!(work,snap,e)
    pending=result.state=="pending" ?
        (;snap,work.constructions,e.examples,token=result.continuation) : nothing
    (;result,pending)
end

function publish!(k,book,schema,portable,rule,ancestor,support)
    chain=isnothing(ancestor) ? NamedTuple[] : copy(ancestor.chain)
    push!(chain,rule)
    deps=unique(String[support;rule.id;rule.definition;rule.lineage;rule.definitions])
    candidate=(;chain,rule.through,rule.roots,support=deps)
    live(candidate,k.dependencies.invalid) || return nothing
    reads=setdiff(unique([deps;rule.roots]),[rule.id])
    T.register_consumer!(k.dependencies,rule.id,(;kind=:relation_edit,
        rule.definition,rule.through,rule.prior);reads)
    book.stats[EDITS*schema]=candidate
    # Historical projections require the complete original signature.
    if portable
        registry=get(book.stats,PUBLISHED,(;schemas=String[]))
        book.stats[PUBLISHED]=(;schemas=unique([registry.schemas;schema]))
    end
    (;rule.id,rule.definition,rule.depth,rule.prior,rule.roots,rule.parents,rule.through,
        rule.lineage,rule.definitions)
end

function evolve!(k,book,witness,step,ancestor,support)
    invalid=k.dependencies.invalid
    parent=isnothing(ancestor) ? nothing : last(ancestor.chain)
    version=isnothing(parent) ? nothing : parent.id
    key=MATERIAL*T.semantic_hash((step.schema,version))
    prior=cleared(book,key,invalid)
    roots=T.relation_teaching(witness)
    # Different corrections must not come from the same paid data. Public
    # feature sources are kept separately from actual teaching observations.
    ticket=(;witness.parent,witness.issued,witness.settled,witness.old,witness.replacement,
        witness.predecessor,training=[r.at for r in witness.training],roots,
        ancestor=version)
    reason=isnothing(prior) ? "source" : "overlap"
    portable=isnothing(step.extension) || isempty(step.extension.ports)
    if !isnothing(prior) && prior.witness.parent!=witness.parent &&
            isdisjoint(prior.roots,roots)
        rule=T.induce_relation_editor(prior.witness,witness;ancestor=parent)
        deps=unique(String[prior.support;support;step.id])
        if rule.status==:generated
            link=publish!(k,book,step.schema,portable,rule,ancestor,deps)
            if !isnothing(link)
                delete!(book.stats,key)
                return (;state="generated",ticket,link...)
            end
            reason="withdrawn"
        elseif rule.status==:unbound
            # The edit pattern left an output variable with no input.
            # Re-enter the same search with the two repairs as operands.
            job=missing_binding!(book,prior.witness,witness,step.schema,portable,ancestor,deps)
            delete!(book.stats,key)
            return (;state="binding",ticket,left=prior.witness.parent,job)
        else
            reason=String(rule.status)
        end
    end
    # Siblings from the same receipt provide no second confirmation.
    if isnothing(prior) || isempty(intersect(prior.roots,roots))
        book.stats[key]=(;witness,roots,support=unique(String[step.id;support]))
    end
    (;state="waiting",ticket,reason)
end

# A repair is an edit of an existing caller. Training and held-out execution
# must both be witnessed; a previously generated edit is never its own judge.
function settle_edit!(k,book,snap,r,step,actual,group,budget,frozen)
    x=r.definition
    (;index,id,schema)=step
    view=mask_view(x,index)
    extension=step.extension
    ports=isnothing(extension) ? Tuple{Int,Int}[] : extension.ports
    isnothing(extension) || (view=refine_view(view,extension.columns))
    truth=BitVector((x.images[index] .== actual) .& first(view.inputs))
    sample=T.relation_example(view,1,truth)
    item=(;at=snap.at,roots=unique([snap.prefix,group]),sample,raw=map(v->UInt8.(v),x.images))
    parent=initial_mask(view)
    invalid=k.dependencies.invalid
    prior=cleared(book,WORK*id,invalid)
    step.previous==(isnothing(prior) ? nothing : prior.event) ||
        return (;id,state="withdrawn")
    examples=isnothing(prior) ? NamedTuple[] : refined_examples(prior.examples,extension)
    repair=isnothing(prior) ? nothing : prior.repair
    pending=isnothing(prior) ? nothing : prior.pending
    teaching=nothing
    changed=nothing
    old=isnothing(repair) ? parent : first(repair.programs)
    ancestor=nothing
    original=parent
    retired=isnothing(prior) ? nothing : prior.retired
    tested=isnothing(prior) ? nothing : prior.tested
    if !isnothing(step.generated)
        g=step.generated
        # A sibling may have settled on this same receipt. It cannot create
        # or erase a parent for a decision that has already been frozen.
        chain=get(frozen,schema,nothing)
        if !isnothing(chain) && last(chain.chain).id==g.id
            prediction=T.execute_relation(g.graph,view,1)
            tested=g.id
            predicted=apply_mask(x,index,prediction)
            predicted==g.image || error("Changed child graph")
            changed=(;g.id,correct=prediction==truth,errors=count(predicted .!= actual),
                removed=isnothing(g.without) ? nothing : count(g.without .!= actual))
            if prediction!=truth
                retired=g.id
                ancestor=chain
                old=g.graph
                if length(chain.chain)>1
                    previous=T.reconstruct_editors(chain.chain[1:end-1],view,parent;
                        at=snap.at-1,parent=id,roots=[r.binding],invalid)
                    previous.status==:generated || error("Missing generator dependency")
                    original=previous.graph
                end
            end
        end
    end
    # Never teach two passes with the same physical outcome.
    if any(e->!isdisjoint(e.roots,item.roots),examples)
        return (;id,state="overlap")
    end
    if !isnothing(repair)
        surviving=filter(g->T.execute_relation(g,view,1)==truth,repair.programs)
        if length(surviving)==length(repair.programs) && length(surviving)==1 &&
                !repair.verified && !isnothing(step.old)
            lesson=(;parent=id,old=repair.old,replacement=only(surviving),training=repair.training,
                repair.issued,settled=snap.at,holdout=item,repair.predecessor)
            if T.relation_witness(lesson)==:observed
                teaching=evolve!(k,book,lesson,step,repair.ancestor,[prior.support;r.binding;r.origins])
                repair=merge(repair,(;verified=true))
            end
        elseif isempty(surviving)
            repair=nothing
        elseif length(surviving)<length(repair.programs)
            repair=merge(repair,(;programs=surviving,issued=snap.at+1,
                id=T.semantic_hash((snap.prefix,id,surviving))))
        end
    end
    push!(examples,item)
    obstruction=indistinguishable(examples)
    last_read=isnothing(extension) ? nothing : extension.proof
    blocked_on=if isempty(obstruction) || isnothing(prior)
        nothing
    elseif isnothing(last_read)
        get(prior,:blocked_on,nothing)
    elseif isnothing(last_read.port)
        last_read.key
    end
    blocked=!isnothing(blocked_on)
    state="supported"
    proof=nothing
    if !isempty(obstruction)
        state="reading"
        pending=nothing
        repair=nothing
    elseif !isnothing(pending) || !isnothing(ancestor) ||
            (isnothing(repair) && any(e->first(e.sample.view.inputs)!=e.sample.truth,examples))
        state="pending"
        if budget[]>0
            # Spend from a common work queue. A pending search is resumed
            # before it may consume a later sample as a validation.
            charge=min(4096,budget[])
            budget[]-=charge
            report=search_edit(k,snap,id,examples,pending,charge)
            (;result,pending)=report
            state=result.state
            state=="withdrawn" && return (;id,state)
            proof=(;result.signature,result.tested,result.aliases,result.classes,
                result.witnesses,result.programs)
            if state=="complete"
                fits=filter(g->all(e->T.execute_relation(g,e.sample.view,1)==e.sample.truth,
                    examples),result.programs)
                if !isempty(fits)
                    key=T.semantic_hash((id,snap.prefix,result.signature,fits))
                    repair=(;id=key,old,predecessor=original,ancestor,programs=fits,
                        training=copy(examples),issued=snap.at+1,verified=false)
                    state="repaired"
                else
                    state="refuted"
                    repair=nothing
                end
            end
        end
    end
    roots=unique(String[v for e in examples for v in e.roots])
    support=isnothing(prior) ? String[] : copy(prior.support)
    append!(support,[id;r.binding;r.origins])
    if !isnothing(repair) && !isnothing(repair.ancestor)
        append!(support,repair.ancestor.support)
        append!(support,repair.ancestor.roots)
    end
    if !isempty(ports)
        lag=maximum(p->max(0,-minimum(p)),ports)
        for t in examples, i in t.at÷2-lag:t.at÷2
            push!(support,snap.permissions[i])
        end
    end
    book.stats[WORK*id]=(;examples,roots,support=unique!(support),repair,pending,retired,tested,
        event=snap.prefix,ports,obstruction,blocked,blocked_on)
    (;id,state,obstruction,blocked,proof,teaching,changed)
end
