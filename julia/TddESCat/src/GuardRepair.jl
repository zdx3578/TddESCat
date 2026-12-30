abstract type MotionPredicate end

struct ComponentColor <: MotionPredicate
    at::Pixel
    offsets::Vector{Pixel}
    pigment::UInt8
end

struct RelativeComponentColor <: MotionPredicate
    offset::Pixel
    offsets::Vector{Pixel}
    pigment::UInt8
end

struct DestinationColor <: MotionPredicate
    pigment::UInt8
end

struct TransientColor <: MotionPredicate
    pigment::UInt8
end

struct RecentAction <: MotionPredicate
    id::Int
end

struct HistorySuffix <: MotionPredicate
    actions::Vector{Int}
end

predicate_record(p::ComponentColor) = Dict("kind"=>"component_color", "position"=>p.at,
    "offsets"=>p.offsets, "color"=>Int(p.pigment))
predicate_record(p::RelativeComponentColor) = Dict("kind"=>"relative_component_color", "offset"=>p.offset,
    "offsets"=>p.offsets, "color"=>Int(p.pigment))
predicate_record(p::DestinationColor) = Dict("kind"=>"destination_entry_color", "color"=>Int(p.pigment))
predicate_record(p::TransientColor) = Dict("kind"=>"previous_response_transient_color", "color"=>Int(p.pigment))
predicate_record(p::RecentAction) = Dict("kind"=>"previous_public_action", "id"=>p.id)
predicate_record(p::HistorySuffix) = Dict("kind"=>"public_action_suffix", "actions"=>p.actions)
predicate_key(p) = JSON.json(predicate_record(p))

# Private to one fit or one frozen batch of fits. Cache the canonical bytes
# used in ordering and proofs, never a row's verdict, eligibility or evidence.
mutable struct GuardKeys
    encoded::IdDict{MotionPredicate,String}
    shapes::IdDict{MotionShape,ComponentColor}
    absolute::Dict{Tuple{Pixel,UInt8,Vector{Pixel}},ComponentColor}
    relative::Dict{Tuple{Pixel,UInt8,Vector{Pixel}},RelativeComponentColor}
    histories::Dict{Vector{Int},HistorySuffix}
    requests::Int
end
GuardKeys()=GuardKeys(IdDict(),IdDict(),Dict(),Dict(),Dict(),0)

function (keys::GuardKeys)(p::MotionPredicate)
    keys.requests+=1
    return get!(() -> predicate_key(p),keys.encoded,p)
end

function component_predicate!(keys,shape)
    get!(keys.shapes,shape) do
        at,color,offsets=anchor(shape),first(shape)[3],position_offsets(shape)
        get!(() -> ComponentColor(at,offsets,color),keys.absolute,(at,color,offsets))
    end
end

position_offsets(shape) = [(x, y) for (x, y, _) in shape_template(shape)]

# Bound only inside one ranking of an immutable public frame. Keep the original
# component order for owner lookups, even when the candidate view sorts groups.
const GuardPartition = ScopedReuse{Nothing,@NamedTuple{groups::Vector{Vector{ColorCell}},owner::Matrix{Int}}}
guard_partition(frame,parts) = parts
function guard_partition(frame,parts::GuardPartition)
    frame===parts.binding || error("Guard component scope crossed a frame boundary")
    return reuse_value!(() -> color_components(frame),parts,nothing)
end

function component_color_at(frame,partition,at,offsets,pigment)
    x, y = at
    checkbounds(Bool, frame, y + 1, x + 1) || return unknown_truth
    parts = guard_partition(frame,partition)
    shape = parts.groups[parts.owner[y + 1, x + 1]]
    # Compare the ordered offsets once. The old position_offsets(shape)
    # materialized two vectors even when only the first cell differed.
    length(shape) == length(offsets) && anchor(shape) == at || return unknown_truth
    for ((sx,sy,_),offset) in zip(shape,offsets)
        (sx-x,sy-y) == offset || return unknown_truth
    end
    return frame[y + 1, x + 1] == pigment ? proven : disproven
end

function evaluate_predicate(p::ComponentColor, frame, binding, delta, history, parts=color_components(frame))
    return component_color_at(frame,parts,p.at,p.offsets,p.pigment)
end

function evaluate_predicate(p::RelativeComponentColor, frame, binding, delta, history, parts=color_components(frame))
    isnothing(binding) && return unknown_truth
    return component_color_at(frame,parts,binding.anchor .+ p.offset,p.offsets,p.pigment)
end

evaluate_predicate(p::MotionPredicate, frame, binding, delta, history, parts) =
    evaluate_predicate(p,frame,binding,delta,history)

evaluate_predicate(p::MotionPredicate,frame,binding,delta,history,parts,transients) =
    isnothing(parts) ? evaluate_predicate(p,frame,binding,delta,history) :
        evaluate_predicate(p,frame,binding,delta,history,parts)

evaluate_predicate(::TransientColor,frame,binding,delta,history) = unknown_truth

function evaluate_predicate(p::TransientColor,frame,binding,delta,history,parts,transients)
    (isnothing(transients) || !settled_commands(history,1)) && return unknown_truth
    return p.pigment in transients ? proven : disproven
end

function destination_entry(frame, binding, delta)
    isnothing(binding) && return nothing
    dx, dy = delta
    support = Set((x, y) for (x, y, _) in binding.support)
    target = Set((x + dx, y + dy) for (x, y) in support)
    all(point -> checkbounds(Bool, frame, point[2] + 1, point[1] + 1), target) || return nothing
    entering = setdiff(target, support)
    isempty(entering) && return nothing
    return Set(frame[y + 1, x + 1] for (x, y) in entering)
end

function evaluate_predicate(p::DestinationColor, frame, binding, delta, history)
    colors = destination_entry(frame, binding, delta)
    isnothing(colors) && return unknown_truth
    return colors == Set([p.pigment]) ? proven : disproven
end

function evaluate_predicate(p::RecentAction, frame, binding, delta, history)
    guard_command(p.id) && settled_commands(history,1) || return unknown_truth
    return last(history) == p.id ? proven : disproven
end

function evaluate_predicate(p::HistorySuffix, frame, binding, delta, history)
    n = length(p.actions)
    all(guard_command,p.actions) && settled_commands(history,n) || return unknown_truth
    return all(i->history[end-n+i]==p.actions[i],1:n) ? proven : disproven
end

function in_context(shape, binding, radius)
    isnothing(binding) && return false
    x0, y0 = binding.anchor
    xmax = maximum(first, binding.support)
    ymax = maximum(cell -> cell[2], binding.support)
    return all(cell -> x0 - radius <= cell[1] <= xmax + radius &&
        y0 - radius <= cell[2] <= ymax + radius, shape)
end

function predicate_pool(samples, template, delta; max_atoms=nothing, context_radii=(1, 2, 4),
                        allow_full_frame=true, history_lengths=(1,),bindings=nothing,relative_support=(),observed_deltas=nothing,
                        components=nothing,guard_keys=GuardKeys())
    predicates = Dict{String,MotionPredicate}()
    relative_trials = BitSet(relative_support)
    relative_witnesses = Dict{Tuple{Pixel,UInt8,Vector{Pixel}},Pixel}()
    function add!(predicate)
        key = guard_keys(predicate)
        haskey(predicates, key) && return true
        !isnothing(max_atoms) && length(predicates) >= max_atoms && return false
        predicates[key] = predicate
        return true
    end
    for (index,sample) in enumerate(samples)
        bound = isnothing(bindings) ? bind_motion(sample.before,template) : bindings[index]
        shift = isnothing(observed_deltas) ? delta : observed_deltas[index]
        colors = destination_entry(sample.before, bound, shift)
        if !isnothing(colors) && length(colors) == 1
            add!(DestinationColor(only(colors))) ||
                return (pool=collect(values(predicates)), complete=false)
        end
        for color in something(sample.previous_transients,())
            add!(TransientColor(color)) ||
                return (pool=collect(values(predicates)),complete=false)
        end
        for n in history_lengths
            settled_commands(sample.previous_actions,n) || continue
            suffix = sample.previous_actions[end - n + 1:end]
            add!(n==1 ? RecentAction(only(suffix)) : get!(() -> HistorySuffix(suffix),guard_keys.histories,suffix)) ||
                return (pool=collect(values(predicates)), complete=false)
        end
        parts=isnothing(components) ? color_components(sample.before) : components[index]
        for shape in parts.groups
            allow_full_frame || any(r -> in_context(shape, bound, r), context_radii) || continue
            atom=component_predicate!(guard_keys,shape)
            at,offsets,color=atom.at,atom.offsets,atom.pigment
            add!(atom) ||
                return (pool=collect(values(predicates)), complete=false)
            if index in relative_trials && !isnothing(bound) && at != bound.anchor
                offset = at .- bound.anchor
                first_role = get!(relative_witnesses,(offset,color,offsets),bound.anchor)
                if first_role != bound.anchor
                    add!(get!(() -> RelativeComponentColor(offset,offsets,color),guard_keys.relative,(offset,color,offsets))) ||
                        return (pool=collect(values(predicates)),complete=false)
                end
            end
        end
    end
    return (pool=collect(values(predicates)), complete=true)
end

function conjunction(atoms, frame, binding, delta, history; transients=nothing)
    uncertain = false
    for predicate in atoms
        value = evaluate_predicate(predicate,frame,binding,delta,history,nothing,transients)
        value == disproven && return disproven
        uncertain |= value == unknown_truth
    end
    return uncertain ? unknown_truth : proven
end

mutable struct GuardFrontier
    digest::String
    cursor::Int
    queue::Vector{BitSet}
    seen::Set{Tuple}
    solutions::Vector{BitSet}
    deferred::Vector{BitSet}
    local_frontiers::Dict{Int,GuardFrontier}
    literals::Vector{String}
    pruning::Vector{NamedTuple}
    parent::Union{Nothing,String}
end
GuardFrontier(digest,cursor,queue,seen,solutions,deferred,local_frontiers) =
    GuardFrontier(digest,cursor,queue,seen,solutions,deferred,local_frontiers,String[],NamedTuple[],nothing)
# Older cognitive snapshots have only the common-scope search queue.
GuardFrontier(digest,cursor,queue,seen,solutions,deferred) =
    GuardFrontier(digest,cursor,queue,seen,solutions,deferred,Dict{Int,GuardFrontier}())

struct GuardSearch
    atoms::Vector{MotionPredicate}
    support::Vector{String}
    excluded::Vector{String}
    unresolved::Vector{String}
    complete::Bool
    feasible::Bool
    visited::Int
    frontier::Union{Nothing,GuardFrontier}
    local_support::Dict{String,Vector{String}}
    origins::Vector{NamedTuple}
end
GuardSearch(atoms,support,excluded,unresolved,complete,feasible,visited,frontier,local_support) =
    GuardSearch(atoms,support,excluded,unresolved,complete,feasible,visited,frontier,local_support,NamedTuple[])
GuardSearch(atoms,support,excluded,unresolved,complete,feasible,visited,frontier) =
    GuardSearch(atoms,support,excluded,unresolved,complete,feasible,visited,frontier,Dict())
GuardSearch(atoms,support,excluded,unresolved,complete,feasible,visited) =
    GuardSearch(atoms,support,excluded,unresolved,complete,feasible,visited,nothing)

"""Conjunctions that fit the same evidence but retain independent future predictions."""
struct CompetingGuards <: MotionPredicate
    alternatives::Vector{Vector{MotionPredicate}}
end
# A heterogeneous abstract predicate vector has many possible return types.
# Serialize its actual inhabitants without asking inference for every alternative.
predicate_records(terms) = Any[predicate_record(p) for p in terms]
predicate_record(p::CompetingGuards) = Dict("kind"=>"competing_guards",
    "alternatives"=>[predicate_records(terms) for terms in p.alternatives])
guard_leaves(p::MotionPredicate) = (p,)
guard_leaves(p::CompetingGuards) = (a for terms in p.alternatives for term in terms for a in guard_leaves(term))
guard_alternatives(terms) = length(terms)==1 && only(terms) isa CompetingGuards ?
    only(terms).alternatives : [terms]

function pack_guards(sets,guard_keys=predicate_key)
    unique!(s->Tuple(guard_keys.(s)),sets)
    return length(sets)==1 ? only(sets) : MotionPredicate[CompetingGuards(sets)]
end

guard_identity(terms,guard_keys=predicate_key) = content_hash(JSON.json(sort!(guard_keys.(terms))))

function guard_witnesses(guard, terms)
    isempty(guard.local_support) && return guard.support
    return union(guard.support, get(guard.local_support, guard_identity(terms), String[]))
end

"""All positive receipts read by the competing conditions, for dependency tracking."""
function guard_support_reads(guard)
    isempty(guard.local_support) && return guard.support
    return sort!(unique!(reduce(append!, values(guard.local_support); init=copy(guard.support))))
end

guard_branch_reads(guard) = [(key, sort(guard.local_support[key])) for key in sort!(collect(keys(guard.local_support)))]

function guard_coverage(ids, positives, alternatives, evaluate; extra=terms -> (),guard_keys=predicate_key)
    witnesses = Dict{String,Vector{String}}()
    for terms in alternatives
        events = String[ids[i] for i in positives if all(p -> evaluate(p,i) == proven, terms)]
        witnesses[guard_identity(terms,guard_keys)] = sort!(unique!(append!(events, extra(terms))))
    end
    common = isempty(witnesses) ? String[] : sort!(reduce(intersect, values(witnesses)))
    separate = Dict(k => setdiff(v, common) for (k,v) in witnesses if v != common)
    return (;common, separate)
end

# Predicate results share the frozen row and role binding only inside this fit.
# Overlapping local searches reuse those reads without collapsing syntax identities.
function cached_predicate_values(evaluate)
    results = IdDict{MotionPredicate,Dict{Int,Truth}}()
    return function (p, i)
        rows = get!(Dict{Int,Truth}, results, p)
        return get!(() -> evaluate(p,i), rows, i)
    end
end

function guard_consensus(answers)
    isempty(answers) && return unknown_truth
    v = first(answers)
    return all(==(v),answers) ? v : unknown_truth
end

function evaluate_predicate(p::CompetingGuards,frame,binding,delta,history,parts=nothing,transients=nothing)
    return guard_consensus([conjunction(terms,frame,binding,delta,history;transients) for terms in p.alternatives])
end

function search_guards(ids, support, broken, pool, evaluate; max_atoms=nothing, max_work=nothing,
                       local_scopes=true,frontier=nothing,keep_frontier=false,query_scope=nothing,groundings=nothing)
    return search_guard_branches(ids,support,broken,pool,cached_predicate_values(evaluate);
        max_atoms,max_work,local_scopes,frontier,keep_frontier,query_scope,groundings)
end

function grade_minimal_guard(group,clauses)
    return all(c->!isdisjoint(group,c),clauses) &&
        all(j->any(c->j in c && length(intersect(group,c))==1,clauses),group)
end

# This version identifies the source-preserving, reverse-deletion algorithm
# shared by transition guards, history projections and count key synthesis.
const DISTINCTION_COVER_VERSION=1

"""Choose one inclusion-minimal set of jointly readable columns.

Keep the original rows, including repeated clauses with independent sources.
An empty row blocks the entire claim. A caller that needs every alternative
continues to use the resumable guard frontier.
"""
function minimal_distinction_cover(clauses;sources=collect(eachindex(clauses)))
    length(sources)==length(clauses) || throw(DimensionMismatch("Each requirement needs a source"))
    rows=BitSet.(clauses)
    all(row->isempty(row) || first(row)>0,rows) || throw(ArgumentError("Expected one-based column indices"))
    requirements=[(;source,columns=collect(row)) for (source,row) in zip(sources,rows)]
    unresolved=[r.source for r in requirements if isempty(r.columns)]
    status=isempty(rows) ? :no_conflict : isempty(unresolved) ? :covered : :unseparated
    chosen=BitSet()
    deletion=NamedTuple[]
    if status==:covered
        # One deterministic branch is sufficient here. Reverse deletion removes
        # redundant choices introduced by later clauses, even when they overlap.
        for row in sort!(unique(rows);lt=guard_clause_less)
            isdisjoint(chosen,row) && push!(chosen,first(row))
        end
        for column in reverse(collect(chosen))
            delete!(chosen,column)
            any(row->isdisjoint(chosen,row),rows) && push!(chosen,column)
        end
        grade_minimal_guard(chosen,rows) || error("Distinction lost its deletion witness")
        for column in chosen
            i=findfirst(row->column in row && length(intersect(row,chosen))==1,rows)
            push!(deletion,(;column,source=requirements[i].source))
        end
    end
    return (;status,selected=collect(chosen),requirements,deletion,unresolved)
end

function advance_guard_subsets!(f,clauses,observed_clauses,negatives;max_atoms=nothing,max_work=nothing,priority=nothing)
    # Reopen exactly the branches whose former depth limit has been relaxed.
    blocked = BitSet[]
    for group in f.deferred
        if isnothing(max_atoms) || length(group)<max_atoms ||
                (length(group)==max_atoms && all(c->!isdisjoint(c,group),clauses))
            push!(f.queue,group)
        else
            push!(blocked,group)
        end
    end
    f.deferred = blocked
    visited = 0
    while f.cursor <= length(f.queue) && (isnothing(max_work) || visited < max_work)
        group = f.queue[f.cursor]
        f.cursor += 1
        visited += 1
        if !isnothing(max_atoms) && length(group)>max_atoms
            push!(f.deferred,group)
            continue
        end
        known=findfirst(s->issubset(s,group),f.solutions)
        if !isnothing(known)
            push!(f.pruning,(;kind="has_adequate_subset",group=collect(group),reason=collect(f.solutions[known])))
            continue
        end
        missing = findfirst(c->isdisjoint(c,group),clauses)
        if isnothing(missing)
            grade_minimal_guard(group,clauses) && push!(f.solutions,group)
        elseif isempty(clauses[missing])
            witness=findfirst(isempty,observed_clauses)
            push!(f.pruning,(;kind="no_known_excluding_literal",group=collect(group),reason=[collect(negatives)[witness]]))
            continue
        elseif !isnothing(max_atoms) && length(group) >= max_atoms
            push!(f.deferred,group)
        else
            literals=clauses[missing]
            ordered=isnothing(priority) ? literals : sort!(collect(literals);by=j->(-priority[j],j))
            for j in ordered
                next = union(group,BitSet([j]))
                key = Tuple(next)
                key in f.seen && continue
                push!(f.seen,key)
                push!(f.queue,next)
            end
        end
    end
    return visited
end

function guard_clause_less(left,right)
    length(left)==length(right) || return length(left)<length(right)
    for (a,b) in zip(left,right)
        a==b || return a<b
    end
    return false
end

# During this check the observed rows are fixed BitSets. They already
# represent the exact sorted, duplicate-free exclusions. Do not specialize
# Set construction and comparisons separately for every observed row width.
same_guard_constraints(a,b)=Set(a)==Set(b)

function order_guard_constraints!(clauses,priority)
    if isnothing(priority) || all(iszero,priority)
        return sort!(clauses;lt=guard_clause_less)
    end
    function preferred(left,right)
        length(left)==length(right) || return length(left)<length(right)
        a=-maximum((priority[i] for i in left);init=0.0)
        b=-maximum((priority[i] for i in right);init=0.0)
        isequal(a,b) || return isless(a,b)
        return guard_clause_less(left,right)
    end
    sort!(clauses;lt=preferred)
end

function minimal_guard_clauses(rows)
    clauses=BitSet[]
    for row in sort!(unique(BitSet.(rows));lt=guard_clause_less)
        any(c->issubset(c,row),clauses) || push!(clauses,row)
    end
    return clauses
end

function relaxed_guard_cover(clauses,incidence,available)
    covers=[unique([incidence[i] for i in row if i in available]) for row in clauses]
    order=sortperm(length.(covers))
    memo=Dict(BitSet()=>0)
    function remaining_size(uncovered)
        known=get(memo,uncovered,-1)
        known>=0 && return known
        # An uncached branch still has the ordinary exact cover search.
        length(memo)>=65536 && return 0
        row=first(i for i in order if i in uncovered)
        best=length(clauses)+1
        for coverage in covers[row]
            best=min(best,1+remaining_size(setdiff(uncovered,coverage)))
            best==1 && break
        end
        memo[uncovered]=best
        return best
    end
    return remaining_size
end

function shortest_guard_cover(negatives, additional, allowed_sets, literals)
    clauses=[negatives;additional]
    negative_rows=BitSet(eachindex(negatives))
    incidence=[BitSet() for _ in literals]
    for (row,clause) in pairs(clauses), i in clause
        push!(incidence[i],row)
    end
    chosen=Int[]
    best=Int[]
    found=false
    order=invperm(sortperm(literals))
    encoded=codeunits.(JSON.json.(literals))
    sorted=Int[]
    message=UInt8[]
    digest=Vector{UInt8}(undef,32)
    best_digest=similar(digest)
    function consider!()
        resize!(sorted,length(chosen))
        copyto!(sorted,chosen)
        sort!(sorted;by=i->order[i])
        empty!(message)
        push!(message,UInt8('['))
        for (j,i) in pairs(sorted)
            j>1 && push!(message,UInt8(','))
            append!(message,encoded[i])
        end
        push!(message,UInt8(']'))
        # Use the same compact JSON bytes and SHA-256 identity for every tie.
        ccall((:SHA256,libcrypto),Ptr{UInt8},(Ptr{UInt8},Csize_t,Ptr{UInt8}),
            message,length(message),digest)!=C_NULL || error("Could not address a guard cover")
        if !found || length(chosen)<length(best) || length(chosen)==length(best) && isless(digest,best_digest)
            resize!(best,length(chosen))
            copyto!(best,chosen)
            copyto!(best_digest,digest)
            found=true
        end
    end
    function visit!(uncovered,witnesses,available,bound)
        if isempty(uncovered)
            consider!()
            return
        end
        limit=found ? length(best) : length(available)+length(chosen)
        length(chosen)>=limit && return
        # Omitting branch exclusions and private witnesses can only lower
        # the additional number of literals needed to hit these clauses.
        found && length(chosen)+bound(uncovered)>limit && return
        pivot=nothing
        disjoint_choices=BitSet()
        lower=0
        for row in uncovered
            choices=intersect(clauses[row],available)
            isempty(choices) && return
            if isnothing(pivot) || length(choices)<length(pivot)
                pivot=choices
            end
            if isdisjoint(disjoint_choices,choices)
                union!(disjoint_choices,choices)
                lower+=1
            end
        end
        length(chosen)+lower>limit && return
        remaining=copy(available)
        for i in sort!(collect(pivot);by=i->-length(intersect(incidence[i],uncovered)))
            # Assign a cover to the first literal it uses in this clause.
            delete!(remaining,i)
            covered=incidence[i]
            witness=intersect(uncovered,covered,negative_rows)
            isempty(witness) && continue
            # Each chosen literal needs its own negative receipt. A witness
            # lost by adding a literal stays lost in every descendant.
            private=[setdiff(rows,covered) for rows in witnesses]
            any(isempty,private) && continue
            push!(private,witness)
            push!(chosen,i)
            visit!(setdiff(uncovered,covered),private,remaining,bound)
            pop!(chosen)
        end
    end
    for available in allowed_sets
        visit!(BitSet(eachindex(clauses)),BitSet[],available,relaxed_guard_cover(clauses,incidence,available))
    end
    return found ? (;indices=sort!(best),id=bytes2hex(best_digest)) : nothing
end

function shared_guard_cover(negatives, additional, scopes, literals, memo)
    best=nothing
    for scope in scopes
        relevant=minimal_guard_clauses([intersect(clause,scope) for clause in negatives])
        active=BitSet(i for clause in relevant for i in clause)
        indices=sort!(collect(active);by=i->literals[i])
        local_index=zeros(Int,length(literals))
        for (local_id,source_id) in pairs(indices)
            local_index[source_id]=local_id
        end
        mapped(rows)=minimal_guard_clauses([BitSet(local_index[i] for i in row if i in active) for row in rows])
        clauses,required=mapped(relevant),mapped(additional)
        keys=literals[indices]
        scope_id=semantic_hash([keys,collect.(clauses),collect.(required)])
        answer=get!(memo,scope_id) do
            shortest_guard_cover(clauses,required,(BitSet(eachindex(keys)),),keys)
        end
        isnothing(answer) && continue
        if isnothing(best) || (length(answer.indices),answer.id)<(length(best.indices),best.id)
            best=(indices=sort!(indices[answer.indices]),id=answer.id)
        end
    end
    return best
end

"""Represent every minimal conjunction as choices of literals with equal exclusions."""
function factored_guard_subsets(rows,literal_count;work)
    partition = Dict{Tuple,Vector{Int}}()
    for literal in 1:literal_count
        excludes = Tuple(i for (i,row) in pairs(rows) if literal in row)
        isempty(excludes) || push!(get!(Vector{Int},partition,excludes),literal)
    end
    factors = sort!(collect(values(partition));by=first)
    class_rows = [BitSet(i for (i,factor) in pairs(factors) if first(factor) in row) for row in rows]
    clauses = sort!(unique(class_rows);lt=guard_clause_less)
    frontier = GuardFrontier("",1,[BitSet()],Set{Tuple}([()]),BitSet[],BitSet[])
    visited = advance_guard_subsets!(frontier,clauses,class_rows,eachindex(class_rows);max_work=work)
    frontier.cursor>length(frontier.queue) || return nothing
    covers = sort!(collect.(frontier.solutions);lt=guard_clause_less)
    represented = sum((prod((big(length(factors[i])) for i in cover);init=big(1)) for cover in covers);init=big(0))
    return (;factors,covers,represented=string(represented),visited)
end

function publish_guard_frontier(f,ids,positive,negative,pool,rows,max_atoms,complete,query_scope,groundings;
        certificate=nothing,input_information=nothing)
    ledger=COMPRESSION_RUN[]
    isnothing(ledger) && isnothing(certificate) && return
    isempty(positive) && isnothing(certificate) && return
    store=isnothing(certificate) ? ledger.store : certificate.store
    scope=store_path(store,"learning","guard-proofs",f.digest)
    source=joinpath(scope,"input.json")
    if !isfile(source)
        atoms=predicate_record.(pool)
        input=(;events=ids,positive=collect(positive),negative=collect(negative),
            literals=f.literals,atoms,false_literals=collect.(rows),query_scope,
            operands=isnothing(groundings) ? nothing : groundings())
        isnothing(input_information) || (input=merge(input,(;input_information)))
        atomic_json(source,input)
    end
    result=(;scope=f.digest,parent=f.parent,complete,max_atoms,pruning=f.pruning,
        visited=f.cursor-1,pending=length(f.queue)-f.cursor+1,deferred=collect.(f.deferred),solutions=collect.(f.solutions))
    id=semantic_hash(result)
    path=joinpath(scope,id*".json")
    isfile(path) || atomic_json(path,result)
    isnothing(certificate) || push!(certificate.branches,(scope=f.digest,proof=id))
end

function guard_input_information(population,literals,evaluate)
    isnothing(population) && return nothing
    facts=[(;r.event,r.before,r.action,r.output) for r in population]
    # Only a complete truth column on this fixed population determines the
    # refinement. Keep every literal, evaluation and missing witness separate.
    profiles=Dict{Vector{Truth},Tuple{String,Union{Float64,Nothing}}}()
    entries=map(enumerate(literals)) do (j,literal)
        values=Truth[evaluate(literal,i) for i in eachindex(population)]
        missing=[r.event for (r,value) in zip(population,values) if isnothing(r.output) || value==unknown_truth]
        if !isempty(missing)
            return (;position=j,status="unread",missing,recovered=nothing)
        end
        status,recovered=get!(profiles,values) do
            rows=[merge(r,(;refined=(r.old,value==proven))) for (r,value) in zip(population,values)]
            # Equal pre-action inputs must agree even when a split would
            # otherwise separate the observed outcomes.
            split=Dict()
            all(row->get!(split,row.fine,row.refined)==row.refined,rows) ||
                return ("condition_outside_fine_input",nothing)
            ("measured",input_partition_information(rows).recovered)
        end
        (;position=j,status,missing,recovered)
    end
    if !isnothing(ACTIVE_EXECUTION[]) && !isempty(entries)
        unread=count(e->!isempty(e.missing),entries)
        count_work!("guard_information_profiles",length(profiles))
        count_work!("guard_information_reuses",length(entries)-unread-length(profiles))
        count_work!("guard_information_unread",unread)
    end
    return (;measure="uniform_over_confirmed_interventions",target="joint_effect_outcome",unit="nats",facts,entries)
end

function search_guard_branches(ids,support,broken,pool,evaluate;max_atoms,max_work,local_scopes,frontier,keep_frontier,
        query_scope=nothing,groundings=nothing,certificate=nothing,input_population=nothing,guard_keys=GuardKeys())
    positives, negatives = BitSet(support), BitSet(broken)
    allunique(ids) && isdisjoint(positives,negatives) || error("Invalid guard evidence partition")
    isnothing(input_population) || getproperty.(input_population,:event)==ids ||
        error("Guard information changed its fixed intervention population")
    literals = unique(guard_keys,sort(pool;by=guard_keys))
    filter!(p -> !isempty(positives) && all(i->evaluate(p,i)==proven,positives),literals)
    literal_keys=guard_keys.(literals)
    # A negative is excluded only by a witnessed false literal. Share duplicate
    # clauses, never literal identities with equal training truth vectors.
    observed_clauses = [BitSet(j for (j,p) in enumerate(literals) if evaluate(p,i)==disproven)
        for i in negatives]
    if !isnothing(COMPRESSION_RUN[]) && length(observed_clauses)>1
        evidence = content_hash(JSON.json([ids,collect(positives),collect(negatives),literal_keys,
            collect.(observed_clauses)]))
        # Repeated clauses impose exactly the same constraint for every future
        # literal subset. Independent event IDs and candidate identities survive.
        clauses = compression_choice(:search,"minimal-guard-clauses",[evidence],()->copy(observed_clauses),
            ()->unique(observed_clauses),same_guard_constraints;
            consumer="guard-hitting-set-frontier",objective=:stored_bytes,
            size_cost=(a,b)->(Base.summarysize(a),Base.summarysize(b))).value
    else
        clauses = unique(observed_clauses)
    end
    input_information=guard_input_information(input_population,literals,evaluate)
    priority=isnothing(input_information) ? nothing : [something(r.recovered,0.0) for r in input_information.entries]
    order_guard_constraints!(clauses,priority)
    signature = content_hash(JSON.json([ids,collect(positives),collect(negatives),literal_keys,
        collect.(unique(clauses))]))
    isnothing(query_scope) || (signature=semantic_hash([query_scope,signature]))
    isnothing(input_information) || (signature=compute_digest(parse_json(JSON.json([signature,input_information]))))
    f = if isnothing(frontier) || frontier.digest != signature
        fresh=GuardFrontier(signature,1,[BitSet()],Set{Tuple}([()]),BitSet[],BitSet[])
        fresh.literals=literal_keys
        if !isnothing(frontier)
            fresh.parent=frontier.digest
            index=Dict(k=>i for (i,k) in pairs(fresh.literals))
            for previous in frontier.solutions
                all(i->i<=length(frontier.literals) && haskey(index,frontier.literals[i]),previous) || continue
                mapped=BitSet(index[frontier.literals[i]] for i in previous)
                if grade_minimal_guard(mapped,clauses)
                    push!(fresh.solutions,mapped)
                    push!(fresh.pruning,(;kind="revalidated_minimal",group=collect(mapped),reason=collect(previous)))
                end
            end
        end
        fresh
    else
        frontier
    end
    visited = advance_guard_subsets!(f,clauses,observed_clauses,negatives;max_atoms,max_work,priority)
    minimal = sort!(filter(v->isnothing(max_atoms) || length(v)<=max_atoms,f.solutions);
        lt=guard_clause_less)
    complete = f.cursor>length(f.queue) && isempty(f.deferred)
    publish_guard_frontier(f,ids,positives,negatives,literals,observed_clauses,max_atoms,complete,query_scope,groundings;
        certificate,input_information)
    if isempty(minimal) && local_scopes && length(positives)>1 && complete
        partial = GuardSearch[]
        for i in positives
            remaining = isnothing(max_work) ? nothing : max(0,max_work-visited)
            child = get(f.local_frontiers,i,nothing)
            result = search_guard_branches(ids,[i],broken,pool,evaluate;max_atoms,max_work=remaining,
                local_scopes=false,frontier=child,keep_frontier=true,query_scope,groundings,certificate,guard_keys)
            f.local_frontiers[i] = result.frontier
            visited += result.visited
            complete &= result.complete
            result.feasible && push!(partial,result)
        end
        if !isempty(partial)
            terms = reduce(vcat,(guard_alternatives(result.atoms) for result in partial))
            coverage = guard_coverage(ids,positives,terms,evaluate;guard_keys)
            return GuardSearch(pack_guards(terms,guard_keys),coverage.common,ids[collect(negatives)],
                setdiff(ids[collect(positives)],coverage.common),complete,true,visited,
                complete && !keep_frontier ? nothing : f,coverage.separate)
        end
    end
    pending = complete && !keep_frontier ? nothing : f
    if isempty(positives) || isempty(minimal)
        return GuardSearch(MotionPredicate[],String[],String[],ids[collect(negatives)],complete,false,visited,pending)
    end
    sets = [MotionPredicate[literals[j] for j in group] for group in minimal]
    return GuardSearch(pack_guards(sets,guard_keys),ids[collect(positives)],ids[collect(negatives)],String[],complete,true,visited,pending)
end

struct MotionClaim
    version::String
    definition::String
    action::Int
    template::MotionShape
    parameter::MotionParameter
    guard::GuardSearch
    support::Vector{String}
    counterexamples::Vector{String}
    unknown_events::Vector{String}
end

function fit_motion_claim(definition, action, template, parameter, samples; max_guard_atoms=nothing,
                          max_guard_work=nothing, context_radii=(1, 2, 4), allow_full_frame=true,
                          history_lengths=(1,))
    rows = [sample for sample in samples if sample.action == action]
    ids = [row.event_id for row in rows]
    allunique(ids) || error("An intervention cannot be counted twice")
    all(ref -> ref in ids, parameter.reads) || error("Parameter provenance is outside this evidence version")
    outcomes = [relation_outcome(row, template, parameter.value) for row in rows]
    S = findall(==(proven), outcomes)
    B = findall(==(disproven), outcomes)
    U = findall(==(unknown_truth), outcomes)
    if isempty(B)
        guard = GuardSearch(MotionPredicate[], ids[S], String[], String[], true, !isempty(S), 1)
    else
        generated = predicate_pool(rows, template, parameter.value;
            max_atoms=max_guard_work, context_radii, allow_full_frame, history_lengths)
        bound = [bind_motion(row.before, template) for row in rows]
        components = [color_components(row.before) for row in rows]
        evaluate = (p, i) -> evaluate_predicate(p, rows[i].before, bound[i], parameter.value,
            rows[i].previous_actions,components[i],rows[i].previous_transients)
        result = search_guards(ids, S, B, generated.pool, evaluate; max_atoms=max_guard_atoms, max_work=max_guard_work)
        guard = GuardSearch(result.atoms, result.support, result.excluded, result.unresolved,
            generated.complete && result.complete, result.feasible, result.visited,result.frontier,result.local_support)
    end
    material = [definition, action, template, parameter.value, parameter.syntax,
        parameter.reads, predicate_record.(guard.atoms), guard.feasible, guard.complete]
    version = "mechanism-" * content_hash(JSON.json(material))
    return MotionClaim(version, definition, action, template, parameter, guard, ids[S], ids[B], ids[U])
end

function claim_record(claim)
    return Dict("version"=>claim.version, "definition_ref"=>claim.definition, "action"=>claim.action,
        "template"=>claim.template, "parameter"=>Dict("delta"=>claim.parameter.value, "syntax"=>claim.parameter.syntax,
        "reads"=>claim.parameter.reads), "condition"=>predicate_record.(claim.guard.atoms),
        "support"=>claim.support, "counterexamples"=>claim.counterexamples, "unknown"=>claim.unknown_events,
        "outstanding"=>unique([claim.guard.unresolved; claim.guard.excluded; claim.unknown_events]),
        "excluded_counterexamples"=>claim.guard.excluded, "search_complete"=>claim.guard.complete,
        "feasible"=>claim.guard.feasible, "query_scope"=>["bound_support_displacement"])
end

"""A finite set of equally consistent, role-relative one-cell boundary conditions."""
struct RoleBoundary <: MotionPredicate
    offsets::Vector{Tuple{Pixel,UInt8}}
    colors::Vector{UInt8}
    reads::Vector{String}
end

function read_role_boundary(terms,relations=nothing)
    role=nothing
    multiple=false
    for term in terms, leaf in guard_leaves(term)
        if leaf isa RoleBoundary
            if !isnothing(role)
                isnothing(relations) && return nothing
                multiple=true
            end
            role=leaf
        elseif !isnothing(relations) && inner_predicate(leaf) isa RelationPredicate
            # A relation retains its port wrapper, a role test is direct.
            push!(relations,leaf)
        end
    end
    return multiple ? nothing : role
end

role_boundary_condition(condition)=read_role_boundary(condition.atoms)

predicate_record(p::RoleBoundary) = Dict("kind"=>"motion_role_boundary","offsets"=>p.offsets,
    "witnessed_role_colors"=>p.colors)

function evaluate_predicate(p::RoleBoundary,frame,binding,delta,history)
    isnothing(binding) && return unknown_truth
    first(binding.support)[3] in p.colors || return unknown_truth
    answers = Set{Bool}()
    for ((dx,dy),pigment) in p.offsets
        x,y = binding.anchor .+ (dx,dy)
        checkbounds(Bool,frame,y+1,x+1) || return unknown_truth
        push!(answers,frame[y+1,x+1] == pigment)
        length(answers) == 1 || return unknown_truth
    end
    return only(answers) ? proven : disproven
end

function role_boundary_pixels(shape,frame)
    cells = Set(effect_points(shape))
    origin = anchor(shape)
    result = Set{Tuple{Pixel,UInt8}}()
    for point in cells, step in ((-1,0),(1,0),(0,-1),(0,1))
        x,y = point .+ step
        (x,y) in cells && continue
        checkbounds(Bool,frame,y+1,x+1) || continue
        push!(result,(((x,y) .- origin),frame[y+1,x+1]))
    end
    return result
end
