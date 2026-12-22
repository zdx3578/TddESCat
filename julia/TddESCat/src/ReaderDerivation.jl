# The input and output truth values of a fold may be renamed by one
# bijection. Infer the renaming, including arity zero, before transporting
# a previously discovered deletion guard. Never rename a row occurrence.
const READER_DERIVATION_VERSION=1

function fold_transport(source,destination)
    source.threshold===destination.threshold===1 &&
        source.kind in (:all,:any) && destination.kind in (:all,:any) || return nothing
    for flip in (false,true)
        rename(x)=xor(x,flip)
        valid=true
        for args in ((),(false,),(true,),ROW_READINGS...)
            if rename(observe_rows(source,args))!=observe_rows(destination,map(rename,args))
                valid=false
                break
            end
        end
        valid && return (;flip,indices=ntuple(i->flip ? 5-i : i,4))
    end
    return nothing
end

# A training root must supply both the preserving edit and an actual
# counterexample. The same failed edit cannot certify two independent roots.
function fold_demonstrations(samples,reader,condition)
    success=Set{String}()
    failure=Set{String}()
    for t in samples
        t.reader==reader && t.accepted==isnothing(t.counterexample) &&
            t.accepted==!any(i->t.feasible[i],condition) || return false
        if t.accepted
            !isnothing(t.keep) && t.keep!=t.drop && t.feasible==(true,false,false,true) ||
                return false
            push!(success,t.id)
        else
            isnothing(t.keep) || return false
            v=observe_rows(reader,())
            t.feasible==(!v,!v,v,v) && isempty(t.counterexample)==v || return false
            push!(failure,t.id)
        end
    end
    return length(success)>=2 && failure==success && length(samples)==2*length(success)
end

# Only the immutable parent already used to make these trials is passed
# here. reader_trials (or its raw comparator) checks the full parent digest.
function derive_reader(parent,trials)
    # The same language is available to the unassisted comparator. It
    # has to solve for an initial condition on this material, then it too
    # can try to transport that condition rather than fit another rule.
    inherited=parent.body.solver==:learned
    anchor=cover_reader()
    seed=filter(t->t.reader==anchor,trials)
    if inherited
        rule=parent.body.rule
        rule.reader==anchor && valid_deletion_scope(rule) || return nothing
        cost=0
    else
        parent.body.solver==:original || return nothing
        result=deletion_definition(seed)
        result.status==:generated || return nothing
        rule=emit_deletion_rule(result,anchor)
        isnothing(rule) && return nothing
        cost=result.proof.work
    end
    rows=filter(t->t.accepted,seed)
    isempty(rows) && return nothing
    interface=deletion_interface(rows)
    isnothing(interface) && return nothing
    condition=rule.condition
    condition==Tuple(changed_readings(anchor)) || return nothing
    source=rule.version===2 ? (;version=2,interface,condition,scope=:equal_rows) :
        (;version=1,interface,condition)
    response_digest(source)==rule.method || return nothing
    steps=NamedTuple[]
    rules=NamedTuple[]
    accounted=0
    for target in (anchor,cover_reader(:any))
        samples=target==anchor ? seed : filter(t->t.reader==target,trials)
        accounted+=length(samples)
        transform=fold_transport(anchor,target)
        isnothing(transform) && return nothing
        moved=Tuple(sort!([transform.indices[i] for i in condition]))
        moved==Tuple(changed_readings(target)) && fold_demonstrations(samples,target,moved) ||
            return nothing
        body=(;version=2,interface,condition=moved,scope=:equal_rows)
        method=body===source ? rule.method : response_digest(body)
        push!(rules,(;kind=target.kind,condition=moved,method))
        push!(steps,(;target.kind,transform.flip,transform.indices,method,examples=length(samples)))
    end
    accounted==length(trials) || return nothing
    body=(;version=COVER_READER_VERSION,operation=:equal_row_fold,parent=parent.definition,rules)
    program=(;body,definition=response_digest(body))
    derivation=(;version=READER_DERIVATION_VERSION,source=rule.method,inherited,
        inversions=Int(!inherited),work=cost,steps)
    return (;program,derivation)
end
