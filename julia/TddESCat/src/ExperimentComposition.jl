# The ordinary reader could not pull its observed output back to any
# registered address. Keep the actual obligation. Only the already selected
# whole command can ask for further computation on unclaimed members.
const RECIPE="experiment-search/recipe/"
recipe_key(problem,c)=RECIPE*T.semantic_hash((problem,c))
const READ_BUDGET=65536
const COMMAND_BUDGET=8*READ_BUDGET

function record_gap!(pool,problem,indices,answers,sites,prior,conflict,mode)
    (isnothing(pool) || mode in (:no_failure,:no_discovery)) && return
    button=first(pool.d.samples[first(indices)].command)
    push!(get!(Vector{NamedTuple},pool.gaps,button),(;problem,indices,answers,sites,prior,conflict))
end

struct ReadGapEvent
    kind::Symbol
    origin::String
    data::NamedTuple
end

function read_signature()
    g=A.ReadGraph(A.ReadPort(:surface,:image),A.ReadPort(:input,:site))
    op=only(A.available_reads(g,:colour))
    (;op,result=A.ReadCatalog[op].result)
end

# Re-run the chosen scalar program as a composition of the actual image
# reader, any required command projection and the newly derived operations.
# This interpreter receives original before frames, never the inverse index.
function execute_recipe(d,c,indices,program)
    signature=read_signature()
    ports=A.ReadPort[A.ReadPort(:surface,:image),A.ReadPort(:command,:command)]
    fixed=filter(!iszero,program.sites)
    append!(ports,[A.ReadPort(Symbol(:site,k),:site) for k in fixed])
    graph=A.ReadGraph(ports...)
    width=size(d.frame,2)
    bound=Int[]
    for k in program.sites
        point=if iszero(k)
            op=only(A.available_reads(A.ReadGraph(ports[2]),:site))
            A.compose_read!(graph,op,2)
        else
            2+searchsortedfirst(fixed,k)
        end
        push!(bound,A.compose_read!(graph,signature.op,1,point))
    end
    for (name,inputs) in program.ops
        push!(bound,A.compose_read!(graph,Symbol(name),bound[inputs]...))
    end
    root=bound[program.root]
    graph.kinds[root]==signature.result || error("Different recursive read purpose")
    function read(frame,command,before)
        values=Dict(:surface=>A.ReadDatum(frame,:before,before),:command=>A.ReadDatum(command,:before,before))
        for k in fixed
            values[Symbol(:site,k)]=A.ReadDatum(D.point(width,k),:before,before)
        end
        r=A.evaluate_read(graph,root,values)
        r.known && r.reads==[before] || error("Unbound recursive read")
        Int(r.value)
    end
    fitted=Int[]
    for i in indices
        s=d.samples[i]
        push!(fitted,read(s.frame,s.command,s.before))
    end
    (;fitted,value=read(d.frame,c,d.before))
end

function recipe_summary(plan)
    w=plan.work
    program=if plan.status==:agreed
        variant=only(plan.variants)
        ops=[(string(op),collect(args)) for (op,args) in variant.graph.ops]
        (;variant.sites,ops,variant.root)
    end
    (;status=string(plan.status),w.spent,w.calls,w.classes,
        solutions=isnothing(w.solutions) ? nothing : string(w.solutions),
        counts=[(v.value,string(v.count)) for v in plan.variants],program)
end

function recipe_inputs(d,c,ports,indices)
    read(frame,command,k)=k==0 ? G.at(frame,command[2:3]...) : D.ink(frame,k)
    columns=[Int[read(d.samples[i].frame,d.samples[i].command,k) for i in indices] for k in ports]
    current=Int[read(d.frame,c,k) for k in ports]
    (;columns,current)
end

# A request and its counterfactuals share column data, not answers.
# Nothing is claimed for an incomplete domain, even if a fit was found
# before the bound. The per-command cap also applies to repeated re-solves.
function solve_gap!(cache,remaining,d,c,ports,indices,answers,sources,excluded)
    budget=min(remaining[],READ_BUDGET)
    if budget==0 || length(ports)-length(excluded)>budget÷(length(indices)+1)
        return (;budget,status=budget==0 ? "deferred" : "incomplete",spent=0,calls=0,
                 classes=nothing,solutions=nothing,counts=Tuple{Int,String}[],program=nothing)
    end
    data=get!(cache,indices) do
        recipe_inputs(d,c,ports,indices)
    end
    result=A.solve_read_requirements(read_signature().result,ports,data.columns,answers,
                                     data.current,sources;budget,excluded)
    result.work.depth in (2,nothing) || error("Address reader was already available")
    # An incomplete operation may have required a larger atomic charge.
    remaining[]-=result.complete ? result.work.spent : budget
    (;budget,recipe_summary(result)...)
end

function bind_recipe(d,c,ports,g,old,out,sources)
    # Only a previously tested, still-fitting program can answer a split.
    # It is explicitly recorded as a hypothesis, alongside the cold split.
    if !isnothing(old)
        n=old.checked
        n<length(sources) && old.event in sources[n+1:end] &&
            old.support==T.semantic_hash((sources[1:n],g.answers[1:n])) ||
            error("Detached recipe confirmation")
    end
    out.status in ("agreed","split") || return nothing
    if !isnothing(old) && !isnothing(old.program) && issubset(old.program.sites,ports)
        actual=execute_recipe(d,c,g.indices,old.program)
        if actual.fitted==g.answers
            any(v->first(v)==actual.value,out.counts) || error("Lost fitting program")
            return (;path="reuse",old.program,actual.value)
        end
    end
    out.status=="agreed" || return nothing
    program=out.program
    actual=execute_recipe(d,c,g.indices,program)
    actual.fitted==g.answers && actual.value==first(only(out.counts)) ||
        error("Composed read failed substitution")
    (;path=isnothing(old) ? "new" : "reproof",program,actual.value)
end

function recursive_rows(plan,c,pool,predictions,forecast)
    (;d,book,groups,offer)=pool
    d.before==plan.before && d.anchor==book.anchor==plan.anchor && D.source_ids(d)==plan.reads ||
        error("Detached recursive request")
    width=size(d.frame,2)
    used=isnothing(plan.choice) ? BitSet() : BitSet(plan.choice.sites)
    isnothing(offer) || union!(used,(D.site(width,p...) for p in offer.effect.members))
    if !isnothing(predictions)
        for p in predictions.rows
            union!(used,p.sites)
        end
    end
    gaps=sort!([g for g in pool.gaps[first(c)] if isdisjoint(used,g.sites)];by=g->first(g.sites))
    isempty(gaps) && return nothing
    ports=sort!(Int[first(b.sites) for b in d.groups if !all(iszero,b.answers)])
    first(c)==6 && pushfirst!(ports,0)
    recent=findlast(s->s.command==c,d.samples)
    prior_frame=isnothing(recent) ? nothing :
        recent==length(d.samples) ? d.frame : d.samples[recent+1].frame
    table=Dict(D.site(width,first(e.members)...)=>e.value for e in pool.tables[c] if e.phase==0)
    endpoint=Dict{Int,Int}()
    if !isnothing(forecast)
        Tuple(forecast.command)==c || error("Different endpoint command")
        for (phase,x,y,_,v) in forecast.edits
            phase==0 && (endpoint[D.site(width,x,y)]=v)
        end
    end
    # Follow the signed terminal forecast. A process-only forecast cannot
    # silently acquire a commitment to keep every cell unchanged.
    issued=!isnothing(forecast) && (!isempty(endpoint) || get(forecast,:expects_empty,false)===true)
    cache=Dict{Vector{Int},NamedTuple}()
    by_request=Dict{Tuple{Vector{Int},Vector{Int}},Int}()
    remaining=Ref(COMMAND_BUDGET)
    requests=NamedTuple[]
    pending=NamedTuple[]
    for g in gaps
        (;indices,answers,prior,problem,sites,conflict)=g
        sources=String[d.samples[j].event for j in indices]
        index=get!(by_request,(indices,answers)) do
            cold=solve_gap!(cache,remaining,d,c,ports,indices,answers,sources,Int[])
            push!(requests,(;indices,answers,cold))
            length(requests)
        end
        k=first(sites)
        old=plan.mode=="no_retention" ? nothing : get(book.stats,recipe_key(problem,c),nothing)
        !isnothing(old) && old.binding in pool.invalid && continue
        trial=bind_recipe(d,c,ports,g,old,requests[index].cold,sources)
        latest=isnothing(prior_frame) ? nothing : D.ink(prior_frame,k)
        final=issued ? Int[get(endpoint,j,prior) for j in sites] : nothing
        explicit=issued && (get(forecast,:expects_empty,false)===true || all(j->haskey(endpoint,j),sites))
        origins=[T.confirmation_group(groups,r) for r in sources]
        push!(pending,(;problem,sites,prior,conflict,index,sources,origins,
            reference=get(table,k,prior),latest,final,explicit,previous=old,trial))
    end
    isempty(pending) && return nothing
    # Each used leaf and the whole support are withdrawn in separate
    # worlds. Reconstruct all alternatives there, including aliases.
    components=discover_definitions(d,c,ports,requests,cache)
    canonical=map(requests) do q
        witness=q.cold.status=="agreed" ?
            (;q.cold.program,value=first(only(q.cold.counts))) : nothing
        operands=supported_recipes(d,c,q,ports,witness,components.inputs)
        (;witness,operands)
    end
    products=product_definitions!(components,requests,canonical)
    basis=scope_basis(d,groups)
    scope_budget=Ref(COMMAND_BUDGET)
    transport_cache=transport_state()
    guard_budget=Ref(COMMAND_BUDGET)
    challenge_budget=Ref(COMMAND_BUDGET)
    by_mask=Dict{Tuple{Int,Vector{Int}},Int}()
    masks=NamedTuple[]
    rows=NamedTuple[]
    for p in pending
        tests=Int[]
        if !isnothing(p.trial)
            request=requests[p.index]
            leaves=p.trial.program.sites
            for excluded in unique([[k] for k in leaves] ∪ [leaves])
                id=get!(by_mask,(p.index,excluded)) do
                    result=solve_gap!(cache,remaining,d,c,ports,request.indices,request.answers,p.sources,excluded)
                    push!(masks,(;p.index,excluded,result))
                    length(masks)
                end
                push!(tests,id)
            end
        end
        operand_image=supported_recipes(d,c,requests[p.index],ports,p.trial,components.inputs)
        q=requests[p.index]
        independent=canonical[p.index]
        application=forecast_definition(pool,c,ports,q,p,components.definitions[p.index],
            independent.witness,independent.operands,components.inputs[q.indices].data,plan.mode,products[p.index],basis)
        challenge=competing_images!(pool,ports,q,p,application,components,challenge_budget)
        scope=scoped_trial!(basis,pool,c,ports,q,p,components,challenge,plan.mode,scope_budget)
        domains=trial_guards!(scope,challenge,components,ports,q,guard_budget)
        transport=transport_row!(transport_cache,pool,c,q,p,components.definitions[p.index],application,basis,plan.mode)
        body=(;p...,tests,operand_image,application,challenge,scope,domains,transport)
        binding=T.semantic_hash((plan.before,c,requests[p.index],body))
        binding in pool.invalid || push!(rows,(;body...,binding))
    end
    isempty(rows) && return nothing
    (;ports,requests,masks,rows,remaining=remaining[],components.definitions,products,basis)
end

function solve_gap_event(knowledge,snapshot,event)
    (;plan,c,pool,predictions,forecast)=event.data
    event.kind==:before_use && event.origin==snapshot.prefix==plan.before &&
        snapshot.anchor==plan.anchor && snapshot.build==plan.build && snapshot.catalog==plan.catalog &&
        snapshot.generation==knowledge.dependencies.generation && snapshot.permissions.control===false &&
        snapshot.permissions.mode==plan.mode && isdisjoint(plan.reads,knowledge.dependencies.invalid) ||
        error("Stale recursive request")
    hasproperty(event.data,:recursive) &&
        return placement_search(plan,c,pool,predictions,event.data.recursive,forecast)
    recursive_rows(plan,c,pool,predictions,forecast)
end

function compose_predictions(plan,c,pool,predictions,forecast;recorded=nothing)
    (isnothing(pool) || c ∉ plan.proposal_inventory || !haskey(pool.tables,c) ||
     !haskey(pool.gaps,first(c))) && return nothing
    k=pool.knowledge
    snap=(;pool.snapshot...,generation=k.dependencies.generation)
    event=ReadGapEvent(:before_use,plan.before,(;plan,c,pool,predictions,forecast))
    charge=@timed T.advance_search!(k,snap,event)
    isnothing(charge.value) && return nothing
    cost=isnothing(recorded) ? T.search_charge(charge,nothing,"composition") : recorded
    keys(cost)==(:elapsed_ns,:allocated,:compile_ns) && all(n->n isa Int && n>=0,cost) ||
        error("Invalid composition cost")
    (;version=1,control=false,charge.value...,cost)
end

function observed_recipes(order,groups,ref,after,boundary)
    sealed=order.recursive
    sealed.version===1 && sealed.control===false && !isempty(sealed.rows) &&
        allunique(p.problem for p in sealed.rows) && ref ∉ order.reads || error("Invalid recursive use")
    group=T.confirmation_group(groups,ref)
    related=!isnothing(group) && any(r->T.confirmation_group(groups,r)==group,order.reads)
    # Every confirmed transition in the prefix participates in grouping.
    # The segment anchor is the initial observation, not a paid transition.
    ancestry=if boundary=="continuous"
        related ? "overlap" : string(T.assess_source_independence(groups,ref,order.reads[2:end]).status)
    end
    scoped=scope_separation(sealed.basis,order,groups,ref,boundary,related)
    payments=NamedTuple[]
    for p in sealed.rows
        request=sealed.requests[p.index]
        p.sources==order.reads[request.indices .+ 1] && p.origins==[T.confirmation_group(groups,r) for r in p.sources] &&
            p.binding==T.semantic_hash((order.before,order.selected,request,Base.structdiff(p,(;binding=nothing)))) ||
            error("Changed recursive use or origins")
        status=isnothing(p.trial) ? "unanswered" : "unknown"
        separation=errors=withdrawn=nothing
        actual=Int[]
        if boundary=="continuous"
            basis=T.assess_source_independence(groups,ref,p.sources)
            separation=related ? "overlap" : string(basis.status)
            actual=Int[D.ink(last(after.frames),k) for k in p.sites]
            misses(v)=isnothing(v) ? nothing : count(!=(v),actual)
            cold=request.cold.status=="agreed" ? first(only(request.cold.counts)) : nothing
            predicted=isnothing(p.trial) ? nothing : misses(p.trial.value)
            final=isnothing(p.final) ? nothing : count(i->actual[i]!=p.final[i],eachindex(actual))
            errors=(;predicted,original=misses(p.reference),unchanged=misses(p.prior),latest=misses(p.latest),
                    domain_last=misses(last(request.answers)),final,cold=misses(cold))
            if !isnothing(p.trial) && separation=="separate" && order.mode!="shadow"
                status=iszero(predicted) ? "supported" : "refuted"
                status=="refuted" && (withdrawn=p.binding)
            end
        end
        application=measured_application(p,actual,ancestry,order.mode)
        challenge=measure_challenge(p,actual,ancestry,order.mode)
        scope=observe_scope(p.scope,actual,scoped,order.mode)
        transport=measure_transport(p.transport,actual,isnothing(scoped) ? ancestry : scoped,order.mode)
        push!(payments,(;p.binding,status,separation,group,actual,errors,withdrawn,application,challenge,scope,transport))
    end
    payments
end

function permitted_recipes(order,measured,live,invalid,book)
    uses=NamedTuple[]
    for (p,r) in zip(order.recursive.rows,measured.recursive)
        allowed=live && p.binding ∉ invalid && (isnothing(p.previous) || p.previous.binding ∉ invalid)
        old=order.mode=="no_retention" ? nothing :
            get(book.stats,application_key(p.problem,order.selected),nothing)
        eligible=allowed && application_stamp(old)==p.application.previous &&
            (isnothing(old) || live_application(old,invalid))
        row=allowed ? r : merge(r,(;status="withdrawn",withdrawn=nothing))
        application=eligible ? r.application : merge(r.application,(;status="withdrawn",withdrawn=nothing))
        challenge=isnothing(r.challenge) || eligible ? r.challenge :
            merge(r.challenge,(;verdict="withdrawn",survivor=nothing,broken=nothing))
        scope=isnothing(r.scope) || eligible ? r.scope : merge(r.scope,(;verdict="withdrawn",survivor=nothing))
        transport=permitted_transport(p,r,eligible,book,order.mode,invalid)
        push!(uses,merge(row,(;application,challenge,scope,transport)))
    end
    uses
end

function update_recipes!(updates,book,order,paid,event)
    hasproperty(order,:recursive) || return
    for (p,r) in zip(order.recursive.rows,paid.recursive)
        r.status in ("supported","refuted") || continue
        key=recipe_key(p.problem,order.selected)
        get(book.stats,key,nothing)==p.previous || error("Stale recursive receipt")
        request=order.recursive.requests[p.index]
        program=r.status=="supported" ? p.trial.program : nothing
        item=(;event,p.binding,r.status,retired=r.withdrawn,checked=length(p.sources),
              support=T.semantic_hash((p.sources,request.answers)),program)
        push!(updates,key=>item)
    end
end
