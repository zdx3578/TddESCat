# Finite, closed-world subproblems only. A refusal by a partial checker
# is never sufficient to add a cut to the parent's search.
mutable struct DiscoveryWork
    remaining::Int
    used::Int
    function DiscoveryWork(limit)
        positive_integer(limit) || throw(ArgumentError("Invalid discovery work limit"))
        new(limit,0)
    end
end

function discovery_step!(work)
    iszero(work.remaining) && return false
    work.remaining-=1
    work.used+=1
    return true
end

"""Find a joint assignment in finite extensional relations. Port numbers
may repeat. Test support against the same assignment at every occurrence."""
function section_assignment(domains,tables,work)
    incident=[Int[] for _ in domains]
    for (k,table) in pairs(tables)
        isempty(table.allowed) && return :conflict
        for i in unique(table.ports)
            push!(incident[i],k)
        end
    end
    order=sortperm(collect(eachindex(domains));by=i->(length(domains[i]),-length(incident[i]),i))
    chosen=Dict{Int,Any}()
    supported(t)=any(t.allowed) do row
        all(j->!haskey(chosen,t.ports[j]) || isequal(chosen[t.ports[j]],row[j]),eachindex(row))
    end
    function visit(k)
        k>length(order) && return Any[chosen[i] for i in eachindex(domains)]
        i=order[k]
        for value in domains[i]
            discovery_step!(work) || return :work_limit
            chosen[i]=value
            if all(j->supported(tables[j]),incident[i])
                answer=visit(k+1)
                answer===:conflict || return answer
            end
            delete!(chosen,i)
        end
        return :conflict
    end
    return visit(1)
end

"""Delete one constraint at a time. An interrupted deletion cannot certify
a minimal core. Domains remain fixed throughout the replay."""
function section_core(domains,tables,work)
    core=collect(eachindex(tables))
    deletion=NamedTuple[]
    for k in eachindex(tables)
        reduced=filter(!=(k),core)
        trial=section_assignment(domains,tables[reduced],work)
        trial===:work_limit && return nothing
        if trial===:conflict
            core=reduced
        else
            push!(deletion,(;omitted=k,assignment=trial))
        end
    end
    # The surviving certificates are still valid after deleting other rows.
    # Number them in the returned core, not in an unavailable working table.
    return (;core,deletion=[(;omitted=i,d.assignment) for (i,d) in enumerate(deletion)])
end

# Enumerate by a still-uncovered clause, retaining equal-cost alternatives
# until the deterministic tie break has been checked.
# A shared input has a single price even when several derived reads need it.
# The private cost still includes each read's own projection / combination.
function section_dependencies(reads)
    prices=Dict{String,BigInt}()
    for read in reads, (id,price) in get(read,:inputs,())
        id isa AbstractString && !isempty(id) && strict_integer(price) && price>=0 ||
            throw(ArgumentError("Invalid shared input price"))
        get!(prices,id,big(price))==price || throw(ArgumentError("Inconsistent shared input price"))
    end
    return prices
end

# Both generation_question and read_generation_inputs have checked that
# the sum of *all* private and shared prices fits in Int. A cover pays
# each at most once. Use the already numbered resources on this path.
function read_cover_cost(selected,costs::Vector{Int},reads::Vector{Vector{Int}},prices::Vector{Int})
    cost=sum(i->costs[i],selected;init=0)
    isempty(prices) && return cost
    paid=BitSet()
    for i in selected, id in reads[i]
        if !(id in paid)
            push!(paid,id)
            cost+=prices[id]
        end
    end
    return cost
end

function read_cover_cost(selected,costs,reads,prices)
    cost=sum(i->big(costs[i]),selected;init=big(0))
    if !isempty(prices)
        paid=Set{String}()
        for i in selected, (id,_) in get(reads[i],:inputs,())
            id in paid && continue
            push!(paid,id)
            cost+=prices[id]
        end
    end
    return cost
end

function minimum_read_cover(cuts,costs,work;reads=(),prices=section_dependencies(reads),execution=nothing)
    isnothing(execution) || check_generation_run(execution,cuts,costs,reads,prices)
    visited=Set{BitSet}()
    best=nothing
    function extend(selected)
        selected in visited && return true
        discovery_step!(work) || return false
        push!(visited,selected)
        cost=read_cover_cost(selected,costs,reads,prices)
        key=(cost,length(selected),Tuple(selected))
        !isnothing(best) && key>=best && return true
        missing=filter(row->isdisjoint(selected,row),cuts)
        if isempty(missing)
            best=key
            return true
        end
        branches=argmin(length,missing)
        if !isnothing(execution)
            branches=generate_read_extensions!(execution,selected,missing,branches)
            if branches isa ClosedReadExtension
                # This key is exact. No child state or recursive call is
                # created, including in a slice with one unit left.
                solved=(cost+branches.charge,length(selected)+1,Tuple(union(selected,BitSet([branches.port]))))
                (isnothing(best) || solved<best) && (best=solved)
                return true
            end
        end
        return all(i->extend(union(selected,BitSet([i]))),branches)
    end
    extend(BitSet()) || return nothing
    return Int[last(best)...]
end

"""Select compatible answers and the cheapest sufficient extra reads.
A table has ports and allowed rows. A read has a values vector and integral
cost. Only total functions of the frozen public key are admissible. Empty
tables mean explicit prohibition, incomplete tables leave the result open."""
function discover_section(domains,tables;public_keys=collect(eachindex(domains)),summaries=public_keys,
                          reads=(),max_work=100000,work=DiscoveryWork(max_work))
    n=length(domains)
    length(public_keys)==length(summaries)==n || throw(DimensionMismatch("Input scope"))
    rounds=NamedTuple[]
    result(status;selected=Int[],assignment=nothing)=(;status,selected,assignment,rounds,work=work.used)
    n>0 || return result(:empty_domain)
    any(unresolved_mapping_value,public_keys) && return result(:unreadable_input)
    any(unresolved_mapping_value,summaries) && return result(:unreadable_input)
    any(d->any(unresolved_mapping_value,d),domains) && return result(:incomplete)
    fixed=NamedTuple[]
    for (i,t) in enumerate(tables)
        get(t,:complete,true)===true || return result(:incomplete)
        all(j->strict_integer(j) && 1<=j<=n,t.ports) || throw(ArgumentError("Unknown relation port"))
        all(row->length(row)==length(t.ports),t.allowed) || throw(DimensionMismatch("Relation row"))
        any(row->any(unresolved_mapping_value,row),t.allowed) && return result(:incomplete)
        push!(fixed,(;kind=:relation,index=i,t.ports,t.allowed))
    end
    function readable(values)
        length(values)==n && !any(unresolved_mapping_value,values) || return false
        seen=Dict{Any,Any}()
        return all(i->isequal(get!(seen,public_keys[i],values[i]),values[i]),1:n)
    end
    readable(summaries) || return result(:inconsistent_summary)
    all(r->strict_integer(r.cost) && r.cost>=0,reads) || throw(ArgumentError("Invalid read cost"))
    prices=section_dependencies(reads)
    eligible=findall(r->readable(r.values) && get(r,:updatable,true)===true,collect(reads))
    equalities=NamedTuple[]
    # Only equal summaries can induce a new constraint. Do not form a
    # Cartesian product over unrelated calls.
    peers=Dict{Any,Vector{Int}}()
    for i in n:-1:1
        push!(get!(peers,summaries[i],Int[]),i)
    end
    for i in 1:n, j in Iterators.reverse(peers[summaries[i]])
        i<j || continue
        breakers=BitSet(k for k in eligible if !isequal(reads[k].values[i],reads[k].values[j]))
        eq=(;kind=:equality,ports=(i,j),allowed=[(v,v) for v in intersect(domains[i],domains[j])],breakers)
        push!(isequal(public_keys[i],public_keys[j]) ? fixed : equalities,eq)
    end
    cuts=BitSet[]
    while true
        selected=minimum_read_cover(cuts,[r.cost for r in reads],work;reads,prices)
        isnothing(selected) && return result(:work_limit)
        active=[fixed;filter(t->isdisjoint(selected,t.breakers),equalities)]
        assignment=section_assignment(domains,active,work)
        assignment===:work_limit && return result(:work_limit)
        if assignment!==:conflict
            all(t->any(row->all(i->isequal(assignment[t.ports[i]],row[i]),eachindex(row)),t.allowed),active) ||
                error("Section failed reconstruction on the original ports")
            return result(:solved;selected,assignment)
        end
        failure=section_core(domains,active,work)
        isnothing(failure) && return result(:work_limit)
        core=active[failure.core]
        cut=BitSet()
        for t in core
            t.kind==:equality && union!(cut,t.breakers)
        end
        push!(rounds,(;selected,core,failure.deletion,cut=collect(cut)))
        if isempty(cut)
            return result(any(i->i>length(fixed),failure.core) ? :insufficient_reads : :fixed_conflict)
        end
        push!(cuts,cut)
    end
end

"""For a purported local transformation, produce the smallest-by-deletion
joint probe that no declared global binding realizes. Values are actual
port assignments, including event/role keys when required by the caller."""
function joint_probe(bindings,proposed;complete=true,max_work=100000)
    complete || return (;status=:incomplete)
    isempty(proposed) && return (;status=:empty_domain)
    all(r->length(r)==length(proposed),bindings) || throw(DimensionMismatch("Binding ports"))
    any(unresolved_mapping_value,proposed) && return (;status=:incomplete)
    domains=[unique(Any[proposed[j],(row[j] for row in bindings)...]) for j in eachindex(proposed)]
    tables=NamedTuple[(;ports=Tuple(eachindex(proposed)),allowed=bindings)]
    append!(tables,[(;ports=(i,),allowed=[(v,)]) for (i,v) in enumerate(proposed)])
    solution=discover_section(domains,tables;max_work)
    solution.status==:fixed_conflict || return solution
    ports=sort!([t.index-1 for t in only(solution.rounds).core if t.index>1])
    return (;status=:excluded,ports,requested=Tuple(proposed[i] for i in ports),
        admissible=unique([Tuple(row[i] for i in ports) for row in bindings]),solution)
end

"""Close finite tests under all supplied one-hole contexts, in breadth-first
order. Both left and right insertions are ordinary maps on the fragment
domain. Keep missing entries open, never use them as observed differences."""
function contextual_closure(tests,contexts;max_depth=nothing,max_work=100000,work=DiscoveryWork(max_work))
    isnothing(max_depth) || (strict_integer(max_depth) && max_depth>=0) || throw(ArgumentError("Invalid context depth"))
    isempty(tests) && return (;status=:empty_domain)
    n=length(first(tests))
    n>0 || return (;status=:empty_domain)
    all(t->length(t)==n,tests) && all(c->length(c.image)==n,contexts) ||
        throw(DimensionMismatch("Context domain"))
    queue=NamedTuple[]
    seen=Set{Tuple}()
    pending=NamedTuple[]
    function enqueue(test,path,values)
        key=Tuple(values)
        key in seen && return
        push!(seen,key)
        push!(queue,(;test,path,values=key))
    end
    for (k,test) in pairs(tests)
        enqueue(k,Int[],test)
    end
    splits=NamedTuple[]
    classes=ones(Int,n)
    result(status)=(;status,classes,splits,pending,tests=queue,work=work.used)
    for q in queue
        groups=Dict{Tuple,Int}()
        first_in=Dict{Int,Int}()
        updated=similar(classes)
        for i in 1:n
            discovery_step!(work) || return result(:work_limit)
            value=q.values[i]
            if unresolved_mapping_value(value)
                push!(pending,(;q.test,q.path,fragment=i))
                updated[i]=get!(groups,(false,i),length(groups)+1)
                continue
            end
            key=(true,classes[i],value)
            if !haskey(groups,key)
                j=get!(first_in,classes[i],i)
                if j!=i
                    push!(splits,(;left=j,right=i,q.test,q.path,answers=(q.values[j],value)))
                end
            end
            updated[i]=get!(groups,key,length(groups)+1)
        end
        classes=updated
        !isnothing(max_depth) && length(q.path)>=max_depth && continue
        for (k,c) in pairs(contexts)
            discovery_step!(work) || return result(:work_limit)
            # Precomposition inserts the new hole nearest the argument.
            values=map(c.image) do j
                unresolved_mapping_value(j) && return nothing
                strict_integer(j) && 1<=j<=n || throw(ArgumentError("Unknown context target"))
                return q.values[j]
            end
            enqueue(q.test,[k;q.path],values)
        end
    end
    return result(!isempty(pending) ? :incomplete : isnothing(max_depth) ? :closed : :bounded)
end

# A complete relation is already an enumeration of every admissible
# assignment. Minimize the mixed projection directly, without reconstructing
# a Cartesian domain. A retained column must have a private witness row.
function finite_role_probe(bindings,mixed)
    all(r->length(r)==length(mixed),bindings) || throw(DimensionMismatch("Binding ports"))
    any(r->any(unresolved_mapping_value,r),bindings) && return nothing
    differences=[count(i->!isequal(row[i],mixed[i]),eachindex(mixed)) for row in bindings]
    any(iszero,differences) && return nothing
    ports=Int[]
    deletion=NamedTuple[(;omitted=1,assignment=mixed)]
    for i in eachindex(mixed)
        witness=findfirst(j->differences[j]==1 && !isequal(bindings[j][i],mixed[i]),eachindex(bindings))
        if isnothing(witness)
            for j in eachindex(bindings)
                differences[j]-=!isequal(bindings[j][i],mixed[i])
            end
        else
            push!(ports,i)
            push!(deletion,(;omitted=length(ports)+1,assignment=bindings[witness]))
        end
    end
    requested=Tuple(mixed[i] for i in ports)
    admissible=unique([Tuple(row[i] for i in ports) for row in bindings])
    requested ∉ admissible || error("A role projection lost the exclusion")
    return (;bindings,mixed,ports,requested,admissible,deletion)
end

"""A mixed projection can pass every single-port check and still be
impossible under the declared joint geometry. Do not identify a mover
or count an unread role as a wrong prediction."""
function role_probe_obligation(geometry,bindings)
    viable=filter(c->c.forecast!="outside_entry_scope",geometry.cases)
    length(viable)>1 || return nothing
    origins=sort!(unique(getproperty.(viable,:origin)))
    length(origins)>1 || return nothing
    pending=(;origins,reason="indistinguishable_or_unread",probe=nothing)
    (isnothing(bindings) || isempty(bindings) || isempty(first(bindings))) && return pending
    # Preserve the full declared binding relation, including outside-entry
    # cases. A prohibition on a subrelation is not a global obstruction.
    width=length(first(bindings))
    all(r->length(r)==width,bindings) || throw(DimensionMismatch("Binding ports"))
    any(r->any(unresolved_mapping_value,r),bindings) && return merge(pending,(reason="incomplete",))
    realized=Set(bindings)
    position=findfirst(r->first(r)==first(origins),bindings)
    isnothing(position) && return pending
    first_binding=bindings[position]
    for rival in bindings
        first(rival)==first(origins) && continue
        first(rival) in origins || continue
        for i in 2:length(rival)
            rival[i]==first_binding[i] && continue
            mixed=Base.setindex(first_binding,rival[i],i)
            mixed in realized && continue
            probe=finite_role_probe(bindings,mixed)
            isnothing(probe) && return pending
            return (;origins,reason="joint_port_conflict",probe)
        end
    end
    return pending
end

"""Solve singleton answer constraints by counterexample refinement.
Each cut is a real conflict of two calls. The optimum for the accumulated
cuts is a lower bound until all original calls pass the final partition.
No quadratic equality table is constructed for identical background cells."""
function separate_readings(rows,ports;work=DiscoveryWork(100000),generator=nothing)
    cuts=BitSet[]
    witnesses=NamedTuple[]
    prices=section_dependencies(ports)
    costs=[p.cost for p in ports]
    all(c->strict_integer(c) && c>=0,costs) || throw(ArgumentError("Invalid reading price"))
    result(status,selected=Int[])=(;status,selected,witnesses,work=work.used)
    isempty(rows) && return result(:empty_domain)
    # Check totality and the same-public-input law before using any read.
    seen=Dict{Any,Int}()
    for (i,r) in pairs(rows)
        length(r.values)==length(ports) || throw(DimensionMismatch("Read ports"))
        any(unresolved_mapping_value,(r.public_key,r.summary,r.answer,r.values...)) &&
            return result(:incomplete)
        j=get!(seen,r.public_key,i)
        (rows[j].summary,rows[j].values)==(r.summary,r.values) || return result(:inconsistent_summary)
    end
    plan=isnothing(generator) ? nothing : prepare_generation_pass(generator,ports,costs)
    while true
        selected=isnothing(plan) ? minimum_read_cover(cuts,costs,work;reads=ports,prices) :
            generated_read_cover!(plan,cuts,work)
        isnothing(selected) && return result(:work_limit)
        empty!(seen)
        conflict=nothing
        for (i,r) in pairs(rows)
            key=(r.summary,Tuple(r.values[j] for j in selected))
            left=get!(seen,key,i)
            if !isequal(rows[left].answer,r.answer)
                conflict=(left,i)
                break
            end
        end
        isnothing(conflict) && return result(:solved,selected)
        a,b=rows[first(conflict)],rows[last(conflict)]
        reads=[(;p...,values=[a.values[i],b.values[i]]) for (i,p) in pairs(ports)]
        section=discover_section([[a.answer],[b.answer]],();public_keys=[a.public_key,b.public_key],
            summaries=[a.summary,b.summary],reads,work)
        section.status==:work_limit && return result(:work_limit)
        round=only(section.rounds)
        push!(witnesses,(;conflict,selected,round.cut,round.deletion))
        section.status==:solved || return result(section.status)
        push!(cuts,BitSet(round.cut))
    end
end
