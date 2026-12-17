# Read a paid, observable distinction: did the component at this exact
# pointer change in any frame of the ordered response? This is an experiment,
# never evidence that the command caused the change or permission to repeat it.
joint_method_state() = Dict{Tuple,NamedTuple}()
joint_method_epoch() = (cases=NamedTuple[],program=nothing,selection=nothing,holdout=NamedTuple[],
    release=nothing,failures=NamedTuple[],blocked=nothing)
joint_method_phase(e) = isnothing(e.program) ? :induction : isnothing(e.selection) ? :selection :
    isnothing(e.release) ? :holdout : :ordinary

function joint_method_inputs(site,previous)
    site.kind==:object && isempty(site.alternatives) || return nothing
    c=site.component
    !isnothing(c) && c.origin .+ c.relative == site.point && all(coord,site.point) ||
        error("Joint reader lost the original pointer")
    return (;relative=c.relative,cells=c.cells,pigment=Int(c.pigment),template=c.template,
        previous,point=site.point)
end

function joint_method_answer(trace)
    isnothing(trace) && return nothing
    trace.selected.kind==:object && isempty(trace.selected.alternatives) || return nothing
    phases=trace.phases
    !isempty(phases) && all(i->phases[i].phase==i-1 &&
        phases[i].component in (:changed,:held),eachindex(phases)) || return nothing
    return any(p->p.component==:changed,phases)
end

# A repair is a pair with genuinely opposite labels and different complete
# commands in the same projected menu. Greedy witnesses give a lower bound
# only. Unchosen and overlapping observations still constrain the program.
function joint_method_repairs(cases)
    witnesses=NamedTuple[]
    occupied=Set{String}()
    pending=(NamedTuple[],NamedTuple[])
    for row in cases
        isdisjoint(row.groups,occupied) || continue
        rivals=pending[2-Int(row.answer)]
        i=findfirst(r->r.inputs.point!=row.inputs.point && isdisjoint(r.groups,row.groups) &&
            isdisjoint(r.groups,occupied),rivals)
        if isnothing(i)
            push!(pending[1+Int(row.answer)],row)
            continue
        end
        prior=rivals[i]
        split=dynamic_state_partition([1,2],Int[],k->(prior,row)[k].answer,nothing;complete_domain=true)
        push!(witnesses,(left=prior.event,right=row.event,distinction=only(split.splits).formula))
        length(witnesses)==2 && break
        union!(occupied,prior.groups,row.groups)
    end
    return witnesses
end

# Keep the event/point join fixed; only the projection of its typed inputs
# can change. Derive just the next violated equality, not all pairs of rows.
joint_method_key(inputs,fields)=Tuple(getproperty(inputs,k) for k in fields)
function joint_method_conflict(cases,fields)
    seen=Dict{Tuple,Int}()
    for (i,r) in pairs(cases)
        j=get!(seen,joint_method_key(r.inputs,fields),i)
        cases[j].answer==r.answer || return (j,i)
    end
    return nothing
end

function synthesize_joint_method(cases,failures=NamedTuple[])
    isempty(cases) && return (;status=:no_data)
    repairs=joint_method_repairs(cases)
    length(repairs)==2 || return (;status=:needs_independent_repair,repairs)
    columns=collect(keys(first(cases).inputs))
    # A failed generator's key becomes more expensive next time. Its
    # counterexample also becomes a mandatory constraint. New selection and
    # holdout receipts will be needed even when the new key reconstructs it.
    costs=[1+count(f->k in f.fields,failures) for k in columns]
    cuts=BitSet[]
    conflicts=NamedTuple[]
    work=DiscoveryWork(4096)
    local fields, deletion
    while true
        selected=minimum_read_cover(cuts,costs,work)
        isnothing(selected) && return (;status=:work_limit,conflicts)
        fields=columns[selected]
        pair=joint_method_conflict(cases,fields)
        if isnothing(pair)
            deletion=map(selected) do k
                i=findfirst(cut->k in cut && length(intersect(cut,selected))==1,cuts)
                isnothing(i) && error("Joint method lacks a deletion witness")
                (;field=columns[k],conflicts[i].left,conflicts[i].right)
            end
            break
        end
        a,b=cases[pair[1]],cases[pair[2]]
        cut=BitSet(i for (i,k) in pairs(columns) if getproperty(a.inputs,k)!=getproperty(b.inputs,k))
        push!(conflicts,(left=a.event,right=b.event,columns=columns[collect(cut)]))
        isempty(cut) && return (;status=:unseparated,conflicts)
        push!(cuts,cut)
    end
    # Each positive training key denotes a conjunction of equality atoms.
    # Work on a single Boolean tuple per branch. The source rows provide
    # every negative, and the compiled join admits no unseen key.
    bindings=NamedTuple[]
    table=Dict{Tuple,Bool}()
    for r in cases
        key=joint_method_key(r.inputs,fields)
        haskey(table,key) && continue
        table[key]=r.answer
        push!(bindings,(;key,r.answer))
    end
    language=[(name="equal",allowed=[(1,)])]
    positive=Tuple(1 for _ in fields)
    facts=Dict(r.event=>r.inputs for r in cases)
    negatives=[Tuple(Int(getproperty(facts[d.left],k)==getproperty(facts[d.right],k)) for k in fields)
        for d in deletion]
    branch=discover_branches([0,1],[positive],negatives,language;max_work=1024)
    branch.status==:solved || return (;status=branch.status,conflicts)
    query=only(only(branch.frontier).branches).query
    all(k->any(f->f.ports==(k,),query.facts),query.ports) ||
        error("Joint method branch dropped a necessary equality")
    all(r->table[joint_method_key(r.inputs,fields)]==r.answer,cases) ||
        error("Joint method cannot reconstruct an observed response")
    sources=[r.event for r in cases]
    reads=sort!(unique(String[v for r in cases for v in (r.before,r.event)]))
    generator=(;columns,costs,failures)
    material=(;version=1,generator,fields,deletion,bindings,query,repairs,sources,reads)
    definition=response_digest(material)
    return (;status=:generated,material,definition,work=work.used+branch.work,conflicts,table)
end

function joint_method_prediction(program,inputs)
    (isnothing(program) || isnothing(inputs)) && return nothing
    return get(program.table,joint_method_key(inputs,program.material.fields),nothing)
end

function joint_method_ancestors(cases)
    return Set(g for r in cases for g in r.groups)
end

function joint_method_reads(cases)
    return sort!(unique(String[v for r in cases for v in (r.before,r.event)]))
end

function joint_method_valid(e,index,groups)
    if !isnothing(e.release)
        owner=get(index.owners,e.release,nothing)
        (e.release in index.invalid || isnothing(owner) || owner.origin.definition!=e.program.definition) &&
            return false
    end
    return all(e.cases) do r
        r.before ∉ index.invalid && r.event ∉ index.invalid &&
            r.groups==(get(groups,r.before,nothing),get(groups,r.event,nothing))
    end
end

function withdraw_joint_method!(index,e,reason)
    if !isnothing(e.release)
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
        invalidate_dependents!(index,[e.release])
    end
    return (;reason,e.release,definition=isnothing(e.program) ? nothing : e.program.definition)
end

function joint_method_offer!(memory,agenda,groups,index,obs,view,before,ranked)
    isnothing(view) && return nothing
    6 in obs.available_actions && length(obs.available_actions)>1 && obs.action["id"]!=7 || return nothing
    menu=Tuple(sort(obs.available_actions))
    e=get(memory,menu,joint_method_epoch())
    withdrawal=if !joint_method_valid(e,index,groups)
        cause=withdraw_joint_method!(index,e,:lost_ancestor)
        memory[menu]=e=joint_method_epoch()
        cause
    end
    previous=action_key(obs.action)
    context=relation_context(obs)
    phase=joint_method_phase(e)
    # Only the authorized experimental reader may supply an offer. Before
    # qualification a paid command is chosen entirely by the other services.
    offer=nothing
    inspected=0
    if phase==:ordinary && before ∉ index.invalid
        changed=nothing
        held=nothing
        for candidate in ranked
            action=candidate.action
            action["id"]==6 || continue
            site=click_binding_site(view,action_key(action)[2:3])
            inputs=joint_method_inputs(site,previous)
            inspected+=1
            expected=joint_method_prediction(e.program,inputs)
            isnothing(expected) && continue
            if expected
                !isnothing(changed) && continue
                observed_failure(agenda,context,action_key(action),agenda.previous) && continue
                changed=(;action,site)
            elseif isnothing(held)
                held=(;action,site)
            end
            (isnothing(changed) || isnothing(held)) && continue
            if changed.site.component.root==held.site.component.root
                held=nothing
                continue
            end
            obligation=(;before,context,scope=e.release,definition=e.program.definition,
                expected=true,binding=changed.site,alternative=held,window=:ordered_receipt)
            reads=joint_method_reads(e.cases)
            offer=(action=changed.action,intent=:test_joint_role_method,tests=NamedTuple[],reads,obligation)
            break
        end
    end
    return (;menu,previous,context,before,phase,e,view,offer,withdrawal,inspected)
end

function freeze_joint_method(trial,arbitration,action)
    (;menu,previous,context,before,phase,e,view,offer,withdrawal,inspected)=trial
    action==arbitration.choice.action || error("Joint method changed after arbitration")
    site=action["id"]==6 ? click_binding_site(view,action_key(action)[2:3]) : nothing
    inputs=isnothing(site) ? nothing : joint_method_inputs(site,previous)
    expected=joint_method_prediction(e.program,inputs)
    definition=isnothing(e.program) ? nothing : e.program.definition
    # The menu-only reader sees both labels in every generated program.
    # Order and memoization cannot turn this tie into a determinate answer.
    function unanimous(rows)
        first_value=nothing
        for row in rows
            isnothing(first_value) || row.answer==first_value || return nothing
            first_value=row.answer
        end
        return first_value
    end
    compare=if !isnothing(inputs) && !isnothing(e.program)
        (;original=unanimous(e.cases),order=unanimous(Iterators.reverse(e.cases)),
            reuse=unanimous(e.program.material.bindings),generated=expected)
    end
    influence=if !isnothing(offer)
        proposal=only(p for p in arbitration.candidates if p.source==:relation && p.reason=="test_joint_role_method")
        proposal.action==offer.action && !proposal.control || error("Joint experiment acquired control")
        other=arbitration.without_joint_method
        participating=proposal.question in arbitration.served
        (;proposal.question,proposal.action,participating,primary=proposal.question==arbitration.choice.question,
            without=other.action,without_question=other.question,changed=other.action!=action)
    end
    return (;version=1,menu,previous,context,before,phase,action,site,expected,definition,e.release,
        compare,influence,withdrawal,inspected)
end

function settle_joint_method!(memory,frozen,event,trace,groups,index)
    (;menu,previous,before,phase,action,site,expected,definition)=frozen
    ref=event["event_id"]
    before==event["before_ref"] && event["action"]==action ||
        error("Joint method settled against another public receipt")
    result(status;extra...)=(;status,event=ref,definition,phase,extra...)
    isnothing(site) && return result(:not_dispatched)
    isnothing(trace) && return result(:unread)
    trace.event==ref && trace.before==before && trace.selected==site &&
        site.point==action_key(action)[2:3] || error("Joint method lost its original component")
    actual=joint_method_answer(trace)
    isnothing(actual) && return result(:unread)
    e=get(memory,menu,joint_method_epoch())
    joint_method_phase(e)==phase && frozen.release==e.release &&
        (isnothing(e.program) ? isnothing(definition) : e.program.definition==definition) ||
        error("Joint method changed across dispatch")
    inputs=joint_method_inputs(site,previous)
    expected===joint_method_prediction(e.program,inputs) || error("Joint method prediction changed")
    mark_cognitive_write!(:joint_methods)
    if !joint_method_valid(e,index,groups) || before in index.invalid || ref in index.invalid
        withdrawal=withdraw_joint_method!(index,e,:lost_ancestor)
        memory[menu]=joint_method_epoch()
        return result(:withdrawn;actual,withdrawal)
    end
    ancestors=(get(groups,before,nothing),get(groups,ref,nothing))
    failed=!isnothing(expected) && expected!=actual
    withdrawal=failed ? withdraw_joint_method!(index,e,:refuted) : nothing
    if nothing in ancestors
        failed && (memory[menu]=joint_method_epoch())
        return result(:missing_origin;actual,withdrawal)
    end
    row=(;event=ref,before,groups=ancestors,inputs,answer=actual,comparison=frozen.compare)
    separate=isdisjoint(ancestors,joint_method_ancestors(e.cases))
    if failed
        revision=(;definition,event=ref,fields=e.program.material.fields)
        e=merge(joint_method_epoch(),(cases=e.cases,failures=[e.failures;revision]))
    end
    if isnothing(e.program)
        !isnothing(e.blocked) && return result(:unseparated;actual)
        push!(e.cases,row)
        built=synthesize_joint_method(e.cases,e.failures)
        if built.status==:generated
            e=merge(e,(program=built,))
        elseif built.status==:unseparated
            e=merge(e,(blocked=last(built.conflicts),))
        end
        memory[menu]=e
        generation=Base.structdiff(built,(;table=nothing))
        return result(failed ? :refuted : built.status;actual,separate,withdrawal,generation)
    end
    isnothing(expected) && return result(:new_key;actual)
    separate || return result(:shared_ancestor;actual)
    if phase==:selection
        push!(e.cases,row)
        memory[menu]=merge(e,(selection=ref,))
        return result(:selected;actual)
    elseif phase==:holdout
        push!(e.cases,row)
        push!(e.holdout,row)
        i=findfirst(r->r.answer!=actual && r.inputs.point!=inputs.point,e.holdout)
        isnothing(i) && return result(:needs_opposite_holdout;actual)
        witness=(e.holdout[i].event,ref)
        reads=joint_method_reads(e.cases)
        origin=(;kind=:joint_role_method,definition,e.selection,witness)
        release="joint-role/"*response_digest((;menu,origin,reads))
        checked=joint_method_validation(e.holdout)
        checked.new_solution && !checked.lost || error("No independent improvement on the joint reader")
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
        register_consumer!(index,release,origin;reads)
        memory[menu]=merge(e,(;release))
        return result(:certified;actual,release,witness,reads,checked...)
    end
    return result(:supported;actual)
end


# The four answers were frozen before the labels. A positive and negative
# claim must also transport jointly to those original receipt answers.
function joint_method_validation(holdout)
    correct(r)=r.comparison.generated===r.answer
    old(r)=any(k->getproperty(r.comparison,k)===r.answer,(:original,:order,:reuse))
    lost=any(r->old(r) && !correct(r),holdout)
    changed=any(r->!old(r) && correct(r) && r.answer,holdout)
    held=any(r->!old(r) && correct(r) && !r.answer,holdout)
    return (;new_solution=changed && held && all(correct,holdout),lost)
end

function joint_method_service(contract,trace)
    obligation=last(contract.subject)
    actual=joint_method_answer(trace)
    isnothing(actual) && return (:pending,:joint_role_unread)
    trace.before==contract.before_ref==obligation.before && trace.selected==obligation.binding &&
        trace.selected.point==action_key(contract.action)[2:3] ||
        error("Joint question changed its bound public site")
    return (:resolved,actual==obligation.expected ? :joint_role_supported : :joint_role_refuted)
end
