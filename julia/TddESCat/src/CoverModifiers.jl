# A modifier emits a concrete edit to a future lower solver, never an ARC
# action. The bounded language contains endpoint projections, erasure and
# direct return of a sole surviving argument. Which edit is admissible is
# learned against the entire observed answer, including the private source.
const COVER_MODIFIER_VERSION=1

function cover_modifier(steps=())
    body=(;version=COVER_MODIFIER_VERSION,steps=Tuple(steps))
    return (;body,definition=response_digest(body))
end

function checked_modifier(program)
    steps=program.body.steps
    steps in ((),(:first,),(:only,),(:first,:only)) &&
        program==cover_modifier(steps) || throw(ArgumentError("Unproved modifier body"))
    return steps
end

# In the one-row domain a least selected column covers the row and has
# exactly that row as its private witness. Keeping another representative
# can silently change a deterministic choice. Reject unsorted and aliased
# inputs rather than deriving a position from an arbitrary iteration order.
function specialize_cover(program,rows)
    steps=checked_modifier(program)
    isempty(steps) && return nothing
    length(rows)==1 || return nothing
    arguments=first(rows)
    isempty(arguments) && return nothing
    issorted(arguments) && allunique(arguments) && first(arguments)>0 || return nothing
    width=length(arguments)
    emit=false
    for op in steps
        if op==:first
            width>1 || return nothing
            width=1
        else
            width==1 || return nothing
            emit=true
        end
    end
    return (;modifier=program.definition,original=length(arguments),retained=first(arguments),emit)
end

function modified_cover_solve!(memo,losses,sources,plan,program)
    isnothing(program) && return checked_cover_solve!(memo,losses,sources,plan.solver,plan.rule)
    length(losses)==length(sources) || throw(DimensionMismatch("Missing source for specialized cover"))
    start=time_ns()
    edit=specialize_cover(program,losses)
    isnothing(edit) && return checked_cover_solve!(memo,losses,sources,plan.solver,plan.rule)
    reduced=time_ns()
    lowered=[[edit.retained]]
    # Always execute the actual parent on a projection. A direct return
    # requires a second proof over the residual input, even after adoption.
    inner=CoverSolves()
    selected=edit.emit ? [edit.retained] :
        checked_cover_solve!(inner,lowered,sources,plan.solver,plan.rule).selected
    solved=time_ns()
    selected==[first(only(losses))] || error("Specialization changed the selected witness")
    answer=recovered_cover(losses,sources,selected)
    finished=time_ns()
    push!(memo.receipts,(;mode=:modified,edit,answer,inner=inner.receipts,
        reduction_ns=Int(reduced-start),solve_ns=Int(solved-reduced),restore_check_ns=Int(finished-solved)))
    return answer
end

# Extract only actual, nonempty calls. Reused results, interrupted paths
# without a call and an absent method are not extra training examples.
# Access the small dependency slice directly on a live Julia menu and on
# the subsequently committed wire format. Never copy the comparison arms.
modifier_field(r::NamedTuple,k)=getproperty(r,k)
modifier_field(r,k)=r[String(k)]
modifier_execution(r::NamedTuple)=get(r,:execution,nothing)
modifier_execution(r)=get(r,"execution",nothing)

function modifier_inputs(menu,parent)
    rows=NamedTuple[]
    problems=modifier_field(menu,:problems)
    methods=modifier_field(menu,:methods)
    length(problems)==length(methods) || error("Unpaired modifier inputs")
    for (problem,method) in zip(problems,methods)
        cohort=modifier_field(problem,:cohort)
        cohort==modifier_field(method,:cohort) || error("Unmatched modifier target")
        execution=modifier_execution(modifier_field(method,:audit))
        isnothing(execution) && continue
        modifier_field(modifier_field(execution,:generator),:definition)==parent || error("Wrong modifier parent")
        strategies=modifier_field(problem,:strategies)
        length(strategies)==1 || continue
        strategy=only(strategies)
        groups=unique([modifier_field(strategy,:prior_group),modifier_field(strategy,:group)])
        nothing in groups && continue
        before=modifier_field(strategy,:before)
        for (i,call) in pairs(modifier_field(execution,:calls))
            result=modifier_field(call,:answer)
            modifier_field(result,:status) in ("covered",:covered) || continue
            requirements=modifier_field(result,:requirements)
            length(requirements)==1 || continue
            requirement=only(requirements)
            source=modifier_field(requirement,:source)
            columns=Int[modifier_field(requirement,:columns)...]
            modifier_field(strategy,:event)==source && !isempty(columns) && issorted(columns) &&
                allunique(columns) && first(columns)>0 || error("Unbound modifier input")
            task=(;cohort,call=i,before,source,groups=sort!(String[groups...]),columns)
            push!(rows,(;task...,id=response_digest(task),answer=response_digest(result)))
        end
    end
    return rows
end

function residual_columns(program,row)
    isempty(program.body.steps) && return row.columns
    edit=specialize_cover(program,[row.columns])
    return isnothing(edit) || edit.emit ? Int[] : [edit.retained]
end

# The three interventions on a plural input are distinct even when they
# all preserve satisfiability. Do not use the held-out choice for fitting.
function modifier_trials(program,row)
    columns=residual_columns(program,row)
    isempty(columns) && return NamedTuple[]
    operations=length(columns)==1 ? (:erase,:only) : (:erase,:first,:last)
    return map(collect(operations)) do operation
        retained=operation==:erase ? Int[] : [operation==:last ? last(columns) : first(columns)]
        result=if isempty(retained)
            minimal_distinction_cover([retained];sources=[row.source])
        else
            selection=operation==:only ? retained : minimal_distinction_cover([retained]).selected
            recovered_cover([row.columns],[row.source],selection)
        end
        answer=response_digest(result)
        (;operation,retained,answer,accepted=answer==row.answer)
    end
end

# Intersect the successful rewrites of independent calls. An example can
# supply at most one vote, regardless of the number of paths mentioning it.
function fit_modifier(program,inputs,blocked)
    checked_modifier(program)
    pools=Dict{Symbol,Vector{NamedTuple}}()
    work=0
    for row in inputs
        isdisjoint(blocked,row.groups) || continue
        trials=modifier_trials(program,row)
        work+=length(trials)
        positives=filter(t->t.accepted,trials)
        length(positives)==1 && length(trials)>1 || continue
        op=only(positives).operation
        pool=get!(Vector{NamedTuple},pools,op)
        sample=(;row,trials)
        for other in pool
            isdisjoint(other.row.groups,row.groups) || continue
            next=cover_modifier((program.body.steps...,op))
            checked_modifier(next)
            return (;status=:generated,roots=[other,sample],next,work)
        end
        push!(pool,sample)
    end
    return (;status=isempty(pools) ? :no_extension : :insufficient_roots,work)
end

function modifier_arm(generator,program,row)
    memo=CoverSolves()
    plan=(;generator.body.solver,rule=get(generator.body,:rule,nothing))
    cost=@timed modified_cover_solve!(memo,[row.columns],[row.source],plan,program)
    receipt=only(memo.receipts)
    edit=get(receipt,:edit,nothing)
    supplied=isnothing(edit) ? length(row.columns) : edit.emit ? 0 : 1
    return (;modifier=program.definition,edit,supplied,solves=Int(supplied>0),
        answer=response_digest(cost.value),elapsed_ns=compression_ns(cost),allocated=cost.bytes)
end

function compare_modifiers(generator,program,challenger,row)
    arms=[modifier_arm(generator,m,row) for m in (program,challenger,program)]
    old,new,restored=arms
    status=!all(a->a.answer==row.answer,arms) ? :regression :
        (old.supplied,old.solves)!=(restored.supplied,restored.solves) ? :failed_restoration :
        new.supplied<old.supplied && new.solves<=old.solves ? :reduced : :no_reduction
    return (;status,target=row,arms)
end
