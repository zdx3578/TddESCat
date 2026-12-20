"""Invert a labelled extent over a finite, three-valued before-frame.

A row identifies one complete binding. Unknown readings never certify an
exclusion. Costs belong to shared inputs, not to independent predicate names.
"""
function inverse_extent(rows,labels;bindings=collect(eachindex(rows)),dependencies=nothing,
                        costs=nothing,max_work=typemax(Int))
    length(rows)==length(labels)==length(bindings) || throw(DimensionMismatch("Extent binding count"))
    width=isempty(rows) ? 0 : length(first(rows))
    all(r->length(r)==width && all(v->v isa Truth,r),rows) && all(v->v isa Truth,labels) ||
        throw(ArgumentError("Expected one three-valued reading per column"))
    deps=isnothing(dependencies) ? [[i] for i in 1:width] : dependencies
    length(deps)==width && max_work>=0 || throw(ArgumentError("Invalid extent budget or dependencies"))
    price(k)=isnothing(costs) ? 1 : costs[k]
    all(k->strict_integer(price(k)) && price(k)>=0,Iterators.flatten(deps)) ||
        throw(ArgumentError("Expected non-negative integer costs"))
    positive=findall(==(proven),labels)
    negative=findall(==(disproven),labels)
    unlabelled=findall(==(unknown_truth),labels)
    certain=[j for j in 1:width if all(i->rows[i][j]==proven,positive)]
    possible=[j for j in 1:width if all(i->rows[i][j]!=disproven,positive)]
    exclusions=[(;row=i,certain=[j for j in certain if rows[i][j]==disproven],
        possible=[j for j in possible if rows[i][j]!=proven]) for i in negative]
    alternatives=NamedTuple[]
    work=0
    function result(status;witness=nothing)
        sort!(alternatives;by=a->(a.cost,length(a.selected),Tuple(a.selected)))
        return (;status,witness,positive,negative,unlabelled,certain,possible,exclusions,alternatives,work)
    end
    isempty(positive) && return result("no_positive_support")
    known=Dict(order_binding_key(bindings[i])=>i for i in positive)
    for i in negative
        j=get(known,order_binding_key(bindings[i]),nothing)
        isnothing(j) || return result("label_conflict";witness=[j,i])
    end
    impossible=findfirst(e->isempty(e.possible),exclusions)
    if !isnothing(impossible)
        complete=Dict(Tuple(rows[i])=>i for i in positive if unknown_truth ∉ rows[i])
        for i in negative
            j=get(complete,Tuple(rows[i]),nothing)
            isnothing(j) || return result("missing_distinction";witness=[j,i])
        end
        return result("language_gap";witness=[exclusions[impossible].row])
    end
    pending=findfirst(e->isempty(e.certain),exclusions)
    isnothing(pending) || return result("missing_read";witness=[exclusions[pending].row])
    clauses=minimal_guard_clauses([e.certain for e in exclusions])
    visited=Set{Tuple}()
    function extend(chosen)
        key=Tuple(chosen)
        key in visited && return true
        work>=max_work && return false
        push!(visited,key)
        work+=1
        any(a->issubset(a.selected,chosen),alternatives) && return true
        need=findfirst(c->isdisjoint(c,chosen),clauses)
        if isnothing(need)
            grade_minimal_guard(chosen,clauses) || return true
            deletion=[(;column=j,row=first(e.row for e in exclusions if intersect(e.certain,chosen)==[j])) for j in chosen]
            inputs=unique([k for j in chosen for k in deps[j]])
            cost=sum(price(k) for k in inputs;init=0)
            push!(alternatives,(;selected=collect(chosen),deletion,inputs,cost))
            return true
        end
        paid=Set(k for j in chosen for k in deps[j])
        incremental(j)=sum(price(k) for k in setdiff(deps[j],paid);init=0)
        for j in sort!(collect(clauses[need]);by=j->(incremental(j),j))
            extend(union(chosen,BitSet([j]))) || return false
        end
        return true
    end
    return result(extend(BitSet()) ? "covered" : "work_limit")
end

# A new truth set can expand the positive conjunction language even if it
# cannot split a single old equivalence class. Try only columns that vary
# among positives. Every proposal is replayed by the compiled relation.
function derive_extent_columns(rows,labels,proof;bindings=collect(eachindex(rows)))
    proof.status=="language_gap" || return NamedTuple[]
    labelled=[proof.positive;proof.negative]
    columns=[j for j in eachindex(first(rows)) if all(i->rows[i][j]!=unknown_truth,labelled) &&
        !allequal(rows[i][j] for i in proof.positive)]
    answers=NamedTuple[]
    for (k,a) in enumerate(columns), b in @view columns[k+1:end]
        hits=[unknown_truth in (r[a],r[b]) ? nothing : count(==(proven),(r[a],r[b])) for r in rows]
        all(i->hits[i]>0,proof.positive) || continue
        for op in ("either","exactly_one")
            matches(i)=op=="either" ? hits[i]>0 : hits[i]==1
            all(i->matches(i)==(labels[i]==proven),labelled) || continue
            # At equal observed truth sets keep both definitions, since an
            # unseen double contact can still separate their predictions.
            push!(answers,(;op,columns=[a,b],values=hits,reads=bindings,
                growth=(information=false,expressiveness=true),old_counterexample=proof.witness))
        end
    end
    return answers
end
