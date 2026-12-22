# Factor the converter's ordering and the lower modifier on *one* task.
# A pending edit is comparison-only. Never feed these arms back into the
# output, the order learner or the ledger of installed edits.
const METHOD_FACTOR_VERSION=2

function factor_eligibility(rows,pending,challenger,invalid)
    accepted=Set{String}()
    observations=NamedTuple[]
    for row in rows
        reason=if !isdisjoint(modifier_reads(row),invalid)
            :withdrawn
        elseif !isdisjoint(row.groups,pending["groups"])
            :dependent
        elseif (last(challenger.body.steps)==:unresolved)!=isempty(row.columns) ||
               isnothing(specialize_cover(challenger,[row.columns]))
            :not_applicable
        elseif row.cohort in accepted
            :shared_problem
        else
            push!(accepted,row.cohort)
            :eligible
        end
        push!(observations,(;row.id,reason))
    end
    return (;accepted,observations)
end

# Selection is by eligible argument and confirmed independence, before
# consulting an answer, a previous timing or the proposed saving. Different
# proofs can pay for the same physical (modifier, task) invocation only once.
function modifier_opportunities(rows,pending,active,invalid)
    candidates=NamedTuple[]
    claim=first(pending)["id"]
    target=challenger=nothing
    owners=Dict{Tuple{String,String},String}()
    for edit in pending
        code=read_modifier(edit["next"])
        !isempty(code.body.steps) && code.body.version===active.program.body.version &&
            Base.front(code.body.steps)==active.program.body.steps || error("Changed modifier base")
        observed=factor_eligibility(rows,edit,code,invalid)
        calls=NamedTuple[]
        for (row,decision) in zip(rows,observed.observations)
            reason=decision.reason
            owner=nothing
            if reason==:eligible
                owner=get!(owners,(code.definition,row.cohort),edit["id"])
                if owner!=edit["id"]
                    reason=:same_execution
                elseif isnothing(target)
                    claim=owner
                    target=row
                    challenger=code
                end
            end
            push!(calls,(;row.id,row.cohort,reason,owner))
        end
        push!(candidates,(;claim=edit["id"],sequence=edit["sequence"],modifier=code.definition,calls))
    end
    return (;claim,candidates,target,challenger)
end

function factor_work(menu,generator,report,ledger,invalid,version)
    basis=response_digest(report.active)
    report.active.parent==generator.definition || error("Comparison generator changed")
    claim=get(report,:claim,nothing)
    jobs=Dict{String,Vector{NamedTuple}}()
    if version===2
        candidates=get(report,:candidates,NamedTuple[])
        isnothing(claim)==isempty(candidates) || error("Missing modifier opportunities")
        isempty(candidates) || any(c->c.claim==claim,candidates) || error("No primary challenger")
        for candidate in candidates
            pending=parse_json(ledger["edit/"*candidate.claim])
            pending["basis"]==basis && pending["id"]==candidate.claim && pending["status"]=="comparison" &&
                !haskey(ledger,"installed/"*candidate.claim) && isdisjoint(pending["reads"],invalid) ||
                error("Ineligible pending modifier")
            code=read_modifier(pending["next"])
            code.definition==candidate.modifier || error("Changed challenger")
            for call in candidate.calls
                call.reason==:eligible || continue
                call.owner==candidate.claim || error("Wrong comparison owner")
                task=get!(Vector{NamedTuple},jobs,call.cohort)
                any(p->p.definition==code.definition,task) && error("Duplicate modifier payment")
                push!(task,code)
            end
        end
        return (;basis,claim,observations=response_digest(candidates),jobs)
    end
    version===1 || error("Unknown modifier comparison")
    isnothing(claim) && return (;basis,claim,observations=NamedTuple[],jobs)
    pending=parse_json(ledger["edit/"*claim])
    pending["basis"]==basis && pending["id"]==claim && pending["status"]=="comparison" &&
        !haskey(ledger,"installed/"*claim) && isdisjoint(pending["reads"],invalid) ||
        error("No pending comparison for this search")
    challenger=read_modifier(pending["next"])
    rows=modifier_inputs(menu,generator.definition;version=report.version)
    (;accepted,observations)=factor_eligibility(rows,pending,challenger,invalid)
    for id in accepted
        jobs[id]=NamedTuple[challenger]
    end
    return (;basis,claim,observations,jobs)
end

function factor_controls(menu,learned,generator,report,ledger,invalid;max_work=10000,version=1)
    (;basis,claim,observations,jobs)=factor_work(menu,generator,report,ledger,invalid,version)
    experiments=NamedTuple[]
    isempty(jobs) && return (;basis,claim,observations,experiments)
    search=learned.status==:generated ? learned : base_cover_search()
    for (task,entry) in zip(menu.problems,menu.methods)
        haskey(jobs,task.cohort) || continue
        audit=entry.audit
        (;cohort,needs,strategies)=task
        entry.cohort==cohort && response_digest((;needs,strategies))==audit.problem &&
            audit.definition==search.definition && audit.execution.generator==generator ||
            error("Comparison lost a frozen input")
        order=audit.primary==:learned_order ? audit.rewrite.order : nothing
        hasproperty(audit,:order_reference)==!isnothing(order) ||
            error("Missing the original-order measurement")
        # The two parent cells are precisely the primary and, when present,
        # its original-order control. Each challenger gets an empty memo.
        function run_arm(challenger,override)
            reads=Int[]
            measured=run_preservation(search,needs,strategies;max_work,generator,fold_reads=reads,
                modifier=challenger,order=override)
            return preservation_trace(measured,reads)
        end
        for challenger in pop!(jobs,cohort)
            standard=run_arm(challenger,nothing)
            reordered=isnothing(order) ? nothing : run_arm(challenger,order)
            response_digest((;needs,strategies))==audit.problem || error("Comparison mutated an input")
            push!(experiments,(;cohort,audit.problem,method=audit.definition,modifier=challenger.definition,
                order=isnothing(order) ? nothing : order.definition,standard,reordered))
        end
    end
    isempty(jobs) || error("Unmeasured modifier comparison")
    return (;basis,claim,observations,experiments)
end

function method_factors(menu,learned,generator,report,ledger,invalid;version=1,kwargs...)
    trial=@timed factor_controls(menu,learned,generator,report,ledger,invalid;version,kwargs...)
    return (;version,trial.value...,
        price=(elapsed_ns=compression_ns(trial),allocated=trial.bytes))
end
