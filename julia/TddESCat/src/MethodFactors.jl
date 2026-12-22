# Factor the converter's ordering and the lower modifier on *one* task.
# A pending edit is comparison-only. Never feed these arms back into the
# output, the order learner or the ledger of installed edits.
const METHOD_FACTOR_VERSION=1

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

function factor_controls(menu,learned,generator,report,ledger,invalid;max_work=10000)
    rows=NamedTuple[]
    experiments=NamedTuple[]
    basis=response_digest(report.active)
    report.active.parent==generator.definition || error("Comparison generator changed")
    claim=get(report,:claim,nothing)
    if isnothing(claim)
        return (;basis,claim,observations=rows,experiments)
    end
    pending=parse_json(ledger["edit/"*claim])
    pending["basis"]==basis && pending["id"]==claim && pending["status"]=="comparison" &&
        !haskey(ledger,"installed/"*claim) && isdisjoint(pending["reads"],invalid) ||
        error("No pending comparison for this search")
    challenger=read_modifier(pending["next"])
    rows=modifier_inputs(menu,generator.definition;version=report.version)
    (;accepted,observations)=factor_eligibility(rows,pending,challenger,invalid)
    isempty(accepted) && return (;basis,claim,observations,experiments)
    search=learned.status==:generated ? learned : base_cover_search()
    for (task,entry) in zip(menu.problems,menu.methods)
        task.cohort in accepted || continue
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
        function run_arm(override)
            reads=Int[]
            measured=run_preservation(search,needs,strategies;max_work,generator,fold_reads=reads,
                modifier=challenger,order=override)
            return preservation_trace(measured,reads)
        end
        standard=run_arm(nothing)
        reordered=isnothing(order) ? nothing : run_arm(order)
        response_digest((;needs,strategies))==audit.problem || error("Comparison mutated an input")
        push!(experiments,(;cohort,audit.problem,method=audit.definition,modifier=challenger.definition,
            order=isnothing(order) ? nothing : order.definition,standard,reordered))
        delete!(accepted,cohort)
    end
    isempty(accepted) || error("Unmeasured modifier comparison")
    return (;basis,claim,observations,experiments)
end

function method_factors(menu,learned,generator,report,ledger,invalid;kwargs...)
    trial=@timed factor_controls(menu,learned,generator,report,ledger,invalid;kwargs...)
    return (;version=METHOD_FACTOR_VERSION,trial.value...,
        price=(elapsed_ns=compression_ns(trial),allocated=trial.bytes))
end
