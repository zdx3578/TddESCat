# Construct the missing coordinate input only after the original command
# has been chosen. A group that already had a positive example with the
# same starting value belongs to the original address search.
function placement_roles(d,c,plan,pool,predictions,recursive)
    width=size(d.frame,2)
    used=isnothing(plan.choice) ? BitSet() : BitSet(plan.choice.sites)
    isnothing(pool.offer) || union!(used,(D.site(width,p...) for p in pool.offer.effect.members))
    for other in (predictions,recursive)
        isnothing(other) && continue
        for r in other.rows
            union!(used,r.sites)
        end
    end
    for s in d.samples
        first(s.command)==first(c) || continue
        for (k,word) in s.writes
            prior,_=D.ends(word)
            D.ink(d.frame,k)==prior && push!(used,k)
        end
    end
    role=Dict{Int,Vector{Int}}()
    for b in d.groups
        all(iszero,b.answers) && continue
        for k in b.sites
            role[k]=b.sites
        end
    end
    (;role,used)
end

function placement_problem(d,c,fit)
    base=T.semantic_hash((d.anchor,c,fit.prior,fit.value,fit.offset))
    fit.context.state=="reciprocal" && return T.semantic_hash((base,"reciprocal"))
    fit.context.state=="contact" && return T.semantic_hash((base,"contact",fit.context.via))
    fit.context.state=="successor" && return T.semantic_hash((base,"successor",fit.context.period,fit.context.shape))
    isempty(fit.context.misses) ? base : T.semantic_hash((base,fit.context.required))
end

function live_placement(old,invalid)
    old.event ∉ invalid && old.binding ∉ invalid && old.problem ∉ invalid &&
        (!old.authorized || (!isnothing(old.group) && old.group ∉ invalid))
end

function placement_use(pool,plan,c,fit,program,problem,graph,budget=Ref(COMMAND_BUDGET))
    (;book,d,invalid)=pool
    old=plan.mode=="no_retention" ? nothing : get(book.stats,placement_key(problem),nothing)
    revision=ancestor=execution=nothing
    test=program.condition
    if !isnothing(test) && fit.context.state=="repaired" && plan.mode!="no_retention"
        # No authority is inherited from the broader claim.
        base=T.semantic_hash((d.anchor,c,fit.prior,fit.value,fit.offset))
        failed=get(book.stats,placement_key(base),nothing)
        if !isnothing(failed) && !failed.authorized &&
           any(i->d.samples[i].event==failed.event,fit.context.misses)
            revision=(;failed.problem,failed.binding,failed.event,failed.retired)
        end
    end
    path="trial"
    if !isnothing(old)
        i=findfirst(s->s.event==old.event,d.samples)
        !isnothing(i) && i in graph.exact && d.samples[i].command==c &&
            old.support==T.semantic_hash(plan.reads[1:i]) && old.problem==problem ||
            error("Detached placement receipt")
        path="reproof"
        if !live_placement(old,invalid)
            path="withdrawn"
        elseif old.authorized
            T.confirmation_group(pool.groups,old.event)==old.group && old.offset==fit.offset &&
                old.value==fit.value || error("Placement role changed")
            isnothing(test)==isnothing(old.test) || error("Changed placement condition")
            if fit.context.state=="contact"
                input=invoke_contact(d,graph,fit,old,program,budget)
                isnothing(input) && return nothing
            elseif fit.context.state=="reciprocal"
                input=invoke_reciprocal(d,graph,fit,old,budget)
                isnothing(input) && return nothing
            elseif fit.context.state=="successor"
                input=invoke_successor(d,fit,old,program)
            else
                height,width=size(d.frame)
                input=Int[]
                for k in graph.active
                    D.ink(d.frame,k)==old.value || continue
                    out=move_site(k,old.offset,height,width)
                    !iszero(out) && D.ink(d.frame,out)==fit.prior && push!(input,k)
                end
                if !isnothing(test)
                    probe=Int[a in fit.context.available for a in old.test.required]
                    condition=T.finite_table(old.test.body.domain,old.test.body.values)
                    old.test.required==fit.context.required && condition(probe)==test.value==1 ||
                        error("Outside previously authorized condition")
                end
            end
            input==program.sources || error("Different placement image")
            calculation=T.finite_table(old.body.domain,old.body.values)
            label=calculation([1])
            label==program.proof.value==fit.value+1 || error("Different transported value")
            execution=(;value=label-1,program=T.semantic_hash((old.offset,old.body,old.test)),reads=length(input))
            path="reuse"
            ancestor=old.binding
        end
    end
    problem in invalid && (path="withdrawn")
    use=path=="reuse" && placement_supported(fit.context)
    (;path,previous=application_stamp(old),ancestor,execution,use,revision)
end

# The cause belongs to a particular equation, before it has a trial or
# any outcome. A competing time test is an extension of a working map.
# The same contact construction can instead start from a failed equation.
function placement_trigger(f)
    c=f.context
    if c.state=="contact"
        extension=!isempty(c.covered)
        if hasproperty(f,:contact)
            f.contact.state=="defined" &&
                (extension ? f.contact.parent=="defined" : arrival_gap(f.contact.parent)) ||
                error("Detached contact parent")
        end
        return extension ? "opportunity" : "failure"
    elseif c.state in ("successor","reciprocal")
        arrival_gap(c.parent) || error("Missing predecessor failure")
        return "failure"
    elseif c.state=="repaired"
        isempty(c.misses) && error("Repair without a counterexample")
        return "failure"
    end
    c.state in ("consistent","distinguish") && isempty(c.misses) ||
        error("Unknown placement parent")
    "opportunity"
end

function placement_permitted(mode,s)
    mode=="no_discovery" && return false
    get(s,:version,0)<8 && return mode!="no_opportunity"
    all(p->!masked_trigger(Symbol(mode),placement_trigger(p)),s.programs)
end

# Computing the same answer as the original endpoint does not settle
# which program to trust on the first disagreement. Compare whole images
# before projecting onto free ports. The old endpoint may own other ports.
function endpoint_contrast(d,f,parts,gate,known,index,budget)
    (;prior,value,targets)=f
    inputs=Int[]
    if !isnothing(gate)
        budget[]-=sum(length,values(parts))
        budget[]<0 && return nothing
        for k in Iterators.flatten(values(parts))
            v=get(gate,k,prior)
            v==value || push!(inputs,v)
        end
        sort!(unique!(inputs))
    end
    unseen=setdiff(inputs,known)
    reference=foreign=Int[]
    state=isnothing(gate) ? "unsigned" : isempty(inputs) ? "same" : "proved"
    if !isempty(unseen)
        if isnothing(index[])
            budget[]-=length(gate)
            budget[]<0 && return nothing
            image=Dict{Tuple{Int,Int},Vector{Int}}()
            for (k,v) in gate
                push!(get!(Vector{Int},image,(D.ink(d.frame,k),v)),k)
            end
            index[]=image
        end
        reference=get(index[],(prior,value),Int[])
        budget[]-=length(targets)+length(reference)
        budget[]<0 && return nothing
        reference=sort(reference)
        foreign=Int[k for k in targets if get(gate,k,prior) ∉ (prior,value)]
        grows=0<length(reference)<length(targets) && isempty(foreign) && issubset(reference,targets)
        state=grows ? "extension" : "challenge"
    end
    (;state,inputs,known,unseen,reference,foreign)
end

# The full image must be independently confirmed. One receipt, including
# its support and withdrawal identity, must cover every claimed distinction.
function replacement_grant(order,law)
    s=order.placements
    x=law.contrast
    s.complete && placement_supported(law.context) && !isempty(x.unseen) &&
        issubset(x.known,x.inputs)
end

function promote_replacement(order,p)
    p.path=="reuse" && get(order.placements,:version,0)>=10 &&
        order.mode ∉ ("no_opportunity","no_retention","shadow","no_discovery") &&
        replacement_grant(order,order.placements.programs[p.slot])
end

# Freeze the whole pullback *before* removing occupied or disputed ports.
# An original promise may cover an excluded port but never cancel a rival.
function placement_obligation(f,gate,used,covered,results)
    isnothing(gate) && return nothing
    (;prior,value,targets)=f
    protected=Int[k for k in targets if get(gate,k,prior)==value]
    0<length(protected)<length(targets) || return nothing
    foreign=Int[k for k in targets if get(gate,k,prior) ∉ (prior,value)]
    contested=Int[k for k in targets if results[k]<0]
    omitted=Int[k for k in targets if k in used || k in covered || results[k]<0]
    (;targets=copy(targets),protected,foreign,contested,omitted)
end

function placement_search(plan,c,pool,predictions,recursive,forecast)
    (;d,groups)=pool
    d.before==plan.before && D.source_ids(d)==plan.reads && d.anchor==pool.book.anchor ||
        error("Detached placement request")
    origins=[T.confirmation_group(groups,s.event) for s in d.samples]
    budget=Ref(COMMAND_BUDGET)
    # Suppressing a question must never suppress a competing answer.
    # Reconstruct the same candidate set in every discovery arm, including
    # every deletion world. Gate only its service on the chosen command.
    width=size(d.frame,2)
    endpoint=Dict{Int,Int}()
    if !isnothing(forecast)
        Tuple(forecast.command)==c || error("Wrong placement command")
        for (phase,x,y,_,v) in forecast.edits
            phase==0 && (endpoint[D.site(width,x,y)]=v)
        end
    end
    signed=!isempty(endpoint) || (!isnothing(forecast) && get(forecast,:expects_empty,false)===true)
    gate=signed ? endpoint : nothing
    image_index=Ref{Union{Nothing,Dict{Tuple{Int,Int},Vector{Int}}}}(nothing)
    status=position_solve(d,c,eachindex(d.samples),budget;ordered=true,origins,endpoint=gate)
    empty(state)=(;state,origins,spent=COMMAND_BUDGET-max(budget[],0),obstacles=NamedTuple[],
        rows=NamedTuple[],programs=NamedTuple[],masks=NamedTuple[],mask_cost=0,complete=false,consumer=nothing)
    isnothing(status) && return empty("incomplete")
    (;graph,fits)=status
    isempty(fits) && return nothing
    basis=scope_basis(d,groups)
    !isnothing(basis) && basis.status!="reconstructed" && return empty("unassigned")
    exact=graph.exact
    any(i->isnothing(origins[i]),exact) && return empty("unassigned")
    # Missing origins can disprove a proposed action. They can never
    # support a positive effect or supply a previously earned permission.
    (;role,used)=placement_roles(d,c,plan,pool,predictions,recursive)
    table=Dict(D.site(width,pt...)=>e.value for e in pool.tables[c] if e.phase==0 for pt in e.members)
    lastafter=last(exact)==length(d.samples) ? d.frame : d.samples[last(exact)+1].frame
    rows=NamedTuple[]
    programs=NamedTuple[]
    obstacles=NamedTuple[]
    alloffers=Int[k for f in fits for k in f.targets]
    results=Dict(zip(alloffers,position_answers(fits,alloffers)))
    for f in fits
        (;prior,value,offset,targets)=f
        push!(obstacles,(;Base.structdiff(f,(;targets=nothing))...,size=length(targets)))
        f.status=="defined" || continue
        trigger=placement_trigger(f)
        masked=masked_trigger(Symbol(plan.mode),trigger)
        obstacles[end]=merge(obstacles[end],(;trigger,masked))
        masked && continue
        # Freeze the pullback of the new image with each prior role.
        # A previously unseen site belongs to the empty-history fibre.
        parts=Dict{Int,Vector{Int}}()
        covered=BitSet(get(f.context,:covered,Int[]))
        obligation=placement_obligation(f,gate,used,covered,results)
        isnothing(obligation) || (obstacles[end]=merge(obstacles[end],(;obligation)))
        for k in targets
            (k in used || k in covered || results[k]<0) && continue
            block=haskey(role,k) ? first(role[k]) : 0
            push!(get!(Vector{Int},parts,block),k)
        end
        isempty(parts) && continue
        problem=placement_problem(d,c,f)
        if f.context.state in ("contact","reciprocal") && isempty(covered) && signed &&
           (plan.mode=="no_retention" || !haskey(pool.book.stats,placement_key(problem))) &&
           all(k->get(endpoint,k,prior)==value,Iterators.flatten(values(parts)))
            # No new answer on the available ports. A later difference,
            # missing endpoint or disagreement with a live parent reopens it.
            deferred=(;reason="same_endpoint",sites=sort!(collect(Iterators.flatten(values(parts)))))
            obstacles[end]=merge(obstacles[end],(;deferred))
            continue
        end
        budget[]-=f.context.state=="successor" ? 2*(length(d.samples)-first(f.context.hits)) :
            length(exact)*length(graph.active)
        if hasproperty(f.context,:timing)
            budget[]-=length(d.samples)-first(f.context.timing.hits)
        end
        budget[]<0 && return empty("incomplete")
        program=position_program(d,graph,f,budget)
        isnothing(program) && return empty("incomplete")
        permission=placement_use(pool,plan,c,f,program,problem,graph,budget)
        isnothing(permission) && return empty("incomplete")
        cold=program.proof.value-1
        value=isnothing(permission.execution) ? cold : permission.execution.value
        known=permission.path=="reuse" ? copy(pool.book.stats[placement_key(problem)].rivals) : Int[]
        contrast=endpoint_contrast(d,f,parts,gate,known,image_index,budget)
        isnothing(contrast) && return empty("incomplete")
        if contrast.state=="challenge"
            permission=merge(permission,(;use=false))
        end
        definition=(;problem,prior,value,offset,targets,program,f.context,contrast)
        isnothing(obligation) || (definition=merge(definition,(;domain=T.semantic_hash(obligation))))
        digest=T.semantic_hash((plan.before,c,origins,definition))
        if digest in pool.invalid || get(definition,:domain,nothing) in pool.invalid
            permission=merge(permission,(;path="withdrawn",use=false))
        end
        push!(programs,(;definition...,digest))
        slot=length(programs)
        obstacles[end]=merge(obstacles[end],(;slot))
        for block in sort!(collect(keys(parts)))
            sites=parts[block]
            firstsite=first(sites)
            history=findlast(s->first(s.command)==first(c) && D.ink(s.frame,firstsite)==prior,d.samples)
            domain_last=isnothing(history) ? nothing :
                D.paint(get(d.samples[history].writes,firstsite,0),prior)
            reference=Int[get(table,k,prior) for k in sites]
            latest=Int[D.ink(lastafter,k) for k in sites]
            final=signed ? Int[get(endpoint,k,prior) for k in sites] : nothing
            body=(;problem,prior,value,offset,sites,role=get(role,block,Int[]),slot,
                permission...,cold,reference,latest,domain_last,final)
            binding=T.semantic_hash((digest,body))
            binding in pool.invalid || push!(rows,(;body...,binding))
        end
    end
    contrast=isempty(rows) ? (;masks=NamedTuple[],spent=0,complete=true) :
        placement_masks(d,c,origins,rows;ordered=true,basis=graph,programs,endpoint=gate)
    (;state="checked",origins,spent=COMMAND_BUDGET-budget[],obstacles,rows,programs,contrast.masks,
        mask_cost=contrast.spent,contrast.complete,consumer=placement_forecast(plan.before,c,signed,rows))
end

function place_predictions(plan,c,pool,predictions,recursive,forecast;recorded=nothing)
    (isnothing(pool) || c ∉ plan.proposal_inventory || !haskey(pool.tables,c) ||
        plan.protection.remaining<=1 || plan.mode=="no_discovery" ||
        plan.status=="withdrawn" || !any(s->s.command==c && !isempty(s.writes),pool.d.samples)) && return nothing
    k=pool.knowledge
    snap=(;pool.snapshot...,generation=k.dependencies.generation)
    event=ReadGapEvent(:before_use,plan.before,(;plan,c,pool,predictions,forecast,recursive))
    charge=@timed T.advance_search!(k,snap,event)
    isnothing(charge.value) && return nothing
    cost=isnothing(recorded) ? T.search_charge(charge,nothing,"placements") : recorded
    keys(cost)==(:elapsed_ns,:allocated,:compile_ns) && all(n->n isa Int && n>=0,cost) ||
        error("Invalid placement cost")
    (;version=11,control=false,charge.value...,cost)
end

function observed_placements(order,groups,event,prior,after,boundary)
    s=order.placements
    origins=[T.confirmation_group(groups,k) for k in order.reads[2:end]]
    origins==s.origins && s.version===11 && s.control===false && event ∉ order.reads &&
        placement_permitted(order.mode,s) ||
        error("Changed placement evidence")
    group=T.confirmation_group(groups,event)
    continuous=boundary=="continuous"
    related=!isnothing(group) && any(r->T.confirmation_group(groups,r)==group,order.reads)
    claimed=order.reads[2:end][findall(!isnothing,origins)]
    separation=continuous ? (related ? "overlap" :
        string(T.assess_source_independence(groups,event,claimed).status)) : nothing
    # Equality of the whole learned action is stricter than accuracy on
    # the current unclaimed members. Either a missing or an extra effect
    # refutes the action. An old covered site is never paid twice.
    effects=Dict{Tuple{Int,Int},Vector{Int}}()
    if continuous && !isempty(s.programs)
        for k in 1:length(prior)
            a,b=D.ink(prior,k),D.ink(last(after.frames),k)
            a==b || push!(get!(Vector{Int},effects,(a,b)),k)
        end
    end
    exact=map(s.programs) do q
        q.digest==T.semantic_hash((order.before,order.selected,origins,Base.structdiff(q,(;digest=nothing)))) ||
            error("Altered placement program")
        continuous || return nothing
        q.targets==get(effects,(q.prior,q.value),Int[]) &&
            (q.context.state!="reciprocal" || q.context.forward==get(effects,(q.value,q.prior),Int[]))
    end
    map(s.rows) do p
        q=s.programs[p.slot]
        p.problem==q.problem && p.binding==T.semantic_hash((q.digest,Base.structdiff(p,(;binding=nothing)))) ||
            error("Detached placement invocation")
        actual=continuous ? Int[D.ink(last(after.frames),k) for k in p.sites] : Int[]
        scalar(v)=isnothing(v) ? nothing : count(!=(v),actual)
        vector(v)=isnothing(v) ? nothing : count(i->v[i]!=actual[i],eachindex(actual))
        errors=if continuous
            (;predicted=scalar(p.value),original=vector(p.reference),unchanged=scalar(p.prior),
                latest=vector(p.latest),domain_last=scalar(p.domain_last),final=vector(p.final),cold=scalar(p.cold))
        end
        equal=exact[p.slot]
        status=p.path=="withdrawn" ? "withdrawn" : separation!="separate" || order.mode=="shadow" ?
            "unknown" : equal ? "supported" : "refuted"
        # The alternative effect is empty. Neither hypothesis is
        # credited when the actual effect matches neither entire set.
        alternative=continuous && (q.context.state=="distinguish" || hasproperty(q.context,:timing)) ?
            !haskey(effects,(q.prior,q.value)) : nothing
        (;p.binding,group,actual,errors,separation,equal,status,alternative)
    end
end

function allowed_placements(order,measured,live,invalid,book)
    rows=order.placements.rows
    denied=Set{String}()
    s=order.placements
    length(rows)==length(measured.placements) || error("Incomplete placement judgment")
    live &= order.seal ∉ invalid && isdisjoint(s.origins,invalid)
    for (p,r) in zip(rows,measured.placements)
        law=s.programs[p.slot]
        old=order.mode=="no_retention" ? nothing : get(book.stats,placement_key(p.problem),nothing)
        live && p.binding==r.binding && p.previous==application_stamp(old) &&
            isdisjoint((p.problem,p.binding,p.ancestor,r.group,law.digest,get(law,:domain,nothing)),invalid) &&
            (!p.use || s.consumer.seal ∉ invalid) &&
            (isnothing(old) || live_placement(old,invalid)) || push!(denied,p.problem)
    end
    [p.problem in denied ? merge(r,(;status="withdrawn")) : r for (p,r) in zip(rows,measured.placements)]
end

# Each authorization owns one complete action. A later promotion consumes the
# earlier authorization, never just its event ID. Keep the original observation
# separate so losing a grant cannot erase a counterexample or change its score.
function register_placement!(index,order,paid,p,r,law,siblings)
    r.status=="supported" && r.equal===true && r.separation=="separate" &&
        !isnothing(r.group) && r.group ∉ order.placements.origins &&
        r.binding==p.binding && paid.event ∉ order.reads || error("Detached placement evidence")
    required=String[order.seal,p.problem,law.digest,paid.event,r.group]
    append!(required,order.reads)
    append!(required,filter(!isnothing,order.placements.origins))
    append!(required,(ref for ref in siblings if ref!=p.binding))
    hasproperty(law,:domain) && push!(required,law.domain)
    isnothing(p.ancestor) || push!(required,p.ancestor)
    p.use && push!(required,order.placements.consumer.seal)
    origin=(;kind=:placement_grant,source=order.seal,event=paid.event,p.problem,p.slot,r.group)
    !haskey(index.owners,p.binding) && p.binding ∉ index.invalid && isdisjoint(required,index.invalid) ||
        error("Repeated or withdrawn placement evidence")
    T.register_consumer!(index,p.binding,origin;reads=required)
    p.binding ∉ index.invalid || error("Unrooted placement evidence")
end

function update_placements!(updates,book,order,paid,event,index)
    hasproperty(order,:placements) || return
    seen=BitSet()
    siblings=Dict{Int,Vector{String}}()
    for p in order.placements.rows
        push!(get!(Vector{String},siblings,p.slot),p.binding)
    end
    for (p,r) in zip(order.placements.rows,paid.placements)
        (r.status=="withdrawn" || p.slot in seen) && continue
        push!(seen,p.slot)
        key=placement_key(p.problem)
        old=get(book.stats,key,nothing)
        p.previous==application_stamp(old) || error("Expired placement receipt")
        invalid=r.equal===false
        if r.status=="supported"
            p.path=="reuse" && !promote_replacement(order,p) && continue
        elseif r.status!="refuted" && !(invalid && !isnothing(old) && old.authorized)
            continue
        end
        law=order.placements.programs[p.slot]
        body=deepcopy(law.program.proof.body)
        test=placement_condition(law)
        rivals=!invalid && replacement_grant(order,law) ? copy(law.contrast.inputs) : Int[]
        item=(;event,p.problem,p.binding,p.offset,p.value,r.group,body,test,rivals,authorized=!invalid,
            retired=invalid ? (isnothing(old) ? p.binding : old.binding) : nothing,
            support=T.semantic_hash(order.reads))
        invalid || register_placement!(index,order,paid,p,r,law,siblings[p.slot])
        push!(updates,key=>item)
    end
end
