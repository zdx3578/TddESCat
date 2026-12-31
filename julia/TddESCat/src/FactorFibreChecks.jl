# Inspect every affected fibre on a teaching set. Keep one contradictory
# pair per fibre, in original observation order, not every pair of rows.
function fibre_check(examples)
    classes=Dict{Set{Tuple},Int}()
    labels=Dict{Tuple,Int}()
    firstrows=Int[]
    reported=BitSet()
    members=Tuple{Int,Int}[]
    answers=Int[]
    projection=Int[]
    conflicts=Vector{Tuple{Int,Int}}[]
    for (j,e) in pairs(examples)
        (;view,truth,output)=e.sample
        T.relation_example(view,output,truth)
        output==1 && all(==(1),view.headers) || throw(ArgumentError("Unknown fibre domain"))
        rows=Tuple[Tuple(v[i] for v in view.inputs) for i in eachindex(truth)]
        support=get!(classes,Set{Tuple}(rows),length(classes)+1)
        for (i,r) in pairs(rows)
            push!(members,(j,i))
            push!(answers,Int(truth[i]))
            id=get!(labels,(support,r),length(labels)+1)
            push!(projection,id)
            id>length(firstrows) && push!(firstrows,length(members))
            a=firstrows[id]
            if answers[a]!=last(answers) && id ∉ reported
                push!(reported,id)
                push!(conflicts,[members[a],(j,i)])
            end
        end
    end
    T.goal_authority_active()
    source=(;columns=[projection],answers,query=[last(projection)])
    proof=only(N.structure_factors!(N.CHANNEL[],[source]))
    verified=isnothing(proof.conflict) ? Tuple{Int,Int}[] : members[collect(proof.conflict)]
    verified==(isempty(conflicts) ? Tuple{Int,Int}[] : first(conflicts)) &&
        proof.projection==projection &&
        (!isempty(conflicts) || proof.factor[projection]==answers) ||
        error("Unverified teaching fibres")
    (;checked=length(labels),conflicts)
end

# Refinement never merges two fibres. If an old contradictory pair
# remains together it is still the earliest witness in its new fibre.
# Splitting unrelated rows cannot discharge a request.
split_core(before,after)=after.checked>before.checked && !issubset(before.conflicts,after.conflicts)

# A read may be blocked only on the same visible data, source version
# and exact set of obligations. A new paid example changes the key.
function observation_key(s,sites,examples,ports)
    rows=[(x.at,sort!(unique(x.roots)),x.raw,x.sample.view.inputs,x.sample.truth) for x in examples]
    T.semantic_hash((s.anchor,s.build,s.catalog,sites,rows,ports))
end

function revise_columns(examples,columns)
    length(columns)==length(examples) || error("Partial reconstruction of paid members")
    NamedTuple[merge(t,(;sample=T.relation_example(refine_view(t.sample.view,[c]),1,t.sample.truth)))
        for (t,c) in zip(examples,columns)]
end

# Find one separating read without generating the cross product of
# ports. The first conflict may have no such read. In that case the
# remaining fibres still have their own obligations.
function revising_read(d,examples,sites,limit)
    before=fibre_check(examples)
    scanned=0
    for core in before.conflicts
        result=separating_port(d,examples,sites,core,limit)
        scanned+=result.scanned
        port=result.port
        isnothing(port) && continue
        columns=BitVector[reading(d,sites,t.at÷2,t.raw,port) for t in examples]
        length(unique(columns[j][i] for (j,i) in core))==2 || error("Lost separating read")
        after=fibre_check(revise_columns(examples,columns))
        return (;port,scanned,columns,before,after)
    end
    (;port=nothing,scanned,columns=BitVector[],before,after=before)
end
