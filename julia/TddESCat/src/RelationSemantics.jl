"""A contract at one input and one command. Completeness is local to that input."""
struct SuccessorScope{S}
    states::Set{S}
    domain::Truth
    complete::Bool
    dependencies::Set{String}
    failed::Bool
    weights::Union{Nothing,Dict{S,Real}}
    kind::Symbol
end

function SuccessorScope(states::Set{S},domain::Truth,complete::Bool,dependencies::Set{String};
                        failed=false,weights=nothing,kind=:sufficient) where S
    kind in (:sufficient,:total) || throw(ArgumentError("Unknown scope of effect"))
    return SuccessorScope{S}(states,domain,complete,dependencies,failed,weights,kind)
end

# Each alternative in proofs is one conjunction of source references.
# evidence is the projection used by callers which only need the read set.
struct FiniteRelation{S,T}
    source::Set{S}
    target::Set{T}
    evidence::Dict{Tuple{S,T},Set{String}}
    complete::Bool
    covered::Set{S}
    failed::Set{S}
    proofs::Dict{Tuple{S,T},Vector{Set{String}}}
end

function finite_relation(source, target, rows; complete=true,covered=nothing,failed=())
    from,to = Set(source),Set(target)
    known = isnothing(covered) ? (complete ? copy(from) : empty(from)) : Set{eltype(from)}(covered)
    failures = Set{eltype(from)}(failed)
    issubset(known,from) && issubset(failures,from) || throw(ArgumentError("Unknown input in relation coverage"))
    evidence = Dict{Tuple{eltype(from),eltype(to)},Set{String}}()
    proofs = Dict{Tuple{eltype(from),eltype(to)},Vector{Set{String}}}()
    for (x,y,refs) in rows
        x in from && y in to || throw(ArgumentError("Relation row is outside its typed domain"))
        path = Set{String}(refs)
        union!(get!(Set{String},evidence,(x,y)),path)
        alternatives = get!(Vector{Set{String}},proofs,(x,y))
        path in alternatives || push!(alternatives,path)
    end
    return FiniteRelation(from,to,evidence,complete && known == from,known,failures,proofs)
end

function post_image(relation::FiniteRelation, subset)
    issubset(subset,relation.source) || throw(ArgumentError("Post input is outside the relation domain"))
    return Set(y for (x,y) in keys(relation.evidence) if x in subset)
end

function transition_view(relation::FiniteRelation{S,T},input;weights=nothing) where {S,T}
    states = Set{T}()
    reads = Set{String}()
    for ((x,y),ref) in relation.evidence
        x == input || continue
        push!(states,y)
        union!(reads,ref)
    end
    return SuccessorScope(states,input in relation.source ? proven : unknown_truth,input in relation.covered,reads;
        failed=input in relation.failed,weights)
end

function empirical_relation(values::Vector{S}, outcomes::Vector{T}, witnesses;on_conflict=nothing) where {S,T}
    length(values) == length(outcomes) == length(witnesses) ||
        throw(ArgumentError("Empirical relation requires paired observations"))
    relation = finite_relation(values,outcomes,zip(values,outcomes,witnesses);complete=false)
    domains = Dict{S,Set{T}}()
    for (input,out) in keys(relation.evidence)
        push!(get!(Set{T},domains,input),out)
    end
    if any(v->length(v)>1,Base.values(domains))
        isnothing(on_conflict) || on_conflict(relation)
        return nothing
    end
    return relation
end

function empirical_successor(relation::FiniteRelation, input)
    scope = transition_view(relation,input)
    scope.domain == proven && length(scope.states) == 1 || return nothing
    return only(scope.states)
end

function liberal_precondition(relation::FiniteRelation, goal)
    issubset(goal,relation.target) || throw(ArgumentError("Precondition goal is outside the relation range"))
    return setdiff(relation.source, Set(x for (x,y) in keys(relation.evidence) if y ∉ goal))
end

"""Contract a finite signed rational network without assigning it a truth or probability interpretation."""
function rational_marginal!(worker,snapshot,layout,network,assignment;evidence_cutoff=snapshot)
    payload = (;layout,network,assignment)
    result = compute_request!(worker,snapshot,"contract_rational",payload;evidence_cutoff)
    if compute_has_value(result) && result.result_kind == "Rational"
        n = parse(BigInt,result.value["numerator"])
        d = parse(BigInt,result.value["denominator"])
        d > 0 && gcd(n,d) == 1 || error("Malformed rational marginal from worker")
        return (;value=n//d,result)
    end
    return (;value=nothing,result)
end

function exact_goal_mass(scope,goal,total,worker)
    if isnothing(worker)
        return sum((Rational{BigInt}(p) for (s,p) in scope.weights if s in goal);init=zero(total))/total
    end
    # One categorical outcome has one binary code. The leading variable is its
    # goal membership. Unused codes have zero support, including non-power-of-two domains.
    ordered = sort!(collect(scope.states);by=repr)
    width = ndigits(length(ordered)-1;base=2)
    terms = map(enumerate(ordered)) do (ordinal,state)
        code = ordinal-1
        literals = [(0,state in goal);[(i,isodd(code >> (i-1))) for i in 1:width]]
        p = Rational{BigInt}(scope.weights[state])
        return (;literals,weight=(string(numerator(p)),string(denominator(p))))
    end
    layout = (;order=collect(0:width),style="balanced")
    snapshot = compute_digest(Dict("successor_dependencies"=>sort!(collect(scope.dependencies))))
    answer = rational_marginal!(worker,snapshot,layout,(;kind="terms",terms),[(0,true)])
    return isnothing(answer.value) ? nothing : answer.value/total
end

"""Evaluate one declared target over whole successor worlds, retaining unknown observations.

A counterexample to a guarantee is local. Excluding a possible witness or
qualifying a probability additionally needs the complete legal domain.
"""
function effect_preimage(scope::SuccessorScope,goal;unread=(),threshold=nothing)
    isnothing(threshold) || threshold isa Real && !(threshold isa Bool) && isfinite(threshold) &&
        0<=threshold<=1 || throw(ArgumentError("Invalid goal probability threshold"))
    hits=intersect(scope.states,goal)
    unresolved=intersect(scope.states,unread)
    isdisjoint(hits,unresolved) || throw(ArgumentError("Conflicting goal readings in one successor"))
    misses=setdiff(scope.states,union(hits,unresolved))
    closed=scope.complete && !scope.failed && scope.domain==proven && isempty(unresolved)
    possible=scope.domain!=proven ? scope.domain : !isempty(hits) ? proven : closed ? disproven : unknown_truth
    guaranteed=scope.domain!=proven ? scope.domain : !isempty(misses) || scope.complete && isempty(scope.states) && !scope.failed ?
        disproven : closed ? proven : unknown_truth
    mass=closed ? transition_goal_mass(scope,hits) : nothing
    probability=isnothing(threshold) || isnothing(mass) ? unknown_truth : mass>=threshold ? proven : disproven
    return (;possible,guaranteed,probability,mass,threshold,hits,misses,unresolved,reads=scope.dependencies)
end

function transition_goal_mass(scope,goal)
    isempty(scope.states) && return nothing
    isnothing(scope.weights) && return nothing
    Set(keys(scope.weights))==scope.states || return nothing
    total=normalized_probability_total(values(scope.weights))
    isnothing(total) && return nothing
    return total isa Rational ? exact_goal_mass(scope,goal,total,RATIONAL_FACTOR_WORKER[]) :
        sum((p for (y,p) in scope.weights if y in goal);init=zero(total))/total
end

function transition_goal(scope::SuccessorScope,goal;threshold=nothing)
    answer=effect_preimage(scope,goal;threshold)
    possible,guaranteed,mass=answer.possible==proven,answer.guaranteed==proven,answer.mass
    if !isempty(scope.dependencies)
        record_operation!("transitions","goal",length(scope.states)+length(goal)) do
            weight(p) = p isa Rational ? [string(numerator(p)),string(denominator(p))] : p
            (;states=collect(scope.states),goal=collect(goal),domain=string(scope.domain),scope.complete,
                scope.failed,dependencies=sort!(collect(scope.dependencies)),
                weights=isnothing(scope.weights) ? nothing : [(s,weight(p)) for (s,p) in scope.weights],
                possible,guaranteed,mass=weight(mass))
        end
    end
    return (;possible,guaranteed,mass,preimage=answer)
end

function possible_precondition(relation::FiniteRelation,goal,enabled,known)
    issubset(goal,relation.target) || throw(ArgumentError("Precondition goal is outside the relation range"))
    return Set(x for x in intersect(relation.source,enabled,known) if transition_goal(transition_view(relation,x),goal).possible)
end

function safe_precondition(relation::FiniteRelation,goal,enabled,known,completely_enumerated)
    issubset(goal,relation.target) || throw(ArgumentError("Precondition goal is outside the relation range"))
    return Set(x for x in intersect(enabled,known,completely_enumerated,relation.covered)
        if transition_goal(transition_view(relation,x),goal).guaranteed)
end

function safe_precondition(composition::NamedTuple,goal,enabled,known,completely_enumerated)
    return safe_precondition(composition.relation,goal,enabled,known,
        intersect(completely_enumerated,composition.execution_complete))
end

function normalized_probability_total(weights)
    isempty(weights) && return nothing
    all(p->p isa Real && !(p isa Bool) && isfinite(p) && 0 <= p <= 1,weights) || return nothing
    total = all(p->p isa Union{Integer,Rational},weights) ?
        sum((Rational{BigInt}(p) for p in weights);init=zero(Rational{BigInt})) : sum(weights)
    normalized = total isa AbstractFloat ? isapprox(total,one(total);rtol=0,atol=1e-6) : isone(total)
    return normalized ? total : nothing
end

function probability_precondition(relation::FiniteRelation,goal,enabled,known,completely_enumerated,distributions)
    issubset(goal,relation.target) || throw(ArgumentError("Precondition goal is outside the relation range"))
    mass = Dict{eltype(relation.source),Real}()
    for input in intersect(relation.covered,enabled,known,completely_enumerated)
        scope = transition_view(relation,input;weights=get(distributions,input,nothing))
        probability = transition_goal(scope,goal).mass
        isnothing(probability) || (mass[input] = probability)
    end
    return (;mass,unresolved=setdiff(intersect(relation.source,enabled),keys(mass)))
end

"""Tight row bounds for independent existential and universal queries on a finite relation.

Each target is a whole output tuple. Positive clauses retain their alternatives;
separately witnessed existential queries do not identify a joint output tuple.
"""
function constrain_relation(known::FiniteRelation{S,T},queries) where {S,T}
    required=Dict(x=>Set{T}() for x in known.source)
    for (x,y) in keys(known.evidence)
        push!(required[x],y)
    end
    allowed=Dict(x=>copy(x in known.covered ? required[x] : known.target) for x in known.source)
    clauses=Dict(x=>NamedTuple[] for x in known.source)
    unresolved=NamedTuple[]
    for q in queries
        q.input in known.source && issubset(q.targets,known.target) ||
            throw(ArgumentError("Relation query is outside its declared domain"))
        q.quantifier in (:exists,:forall) || throw(ArgumentError("Unsupported relation query quantifier"))
        q.answer isa Truth || throw(ArgumentError("Relation query requires an evidence truth value"))
        if q.answer==unknown_truth || !get(q,:exact,true) || q.input in known.failed
            push!(unresolved,q)
            continue
        end
        if q.quantifier==:exists && q.answer==disproven
            setdiff!(allowed[q.input],q.targets)
        elseif q.quantifier==:forall && q.answer==proven
            intersect!(allowed[q.input],q.targets)
        else
            members=q.quantifier==:exists ? Set{T}(q.targets) : setdiff(known.target,q.targets)
            push!(clauses[q.input],(;members,reads=get(q,:reads,())))
        end
    end
    conflicts=NamedTuple[]
    requirements=NamedTuple[]
    for x in sort!(collect(known.source);by=repr)
        for output in setdiff(required[x],allowed[x])
            push!(conflicts,(;input=x,output,reason=:excluded_witness))
        end
        for clause in clauses[x]
            choices=intersect(clause.members,allowed[x])
            if isempty(choices)
                push!(conflicts,(;input=x,reason=:empty_required_clause,clause.reads))
            elseif length(choices)==1
                push!(required[x],only(choices))
            elseif isdisjoint(choices,required[x])
                push!(requirements,(;input=x,choices,clause.reads))
            end
        end
    end
    filter!(r->isdisjoint(r.choices,required[r.input]),requirements)
    unique=isempty(conflicts) && all(required[x]==allowed[x] for x in known.source)
    return (;required,allowed,requirements,conflicts,unresolved,unique)
end

"""Largest suffix allowed by a fixed prefix and an input-dependent result domain.

When the prefix is open, the bound is conditional on its currently known rows.
The bound is a mathematical relation, with reachability reported separately.
"""
function right_relation_residual(prefix::FiniteRelation{S,M},targets,allowed) where {S,M}
    result=Dict(m=>Set(targets) for m in prefix.target)
    sources=Dict(m=>Set{S}() for m in prefix.target)
    for (x,m) in keys(prefix.evidence)
        push!(sources[m],x)
        intersect!(result[m],allowed[x])
    end
    return (;allowed=result,sources,exact=prefix.complete && isempty(prefix.failed))
end

"""Largest prefix allowed by a fixed suffix. Empty suffix rows remain visible."""
function left_relation_residual(inputs,suffix::FiniteRelation{M,T},allowed) where {M,T}
    outcomes=Dict(m=>Set{T}() for m in suffix.source)
    for (m,z) in keys(suffix.evidence)
        push!(outcomes[m],z)
    end
    result=Dict(x=>Set(m for (m,outputs) in outcomes if issubset(outputs,allowed[x])) for x in inputs)
    return (;allowed=result,outcomes,exact=suffix.complete && isempty(suffix.failed))
end

function residual_coverage(prefix::FiniteRelation, bound, required)
    absent=NamedTuple[]
    for (x,result) in required
        via=post_image(prefix,(x,))
        for z in result
            any(m->z in bound.allowed[m],via) && continue
            push!(absent,(;input=x,output=z,via=sort!(collect(via);by=repr),
                reason=bound.exact ? :uncovered_required_output : :open_prefix))
        end
    end
    return absent
end

function compose_relations(left::FiniteRelation{S,T},right::FiniteRelation{T,U};max_work,guard=nothing) where {S,T,U}
    right.source == left.target || throw(ArgumentError("Composition domains differ"))
    positive_integer(max_work) || throw(ArgumentError("Invalid relation work limit"))
    paths = Tuple{S,U,Set{String}}[]
    witnesses = Dict{Tuple{S,U},Set{T}}()
    blocked,unresolved = Dict{S,Set{T}}(),Dict{S,Set{T}}()
    covered,executable = Set{S}(),Set{S}()
    work,interrupted = 0,false
    for x in sort!(collect(left.source);by=repr)
        endpoints = post_image(left,(x,))
        for mid in sort!(collect(endpoints);by=repr)
            gate = isnothing(guard) ? proven : get(guard,mid,unknown_truth)
            suffix = transition_view(right,mid)
            if gate == disproven || (gate == proven && suffix.complete && isempty(suffix.states))
                push!(get!(Set{T},blocked,x),mid)
                continue
            end
            if gate != proven || !suffix.complete
                push!(get!(Set{T},unresolved,x),mid)
            end
            gate == proven || continue
            suffix.failed && push!(get!(Set{T},blocked,x),mid)
            for y in sort!(collect(suffix.states);by=repr)
                if work >= max_work
                    interrupted = true
                    break
                end
                work += 1
                push!(get!(Set{T},witnesses,(x,y)),mid)
                for l in left.proofs[(x,mid)], r in right.proofs[(mid,y)]
                    push!(paths,(x,y,union(l,r)))
                end
            end
            interrupted && break
        end
        interrupted && break
        if x in left.covered && !haskey(unresolved,x)
            push!(covered,x)
            isempty(endpoints) || x in left.failed || haskey(blocked,x) || push!(executable,x)
        end
    end
    complete = !interrupted && left.complete && right.complete && isempty(unresolved)
    failed = union(left.failed,keys(blocked))
    relation = finite_relation(left.source,right.target,paths;complete,covered,failed)
    reason = interrupted ? "work_limit" : complete ? "exhausted" : "incomplete_input"
    return (;relation,witnesses,blocked,unresolved,execution_complete=executable,complete,stop_reason=reason,work)
end

# Encode typed equality once on the unranked source rows. A label is
# local to this question and never replaces a source occurrence. The
# returned projections therefore also recover the original value type.
function native_joint_bindings(worker,factors,distinct,limit,identity,start,first_prior,first_candidate,frontier,completed,selection)
    columns=Dict{String,Int}()
    labels=Dict{String,Int}()
    sources=Pair{String,Any}[]
    column(key)=get!(columns,key,length(columns)+1)
    code(x)=isnothing(x) ? 0 : get!(labels,order_binding_key(x),length(labels)+1)
    input=IOBuffer()
    println(input,length(factors))
    println(input,-1)
    required=isnothing(selection) ? () : selection.required
    println(input,join((limit,start,first_prior,first_candidate,length(distinct),length(frontier),
        length(completed),length(required)),' '))
    if !isempty(distinct)
        for (a,b) in distinct
            print(input,column(a),' ',column(b),' ')
        end
        println(input)
    end
    isempty(required) || println(input,join((column(port) for port in required),' '))
    function sendrow(row)
        println(input,length(row))
        isempty(row) && return
        entries=NTuple{3,Int}[]
        for (name,value) in row
            push!(sources,name=>value)
            push!(entries,(column(name),code(value),length(sources)))
        end
        for (port,id,occurrence) in sort!(entries)
            print(input,port,' ',id,' ',occurrence,' ')
        end
        println(input)
    end
    for f in factors
        guard=get(f,:guard,proven)
        kind=get(f,:kind,:sufficient)
        kind in (:sufficient,:total) || throw(ArgumentError("Unknown conditional effect"))
        query=get(f,:query,nothing)
        println(input,guard==disproven ? -1 : guard==unknown_truth ? 0 : 1,' ',
            kind==:total ? 2 : 1,' ',Int(f.complete),' ',length(f.rows),' ',Int(!isnothing(query)))
        isnothing(query) || sendrow(Dict{String,Any}(query=>false))
        foreach(sendrow,f.rows)
    end
    foreach(sendrow,frontier)
    foreach(sendrow,completed)
    raw=NativeActionCategory.exchange(worker,input,"join_support")
    first(raw)==3 && throw(ArgumentError("A total conditional requires a scoped effect query"))
    status,i,closed,work,expanded,j,k,class=raw[1:8]
    status in (0,1,2,4) && 1<=i<=length(factors) && closed in 0:1 && 0<=expanded<=work<=limit ||
        error("Broken native binding summary")
    count_work!("joint_binding_logical_pairs",work)
    count_work!("joint_binding_expanded_pairs",expanded)
    reads=String[f.ref for f in factors[1:i]]
    complete=closed==1
    if isnothing(selection)
        iszero(class) || error("Unrequested role licence")
    else
        selection.resolution[]=(:closed_empty,:open_empty,:closed_single,:open_single,:multiple)[class]
    end
    pos=9
    function take_rows()
        n=raw[pos]
        0<=n<=length(raw)-pos || error("Broken binding row count")
        pos+=1
        result=Dict{String,Any}[]
        for _ in 1:n
            m=raw[pos]
            0<=m<=length(raw)-pos || error("Broken binding arity")
            pos+=1
            row=Dict{String,Any}()
            for h in pos:pos+m-1
                name,value=sources[raw[h]]
                haskey(row,name) && error("Repeated native role")
                row[name]=value
            end
            push!(result,row)
            pos+=m
        end
        return result
    end
    rows=take_rows()
    prior=take_rows()
    partial=take_rows()
    pos==length(raw)+1 && all(bound_row,rows) || error("Broken joint binding projection")
    cursor=nothing
    conflict=nothing
    remainder=nothing
    if status==2
        !complete && work==limit && 1<=j<=length(prior) && k>=1 || error("Broken binding continuation")
        state=Dict("factor"=>i,"prior"=>j,"candidate"=>k,"frontier"=>prior,"rows"=>partial,"inputs"=>identity())
        cursor=Dict("state"=>state,"stamp"=>semantic_hash(state))
        remainder=(factor=i,reason=:work_limit)
    elseif status==1
        isempty(rows) || error("Empty binding with a witness")
        if complete
            conflict=(factor=factors[i].ref,inputs=copy(reads),
                variables=sort!(unique!([String(c) for f in factors[1:i] for r in f.rows for c in keys(r)])))
        else
            remainder=(factor=i,reason=:open_domain)
        end
    elseif status==4
        !complete && !isnothing(selection) || error("Invalid missing role")
        remainder=(factor=i,reason=:missing_role)
    elseif !complete
        remainder=(factor=i,reason=:open_interface)
    end
    (;rows,complete,work,reads,conflict,cursor,remainder)
end

"""A natural join on one assignment of every shared variable across all local factors.
Each row is a possible assignment. A partial input or unvisited combination
prevents the empty result from refuting the configuration.
"""
function joint_bindings(factors;distinct=Tuple{String,String}[],max_work=typemax(Int),cursor=nothing,selection=nothing)
    max_work >= 0 || throw(ArgumentError("Negative binding budget"))
    identity() = semantic_hash([[(f.ref,f.rows,f.complete,string(get(f,:guard,proven)),
        string(get(f,:kind,:sufficient)),get(f,:query,nothing)) for f in factors],distinct])
    frontier = [Dict{String,Any}()]
    start,prior_start,candidate_start = 1,1,1
    completed_rows = Dict{String,Any}[]
    if !isnothing(cursor)
        saved = cursor["state"]
        if cursor["stamp"] != semantic_hash(saved) || saved["inputs"] != identity()
            return (;rows=Dict{String,Any}[],complete=false,work=0,reads=String[],
                conflict=nothing,cursor=nothing,remainder=(factor=1,reason=:invalidated))
        end
        start,prior_start,candidate_start = saved["factor"],saved["prior"],saved["candidate"]
        frontier = [Dict{String,Any}(row) for row in saved["frontier"]]
        completed_rows = [Dict{String,Any}(row) for row in saved["rows"]]
    end
    if !isempty(factors)
        worker=NativeActionCategory.CHANNEL[]
        isnothing(worker) || return native_joint_bindings(worker,factors,distinct,max_work,identity,
            start,prior_start,candidate_start,frontier,completed_rows,selection)
        isnothing(LIVE_AUTHORITY[]) || LIVE_AUTHORITY[].frozen || error("Live joint binding without GAP")
    end
    # Standalone comparison and frozen replays have no live service.
    reads = String[]
    complete,conditional = true,false
    work = 0
    for (i,factor) in pairs(factors)
        push!(reads,factor.ref)
        guard = get(factor,:guard,proven)
        kind = get(factor,:kind,:sufficient)
        kind in (:sufficient,:total) || throw(ArgumentError("Unknown conditional effect"))
        guard == disproven && kind == :sufficient && continue
        if guard == unknown_truth
            complete,conditional = false,true
            continue
        end
        if guard == disproven
            query = get(factor,:query,nothing)
            isnothing(query) && throw(ArgumentError("A total conditional requires a scoped effect query"))
            rows = [Dict{String,Any}(query=>false)]
        else
            complete &= factor.complete
            rows = factor.rows
        end
        complete &= all(bound_row,rows)
        i < start && continue
        extended = i == start ? completed_rows : Dict{String,Any}[]
        for j in (i == start ? prior_start : 1):length(frontier)
            prior = frontier[j]
            for k in (i == start && j == prior_start ? candidate_start : 1):length(rows)
                if work == max_work
                    state = Dict("factor"=>i,"prior"=>j,"candidate"=>k,"frontier"=>frontier,"rows"=>extended,"inputs"=>identity())
                    answer = i == length(factors) && !conditional ?
                        unique(order_binding_key,filter(bound_row,extended)) : Dict{String,Any}[]
                    return (;rows=answer,complete=false,work,reads,conflict=nothing,
                        cursor=Dict("state"=>state,"stamp"=>semantic_hash(state)),remainder=(factor=i,reason=:work_limit))
                end
                work += 1
                candidate = rows[k]
                all(!haskey(prior,k) || compatible_binding(prior[k],v) for (k,v) in candidate) || continue
                # A declared, unread identity cannot witness a common member.
                # Missing columns are ordinary free variables, not null identities.
                bound_row(candidate) || continue
                row = merge(prior,candidate)
                any(haskey(row,a) && haskey(row,b) && order_binding_equal(row[a],row[b]) for (a,b) in distinct) && continue
                push!(extended,row)
            end
        end
        if isempty(extended)
            conflict = complete ? (;factor=factor.ref,inputs=copy(reads),
                variables=sort!(unique!([String(k) for f in factors[1:i] for r in f.rows for k in keys(r)]))) : nothing
            return (;rows=extended,complete,work,reads,conflict,cursor=nothing,
                remainder=complete ? nothing : (factor=i,reason=:open_domain))
        end
        frontier = unique!(order_binding_key,extended)
    end
    missing = any(any(!haskey(row,a) || !haskey(row,b) for (a,b) in distinct) for row in frontier)
    missing && filter!(r->all(haskey(r,a) && haskey(r,b) for (a,b) in distinct),frontier)
    return (;rows=conditional ? Dict{String,Any}[] : frontier,complete=complete && !missing,work,reads,
        conflict=nothing,cursor=nothing,remainder=complete && !missing ? nothing : (factor=length(factors),reason=:open_interface))
end

"""Evaluate complete local configurations separately, then compare one scoped query.

Rows within a single world must agree on shared variables. A world with an
open binding domain, an unresolved value or a local conflict retains its own
diagnosis. It cannot manufacture a counterexample to a competing world.
"""
function competing_query(worlds,query)
    answers = Dict{String,NamedTuple}()
    for world in worlds
        haskey(answers,world.ref) && throw(ArgumentError("Repeated world identity"))
        local_result = joint_bindings(world.factors;distinct=get(world,:distinct,()))
        values = unique([get(row,query,nothing) for row in local_result.rows])
        truth = if local_result.complete && length(values)==1 && only(values) isa Bool
            only(values) ? proven : disproven
        else
            unknown_truth
        end
        answers[world.ref] = (;truth,local_result)
    end
    decisions = unique(a.truth for a in Base.values(answers))
    return (;answers,consensus=length(decisions)==1 ? only(decisions) : unknown_truth)
end
