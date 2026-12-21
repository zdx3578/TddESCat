include("CoverRevisions.jl")

# The callable surface is closed. A revision may change a typed production,
# never provide Julia code, an external checker, or a public side effect.
function cover_generator(;columns=:ascending,rows=:ascending,comparisons=(:equal,:different),
                         quantifiers=(:any,:all),recoveries=(:strategy,:requirement),
                         solver=:original,rule=nothing)
    body=(;version=1,columns,rows,comparisons=Tuple(comparisons),quantifiers=Tuple(quantifiers),
        recoveries=Tuple(recoveries),solver)
    isnothing(rule) || (body=merge(body,(;rule)))
    return (;body,definition=response_digest(body))
end

function compile_cover_generator(generator,method,order,reverse_order)
    g=generator.body
    response_digest(g)==generator.definition || throw(ArgumentError("Changed generator definition"))
    g.version===1 && g.columns in (:ascending,:descending) && g.rows in (:ascending,:descending) &&
        g.solver in (:original,:shared_minima,:learned) || throw(ArgumentError("Unknown generator operation"))
    rule=get(g,:rule,nothing)
    (g.solver==:learned)==!isnothing(rule) || throw(ArgumentError("Missing or unused row program"))
    if !isnothing(rule)
        rule.reader==cover_reader() && rule.condition==Tuple(changed_readings(rule.reader)) &&
            valid_deletion_scope(rule) || throw(ArgumentError("Incompatible deletion proof"))
    end
    for (used,legal) in ((g.comparisons,(:different,:equal)),(g.quantifiers,(:all,:any)),
                         (g.recoveries,(:strategy,:requirement)))
        !isempty(used) && allunique(used) && issubset(used,legal) ||
            throw(ArgumentError("Invalid typed production"))
    end
    all(p->p.outer==:all && p.inner==:any && p.op in (:equal,:different),method.programs) ||
        throw(ArgumentError("Incompatible cover consumer"))
    programs=[p for op in g.comparisons for p in method.programs if p.op==op]
    folds=ordered_productions(order,"quantifier",reverse_order ? reverse(g.quantifiers) : g.quantifiers)
    recoveries=ordered_productions(order,"recovery",g.recoveries)
    return (;programs,folds,recoveries,g.columns,g.rows,g.solver,rule)
end

function common_generator_ports(inputs,direction;collection=false)
    paths=reduce(intersect,integer_ports.(inputs;collection))
    return direction==:descending ? reverse(paths) : paths
end

# A solve belongs to a fixed ordered column domain within one invocation.
# Only the selection is shared. Even a hit must recover from these raw rows.
mutable struct CoverSolves
    answers::Dict{Tuple,Vector{Int}}
    receipts::Vector{NamedTuple}
end
CoverSolves()=CoverSolves(Dict(),NamedTuple[])

function recovered_cover(rows,sources,selected)
    requirements=[(;source,columns=collect(row)) for (row,source) in zip(rows,sources)]
    all(row->!isdisjoint(row,selected),rows) || error("Lost an original cover obligation")
    deletion=NamedTuple[]
    for column in selected
        private=findfirst(r->column in r && count(in(r),selected)==1,rows)
        isnothing(private) && error("Redundant restored column")
        push!(deletion,(;column,source=sources[private]))
    end
    return (;status=:covered,selected=copy(selected),requirements,deletion,unresolved=eltype(sources)[])
end

function checked_cover_solve!(memo,losses,sources,solver,rule=nothing)
    length(losses)==length(sources) || throw(DimensionMismatch("Missing original source"))
    start=time_ns()
    solver in (:original,:shared_minima,:learned) || throw(ArgumentError("Invalid selector version"))
    if solver==:original || isempty(losses) || any(isempty,losses)
        answer=minimal_distinction_cover(losses;sources)
        push!(memo.receipts,(;mode=:original,rows=length(losses),answer,elapsed_ns=Int(time_ns()-start)))
        return answer
    end
    rows=BitSet.(losses)
    all(r->first(r)>0,rows) || throw(ArgumentError("Nonpositive cover column"))
    if solver==:learned
        rule.reader==cover_reader() || throw(ArgumentError("Expected universal unit cover"))
        reduction=apply_deletion_rule(rule,rows)
        minima=rows[reduction.kept]
        recovery=reduction.recovery
    else
        minima=minimal_guard_clauses(rows)
        recovery=Int[findfirst(m->issubset(m,r),minima) for r in rows]
    end
    key=(DISTINCTION_COVER_VERSION,Tuple(Tuple(row) for row in minima))
    hit=haskey(memo.answers,key)
    reduced=time_ns()
    selected=get!(memo.answers,key) do
        minimal_distinction_cover(minima).selected
    end
    solved=time_ns()
    result=recovered_cover(rows,sources,selected)
    # Recompute the deterministic choice independently on the uncompressed
    # problem. No memo can change ordering, tie breaks, or private witnesses.
    reference=Int[]
    for row in sort(unique(collect.(rows));by=r->(length(r),Tuple(r)))
        isdisjoint(row,reference) && push!(reference,first(row))
    end
    for j in sort(reference;rev=true)
        all(r->any(k->k!=j && k in r,reference),rows) && filter!(!=(j),reference)
    end
    sort!(reference)==selected || error("Selection differs from the frozen solver")
    finished=time_ns()
    push!(memo.receipts,(;mode=solver,hit,minima=collect.(minima),recovery,answer=result,
        reduction_ns=Int(reduced-start),solve_ns=Int(solved-reduced),restore_check_ns=Int(finished-solved)))
    return result
end

function cover_execution(memo,generator,interrupted)
    calls=memo.receipts
    hits=count(r->get(r,:hit,false),calls)
    direct=count(r->r.mode==:modified && r.edit.emit,calls)
    return (;version=1,generator,calls,hits,solves=length(calls)-hits-direct,interrupted)
end

include("CoverModifiers.jl")
