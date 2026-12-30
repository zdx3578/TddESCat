# One read-only consumer, one terminal answer per member group. Candidate
# families can agree on the very same supporting row. They are not votes.
const APPLICATION="experiment-search/application/"
application_key(problem,c)=APPLICATION*T.semantic_hash((problem,c))

function image_program(kind,input,body)
    (;kind,input,body)
end

function applications(spec,trial,operands,cold)
    choices=NamedTuple[]
    function add(kind,key,proof)
        isempty(proof.eligible) && return
        isnothing(proof.body) && return
        program=image_program(kind,key,proof.body)
        push!(choices,(;program,value=proof.local_value,support=proof.eligible))
    end
    for item in spec.ordered.trace
        add("relation",item.depth,item.proof)
    end
    for cls in spec.inputs
        add("factor",first(cls.sites),cls.proof)
    end
    if !isnothing(trial) && !isempty(operands.eligible) && cold.status=="agreed"
        program=image_program("expression",0,trial.program)
        push!(choices,(;program,value=trial.value,support=operands.eligible))
    end
    choices
end

function apply_definition(d,c,ports,q,data,program)
    (;indices,answers)=q
    n=length(indices)
    (;kind,input,body)=program
    if kind=="expression"
        issubset(body.sites,ports) || return :missing
        result=execute_recipe(d,c,indices,body)
        result.fitted==answers || return :conflict
        slots=Int[searchsortedfirst(ports,k) for k in body.sites]
        hits=Int[i for i in 1:n if all(j->data.columns[j][i]==data.current[j],slots)]
        value=result.value
    else
        # Rebind a previous body to the *current* query. It is allowed
        # to abstain on previously unseen training keys. Any disagreement
        # inside its own image invalidates it, even on an older row.
        if kind=="product"
            observed=parameter_keys(ports,data,answers,input)
            isnothing(observed) && return :missing
            (;keys,target)=observed
        elseif kind=="factor"
            j=searchsortedfirst(ports,input)
            j<=length(ports) && ports[j]==input || return :missing
            keys=Vector{Int}[[v] for v in data.columns[j]]
            target=Int[data.current[j]]
        elseif kind=="relation"
            0<input<=n || return :missing
            shape=derive_order(Native.CHANNEL[],n+1)
            keys=Vector{Int}[]
            cursor=collect(1:n+1)
            for _ in 1:input
                for j in eachindex(cursor)
                    iszero(cursor[j]) || (cursor[j]=shape.input[cursor[j]])
                end
                push!(keys,Int[iszero(j) ? -1 : answers[j] for j in cursor])
            end
            cols=keys
            target=Int[last(col) for col in cols]
            keys=Vector{Int}[[col[i] for col in cols] for i in 1:n]
        else
            error("Missing finite implementation")
        end
        execute=T.finite_table(body.domain,body.values)
        value=execute(target)
        for (i,key) in enumerate(keys)
            learned=execute(key)
            (isnothing(learned) || learned==answers[i]) || return :conflict
        end
        isnothing(value) && return :outside
        hits=findall(==(target),keys)
    end
    support=Int[j for j in hits if d.samples[indices[j]].command==c]
    isempty(support) && return :unsupported
    all(j->answers[j]==value,support) || error("Rebound definition changed its image")
    (;program,value,support)
end

function estimate(p)
    # Scalar reads and stored table entries break ties only between programs
    # that return the same answer. Never convert them into measured time.
    q=p.program
    q.kind=="expression" && return (length(q.body.sites),length(q.body.ops))
    arity=q.kind=="product" ? length(q.input) : q.kind=="relation" ? q.input : 1
    (arity,length(q.body.domain))
end
# One inactive fibre need not invalidate another. Keep dormant permissions
# in the same problem/command slot. A conflict in the observed graph
# retires a permission even if today's input falls outside its domain.
application_stamp(old)=isnothing(old) ? nothing : T.semantic_hash(old)

function live_application(item,invalid)
    item.binding ∉ invalid && item.event ∉ invalid &&
        all(g->g.binding ∉ invalid && g.event ∉ invalid && isdisjoint(g.ancestors,invalid),item.grants)
end

# Retain a one-key test only for a future use. A competing test never
# displaces an ordinary permission or an unambiguous cold answer.
# If two tested alternatives still disagree, withhold the prediction.
function eligible_grants(granted,candidates)
    regular=filter(r->!hasproperty(r.grant,:experiment),granted)
    isempty(regular) || return regular
    if !isempty(candidates) && allequal(r.value for r in candidates)
        return regular
    end
    granted
end

function select_application(granted,options)
    candidates=eligible_grants(granted,options)
    available=isempty(candidates) ? options : candidates
    isempty(available) && return nothing
    allequal(r.value for r in available) ? first(available).value : nothing
end

function forecast_definition(pool,c,ports,q,p,spec,witness,operands,data,mode,products,basis=nothing)
    (;d,book,invalid)=pool
    old=mode=="no_retention" ? nothing : get(book.stats,application_key(p.problem,c),nothing)
    probes=NamedTuple[]
    ready=NamedTuple[]
    restricted=false
    if !isnothing(old)
        n=old.checked
        n<length(p.sources) && old.event in p.sources[n+1:end] &&
            old.support==T.semantic_hash((p.sources[1:n],q.answers[1:n])) ||
            error("Detached finite permission")
        restricted=!live_application(old,invalid)
        for grant in old.grants
            grant.event in p.sources || error("Detached finite ancestor")
            r=restricted ? :withdrawn : apply_definition(d,c,ports,q,data,grant.program)
            state=r isa Symbol ? string(r) : "usable"
            value=r isa Symbol ? nothing : r.value
            if state=="usable" && hasproperty(grant,:experiment)
                state=!isnothing(basis) && (basis.status!="reconstructed" || any(isnothing,p.origins)) ?
                    "unverified" : guard_status(grant.guard,ports,data,q.answers)
            end
            push!(probes,(;grant.binding,state,value))
            state=="usable" && push!(ready,(;r...,grant))
        end
    end
    candidates=applications(spec,witness,operands,q.cold)
    if !isnothing(products)
        isempty(candidates) || error("Unnecessary finite product")
        for x in products.alternatives
            program=image_program("product",x.inputs,x.proof.body)
            push!(candidates,(;program,value=x.proof.value,support=x.proof.eligible))
        end
    end
    values=sort!(unique(Int[r.value for r in candidates]))
    cold=length(values)==1 ? only(values) : nothing
    families=NamedTuple[]
    for kind in ("relation","factor","expression","product")
        rs=[r for r in candidates if r.program.kind==kind]
        image=sort!(unique(Int[r.value for r in rs]))
        rows=sort!(unique(Int[j for r in rs for j in r.support]))
        alternatives=filter(r->r.program.kind!=kind,candidates)
        without=sort!(unique(Int[r.value for r in alternatives]))
        retained=select_application(filter(r->r.program.kind!=kind,ready),alternatives)
        push!(families,(;kind,image,rows,without,retained))
    end
    shared=intersect(families[1].rows,families[2].rows)
    ready=eligible_grants(ready,candidates)
    answer=select_application(ready,candidates)
    grant=chosen=nothing
    if !isnothing(answer) && !restricted
        if isempty(ready)
            selected=candidates[argmin(estimate.(candidates))]
            chosen=apply_definition(d,c,ports,q,data,selected.program)
            chosen==selected || error("Substitution changed the selected definition")
        else
            selected=ready[argmin(estimate.(ready))]
            grant=selected.grant
            chosen=Base.structdiff(selected,(;grant=nothing))
        end
    end
    path=if restricted
        "withdrawn"
    elseif !isnothing(grant)
        "reuse"
    elseif !isnothing(chosen)
        isnothing(old) || !old.authorized ? "new" : "reproof"
    elseif !isempty(ready) || length(values)>1
        "split"
    elseif any(t->!isnothing(t.proof.local_value),spec.ordered.trace) ||
            any(t->!isnothing(t.proof.local_value),spec.inputs) || !isnothing(p.trial)
        "unsupported"
    else
        "unanswered"
    end
    use=if !isnothing(chosen)
        (;chosen...,identity=T.semantic_hash(chosen.program),
          sources=String[p.sources[i] for i in chosen.support])
    end
    ancestors=isnothing(grant) ? String[] : String[grant.ancestors;grant.binding]
    # Recurrence on the identical command is observable even without a
    # usable or confirmed answer. Keep it distinct from a grant.
    revisit=isnothing(old) ? nothing : old.event
    experiment=isnothing(grant) ? nothing : get(grant,:experiment,nothing)
    guard=isnothing(experiment) ? nothing : grant.guard
    (;path,previous=application_stamp(old),revisit,probes,cold,use,values,families,experiment,guard,
        shared,ancestors,canonical=operands,control=false)
end

function measured_application(p,actual,separation,mode)
    selected=p.application.use
    status=isnothing(selected) ? "unanswered" : "unknown"
    misses=missing_cold=withdrawn=nothing
    if !isempty(actual)
        cold=p.application.cold
        missing_cold=isnothing(cold) ? nothing : count(!=(cold),actual)
        if !isnothing(selected)
            misses=count(!=(selected.value),actual)
            if separation=="separate" && mode!="shadow"
                status=iszero(misses) ? "supported" : "refuted"
                status=="refuted" && (withdrawn=p.binding)
            end
        end
    end
    (;status,separation,misses,cold=missing_cold,withdrawn)
end

# A later user may consume the outcome of an already signed experiment.
# A post-outcome survivor never becomes the first answer for this receipt.
# Outside the observed image no permission can be created here.
function tested_grant(p,r,event)
    a=p.application
    if !isnothing(r.scope) && r.scope.verdict=="supported"
        experiment="scope"
        selected=r.scope.survivor
        term=p.scope.programs[selected]
    elseif isnothing(a.use) && !isnothing(r.challenge) && r.challenge.verdict=="supported"
        experiment="challenge"
        selected=r.challenge.survivor
        term=p.challenge.programs[selected]
    else
        return nothing
    end
    program=term.program
    value=only(program.body.values)
    program.body.restricted && length(program.body.domain)==1 && !isempty(term.support) &&
        !isnothing(r.group) && r.group ∉ p.origins && !isempty(r.actual) && all(==(value),r.actual) ||
        error("Detached single-key test")
    # Never rescue a wrong first answer by pointing at another survivor.
    !isnothing(a.use) && a.use.value!=value && return nothing
    if !isnothing(a.experiment)
        return (;event,p.binding,a.ancestors,a.use.program,a.experiment,a.guard)
    end
    (isnothing(p.domains) || p.domains.status!="checked") && return nothing
    guard=p.domains.guards[selected]
    (;event,p.binding,ancestors=String[],program,experiment,guard)
end

function next_grant(p,r,event)
    a=p.application
    if r.application.status=="supported"
        g=(;event,p.binding,a.ancestors,a.use.program)
        return isnothing(a.experiment) ? g : (;g...,a.experiment,a.guard)
    end
    tested_grant(p,r,event)
end

function update_applications!(updates,book,order,paid,event)
    hasproperty(order,:recursive) || return
    for (p,r) in zip(order.recursive.rows,paid.recursive)
        a=p.application
        m=r.application
        key=application_key(p.problem,order.selected)
        old=get(book.stats,key,nothing)
        application_stamp(old)==a.previous || error("Expired finite receipt")
        m.status=="withdrawn" && continue
        confirmed=m.status in ("supported","refuted")
        # A concrete contradiction is enough to suspend a program. Even
        # an overlapping receipt can falsify its table, but it can never
        # validate a substitute or count as an independent correction.
        retired=String[t.binding for t in a.probes if t.state=="conflict" ||
                       (!isnothing(t.value) && any(!=(t.value),r.actual))]
        acquired=next_grant(p,r,event)
        grants=NamedTuple[]
        if !isnothing(old)
            for g in old.grants
                g.binding in retired && continue
                !isnothing(acquired) && (g.binding in acquired.ancestors || g.program==acquired.program) && continue
                push!(grants,g)
            end
        end
        isnothing(acquired) || push!(grants,acquired)
        request=order.recursive.requests[p.index]
        retain_transport!(updates,book,p,r,request,event,order.selected)
        status=confirmed ? m.status : !isnothing(acquired) ? "tested" : isempty(retired) ? "observed" : "restricted"
        authorized=confirmed || !isnothing(acquired) || (!isnothing(old) && old.authorized)
        item=(;event,p.binding,status,retired,grants,authorized,checked=length(p.sources),
              support=T.semantic_hash((p.sources,request.answers)))
        push!(updates,key=>item)
    end
end
