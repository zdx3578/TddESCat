# Given two ordered pools, recover the first admissible pair, even when
# the oldest left item has no possible mate. Never union proof paths.
function first_disjoint_pair(left,right)
    (isempty(left) || isempty(right)) && return nothing
    # Common case: the first pair is independent, so avoid building an index.
    isdisjoint(first(left).used,first(right).used) && return (1,1)
    occupied=Dict{Any,BitSet}()
    for (j,row) in enumerate(right), group in row.used
        push!(get!(BitSet,occupied,group),j)
    end
    excluded=BitSet()
    for (i,row) in enumerate(left)
        empty!(excluded)
        for g in row.used
            haskey(occupied,g) && union!(excluded,occupied[g])
            length(excluded)==length(right) && break
        end
        length(excluded)==length(right) && continue
        j=1
        for k in excluded
            k==j || break
            j+=1
        end
        return (i,j)
    end
    return nothing
end

function check_pair(pair,left,right)
    isnothing(pair) && return true  # absence never issues an authorization
    i,j=pair
    return checkbounds(Bool,left,i) && checkbounds(Bool,right,j) &&
        isdisjoint(left[i].used,right[j].used)
end

function priority_checks(items)
    # No changes to the solver's queue. Pure diagnostics only.
    sortperm(items;by=r->(!r.integrity_gap,-r.blocking_ns,-r.repeated,r.last_checked))
end

const SCHEDULE_MEANING=CapabilityMeaning(:integer_bounds,:identity_evaluations,:count_shape,
    :covered_range,:ordinary_path,:checked_forecast,:physical_schedule)
const DELIVERY_MEANING=CapabilityMeaning(:integer_accounting,:identity_evaluations,:observed_count,
    :all_readers,:unsettled,:reconcile_recovery,:physical_settlement)
const SOURCE_PAIR_MEANING=CapabilityMeaning(:disjoint_sets,:proof_pair,:ordered_proofs,
    :first_pair,:no_authorization,:disjoint_witness,:independent_support)
const CHECK_ORDER_MEANING=CapabilityMeaning(:permutation,:check,:pending_checks,
    :all_checks,:no_order,:permutation,:diagnostic)
const PARTITION_MEANING=CapabilityMeaning(:equivalence,:row,:declared_rows,
    :all_rows,:no_reuse,:row_equality,:reuse_index)
const LEADERS_MEANING=CapabilityMeaning(:projection,:row,:declared_rows,
    :all_rows,:no_reuse,:inverse_projection,:pure_reuse)

function calculation_methods()
    catalog=compute_capabilities()
    register_capability!(catalog,:mixed_identity_schedule,:identity_schedule,(:shape,:prior,:required),
        mixed_identity_schedule,verify_identity_schedule;kind=:improvement_method,meaning=SCHEDULE_MEANING)
    register_capability!(catalog,:check_count_delivery,:identity_settlement,(:physical,:observed),
        count_delivery,verify_count_delivery;meaning=DELIVERY_MEANING)
    register_capability!(catalog,:pair_by_independent_groups,:source_pair,(:left,:right),
        first_disjoint_pair,check_pair;meaning=SOURCE_PAIR_MEANING)
    register_capability!(catalog,:order_pending_checks,:check_order,(:pending,),priority_checks,
        (v,rows)->isperm(v) && length(v)==length(rows);meaning=CHECK_ORDER_MEANING)
    register_capability!(catalog,:refine_projection,:partition,(:rows,:prior),
        (rows,prior)->discover_projection!(DeclarationProjectionMemory(copy(prior),false),rows),
        (plan,rows,prior)->!isnothing(plan) && length(rows)==length(plan.slots) &&
            all(i->isequal(rows[i],rows[plan.leaders[plan.slots[i]]]),eachindex(rows));
        kind=:improvement_method,meaning=PARTITION_MEANING)
    register_capability!(catalog,:reuse_pure_rows,:leaders,(:partition,:rows),
        (part,rows)->rows[part.leaders],
        (v,part,rows)->all(i->isequal(rows[i],v[part.slots[i]]),eachindex(rows));meaning=LEADERS_MEANING)
    return catalog
end

# Catlab's cartesian normalization is a reference on frozen unary pure
# programs only. Preserve all output wires. Unsupported equations, mutable
# values, effects or missing witnesses do not cross this boundary.
function normalize_pure_calls(calls,readers;equations=(),effect=:pure)
    isempty(equations) && effect==:pure || return (;status=:unproved)
    C=Catlab.WiringDiagrams
    all(x->x isa Tuple{Symbol,Int,String},calls) || return (;status=:unproved)
    all(i->checkbounds(Bool,calls,i),readers) || return (;status=:unproved)
    graph=C.WiringDiagram([:sealed_input],fill(:answer,length(readers)))
    used=BitSet(readers)
    ids=Dict{Int,Int}()
    for i in used
        v=C.add_box!(graph,C.Box(calls[i],[:sealed_input],[:answer]))
        C.add_wire!(graph,(C.input_id(graph),1)=>(v,1))
        ids[i]=v
    end
    for (j,i) in enumerate(readers)
        C.add_wire!(graph,(ids[i],1)=>(C.output_id(graph),j))
    end
    C.normalize_cartesian!(graph)
    slots=zeros(Int,length(readers))
    leaders=C.box_ids(graph)
    for w in C.in_wires(graph,C.output_id(graph))
        n=w.target.port
        iszero(slots[n]) || error("Multiple answers for an output")
        slots[n]=only(findall(==(w.source.box),leaders))
    end
    programs=[C.box(graph,id).value for id in leaders]
    programs[slots]==calls[readers] || error("Reconstruction changed a reader or its order")
    return (;status=:verified,requested=length(calls),constructed=length(used),programs,slots)
end
