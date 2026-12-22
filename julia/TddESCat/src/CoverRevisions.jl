# A deletion is a change to a pure solve. Readers of multiplicity and
# provenance remain attached to their original rows.
const ROW_READINGS=((false,false),(false,true),(true,false),(true,true))

function cover_reader(kind=:all;threshold=1)
    kind in (:all,:any,:count,:weighted) && strict_integer(threshold) && threshold>0 ||
        throw(ArgumentError("Invalid row consumer"))
    return (;kind,threshold)
end

function observe_rows(reader,values)
    reader.kind==:all && return all(values)
    reader.kind==:any && return any(values)
    reader.kind==:count && return count(identity,values)
    # Independent nonzero weights are observable, including duplicate rows.
    reader.kind==:weighted && return Tuple(values)
    throw(ArgumentError("Unregistered row observation"))
end

function changed_readings(reader)
    return [i for (i,(k,d)) in pairs(ROW_READINGS)
        if observe_rows(reader,(k,d))!=observe_rows(reader,(k,))]
end

# Construct exact reachability for a pair of positive threshold predicates.
# To make k true while d stays false we can spend at most t-1 inside d.
function feasible_readings(kept,dropped,t)
    k,d=length(kept),length(dropped)
    common=length(intersect(kept,dropped))
    return (true,d>=t && d-common+min(t-1,common)>=t,
            k>=t && k-common+min(t-1,common)>=t,k>=t && d>=t)
end

# The oracle is used on training examples only. Never supply an answer
# matrix, polarity, or reduced problem to the synthesizer.
function deletion_observation(kept,dropped,reader)
    universe=collect(union(kept,dropped))
    length(universe)<=10 || return nothing
    for bits in 0:(1<<length(universe))-1
        selected=[j for (i,j) in pairs(universe) if isodd(bits>>(i-1))]
        k,d=(count(in(r),selected)>=reader.threshold for r in (kept,dropped))
        observe_rows(reader,(k,d))==observe_rows(reader,(k,)) ||
            return (;accepted=false,counterexample=selected)
    end
    return (;accepted=true,counterexample=nothing)
end

function deletion_trials(roots;max_pairs=2048)
    trials=NamedTuple[]
    seen=Set{Tuple}()
    work=0
    for root in roots
        rows=BitSet.(root.rows)
        for (i,k) in pairs(rows), (j,d) in pairs(rows)
            i==j && continue
            work>=max_pairs && return (;status=:work_limit,trials,work)
            work+=1
            feasible=feasible_readings(k,d,root.reader.threshold)
            key=(root.id,root.reader,feasible)
            key in seen && continue
            obs=deletion_observation(k,d,root.reader)
            isnothing(obs) && continue
            push!(seen,key)
            push!(trials,(;root.id,root.reader,keep=i,drop=j,feasible,obs...))
        end
    end
    return (;status=:observed,trials,work)
end

# For a repeated nonempty obligation the quotient has two reachable truth
# values. Try erasing one copy, then the final copy. The latter has a
# concrete counterexample, the empty selection. No fabricated row is added.
function repetition_trials(roots)
    trials=NamedTuple[]
    for root in roots
        rows=root.rows
        root.reader==cover_reader() && length(rows)>=2 && allequal(rows) && !isempty(first(rows)) ||
            throw(ArgumentError("Expected one repeated universal obligation"))
        for (keep,drop) in ((1,2),(nothing,1))
            feasible=fill(false,4)
            counterexample=nothing
            # Representatives of the two exact classes of selections.
            for selected in (Int[],[first(first(rows))])
                k=isnothing(keep) || !isdisjoint(rows[keep],selected)
                d=!isdisjoint(rows[drop],selected)
                feasible[1+2*k+d]=true
                if observe_rows(root.reader,(k,d))!=observe_rows(root.reader,(k,))
                    counterexample=selected
                end
            end
            push!(trials,(;root.id,root.reader,keep,drop,feasible=Tuple(feasible),
                accepted=isnothing(counterexample),counterexample))
        end
    end
    return (;status=:observed,trials,work=length(trials))
end

function revision_trials(roots)
    return all(r->allequal(r.rows),roots) ? repetition_trials(roots) : deletion_trials(roots)
end

# Anti-unify occurrence references over the whole edit, reusing one
# variable whenever two ports have the same image in every derivation.
function deletion_interface(successes)
    isempty(successes) && return nothing
    function shape(r)
        k=(r.id,r.keep)
        d=(r.id,r.drop)
        return ((k,d),(k,),(k,),(k,d),(k,d))
    end
    instances=shape.(successes)
    variables=Dict{Tuple,Int}()
    function slot(j,k)
        values=Tuple(r[j][k] for r in instances)
        return get!(variables,values,length(variables)+1)
    end
    terms=ntuple(j->ntuple(k->slot(j,k),length(first(instances)[j])),5)
    length(variables)==2 || return nothing
    return (;before=terms[1],interface=terms[2],after=terms[3],restore=terms[4],check=terms[5],distinct=true)
end

function deletion_definition(samples)
    positive=filter(r->r.accepted,samples)
    negative=filter(r->!r.accepted,samples)
    independent=intersect(unique(r.id for r in positive),unique(r.id for r in negative))
    length(independent)>=2 || return (;status=:insufficient_roots)
    attributes=[[v ? disproven : proven for v in r.feasible] for r in samples]
    labels=[r.accepted ? proven : disproven for r in samples]
    proof=inverse_extent(attributes,labels)
    interface=deletion_interface(positive)
    isnothing(interface) && return (;status=:binding_conflict)
    # Every alternative must be tested against the whole consumer, including
    # unobserved truth assignments, before it can be executed on another row.
    isempty(proof.alternatives) && return (;status=:missing_reader,proof)
    choices=[a for a in proof.alternatives if all(r->changed_readings(r.reader)==a.selected,samples)]
    isempty(choices) && return (;status=:incomplete_condition,proof)
    condition=Tuple(first(choices).selected)
    # Erasing the last row never witnesses directional containment. Restrict
    # such a rule to equal rows, even when the truth table generalizes.
    body=any(r->isnothing(r.keep),negative) ? (;version=2,interface,condition,scope=:equal_rows) :
        (;version=1,interface,condition)
    return (;status=:generated,body,definition=response_digest(body),proof,roots=sort!(independent))
end

# A fixed rule cannot explain an observed change of answer on identical
# row readings. Try indexing the required tests by differences in the
# consumer truth table, retaining the counterexamples to the old program.
function revise_deletion_method(samples)
    initial=deletion_definition(samples)
    initial.status==:missing_reader || return initial
    groups=Dict{Tuple,Vector{NamedTuple}}()
    for r in samples
        push!(get!(Vector{NamedTuple},groups,Tuple(changed_readings(r.reader))),r)
    end
    programs=[deletion_definition(groups[key]) for key in sort!(collect(keys(groups)))]
    length(programs)>=2 && all(p->p.status==:generated,programs) ||
        return (;status=:missing_reader,initial)
    # Infer which projection of the reader determines the required checks.
    # Do not memorize consumer names or a table of answers per problem.
    pairs=zip(sort!(collect(keys(groups))),programs)
    all(key==p.body.condition for (key,p) in pairs) || return (;status=:missing_reader,initial)
    interface=deletion_interface(filter(r->r.accepted,samples))
    all(p->p.body.interface==interface,programs) || return (;status=:binding_conflict)
    body=(;version=1,interface,operation=:reader_difference)
    return (;status=:generated,body,definition=response_digest(body),initial,programs)
end

function emit_deletion_rule(method,reader)
    method.status==:generated || return nothing
    b=method.body
    response_digest(b)==method.definition || return nothing
    need=Tuple(changed_readings(reader))
    condition=if get(b,:operation,nothing)==:reader_difference
        need
    else
        get(b,:condition,nothing)
    end
    repeated=b.version===2 && get(b,:scope,nothing)===:equal_rows && reader==cover_reader()
    condition==need && (b.version===1 || repeated) || return nothing
    b.interface==(before=(1,2),interface=(1,),after=(1,),restore=(1,2),check=(1,2),distinct=true) ||
        return nothing
    return repeated ? (;version=2,reader,condition,method=method.definition,scope=:equal_rows) :
        (;version=1,reader,condition,method=method.definition)
end

valid_deletion_scope(rule)=(rule.version===1 && !hasproperty(rule,:scope)) ||
    (rule.version===2 && get(rule,:scope,nothing)===:equal_rows && rule.reader==cover_reader())

function apply_deletion_rule(rule,rows)
    valid_deletion_scope(rule) && rule.condition==Tuple(changed_readings(rule.reader)) ||
        throw(ArgumentError("Changed deletion scope"))
    # Repeated positive columns already have a unique representative.
    # Avoid allocating a set, sorting and hashing every occurrence only
    # to rediscover the first one. The recovery entry remains per source.
    if rule.version===2 && !isempty(rows) && !isempty(first(rows)) &&
            all(j->strict_integer(j) && j>0,first(rows)) && allequal(rows)
        return (;kept=[firstindex(rows)],recovery=ones(Int,length(rows)),unsatisfied=Int[])
    end
    sets=BitSet.(rows)
    t=rule.reader.threshold
    unsatisfied=findall(s->length(s)<t,sets)
    # Independent weights make both multiplicity and position observable.
    # Even a permutation of a full, undeleted set can move a contribution
    # to the wrong source. Do not run a clause ordering for this consumer.
    if rule.reader.kind==:weighted
        kept=collect(eachindex(rows))
        return (;kept,recovery=copy(kept),unsatisfied)
    end
    order=sortperm(sets;lt=guard_clause_less)
    if rule.version===2
        kept=unique(i->sets[i],order)
        positions=Dict(sets[i]=>k for (k,i) in pairs(kept))
        return (;kept,recovery=[positions[s] for s in sets],unsatisfied)
    end
    keep=trues(length(rows))
    for j in reverse(order)
        for i in order
            i!=j && keep[i] || continue
            reachable=feasible_readings(sets[i],sets[j],t)
            any(q->reachable[q],rule.condition) && continue
            keep[j]=false
            break
        end
    end
    kept=filter(i->keep[i],order)
    recovery=map(eachindex(rows)) do j
        i=findfirst(i->i==j || !any(q->feasible_readings(sets[i],sets[j],t)[q],rule.condition),kept)
        isnothing(i) && error("No live original witness after reduction")
        return i
    end
    return (;kept,recovery,unsatisfied)
end

# Task knowledge and generator changes are orthogonal. No cache, selected
# column, or checker result is transferred between these executions.
function compare_cover_revision(knowledge,method,needs,strategies;max_work=10000,parent=cover_generator())
    knowledge.status==:generated || return (;status=:missing_knowledge)
    rule=emit_deletion_rule(method,cover_reader())
    isnothing(rule) && return (;status=:missing_rule)
    function arm(updated,program)
        has_edit=!isnothing(program)
        producer=updated ? knowledge : base_cover_search()
        generator=has_edit ? revise_generator(parent,program) : parent
        isnothing(generator) && throw(ArgumentError("Redundant or narrowing generator edit"))
        measured=run_preservation(producer,needs,strategies;generator,max_work)
        p=measured.proof
        return (;updated,has_edit,producer.definition,p.status,p.paths,p.work,p.executions,p.execution,
            p.solution,measured.elapsed_ns)
    end
    arms=[arm(updated,program) for (updated,program) in
          ((false,nothing),(true,nothing),(false,rule),(true,rule))]
    removed=arm(false,nothing)
    comparable=all(a->a.status==:verified,arms)
    original=preservation_problem(needs,strategies)
    intact=comparable && all(a->a.solution.cover==original.cover,arms)
    no_leak=removed.paths==arms[1].paths && removed.execution.generator==arms[1].execution.generator &&
        removed.solution==arms[1].solution
    return (;status=!no_leak ? :leak : !comparable ? :inconclusive : intact ? :equivalent : :regression,
        arms,removed)
end
