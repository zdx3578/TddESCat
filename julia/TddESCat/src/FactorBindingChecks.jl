# Two-parent masking admits a universal equivalence check. The application
# still owns its parents, training roots, holdouts and admissible phase.
function binding_input(a,b,view,output,ports)
    (;headers,roles)=a.holdout.sample.view
    view.phase=="before" && view.complete && view.headers==headers && view.roles==roles &&
        all(==(1),headers) && output===1 && view.domain[2]===1 &&
        allunique(ports) && all(i->1<=i<=length(headers),ports) || error("Changed binding interface")
    inputs=BitVector[T.execute_relation(w.replacement,view,output) for w in (a,b)]
    append!(inputs,view.inputs[ports])
    merge(view,(;inputs,roles=collect(eachindex(inputs)),headers=fill(output,length(inputs))))
end

# Discovery of a missing read is itself a paid search. Try a visible
# operand only when it refines the current quotient on some observation.
# Exposing a third operand drops the two-port completeness guarantee.
struct BindingRead
    kind::Symbol
    origin::String
    job::NamedTuple
end

function T.search_step!(k,s,e::BindingRead)
    j=e.job
    s.phase===:after && s.prefix==e.origin && live(j,k.dependencies.invalid) &&
        issubset(j.roots,s.permissions) && max(j.a.settled,j.b.settled)<=s.at ||
        throw(ArgumentError("Unpaid binding extension"))
    before=fibre_check(binding_examples(j.a,j.b,j.ports))
    !isempty(before.conflicts) || error("No missing distinction")
    key=T.semantic_hash((j.id,s.build,s.catalog,j.ports,before.conflicts))
    checked=0
    for i in eachindex(j.a.holdout.sample.view.headers)
        i in j.ports && continue
        checked+=1
        after=fibre_check(binding_examples(j.a,j.b,[j.ports;i]))
        after.checked>before.checked || continue
        return (;key,j.ports,before,after,checked,role=i)
    end
    (;key,j.ports,before,after=before,checked,role=nothing)
end

function binding_agreement(values)
    isempty(values) && return 0
    agree=typemax(UInt32)
    left=T.binding_projection(first(values),1:32)
    for bits in unique(values)
        if !isnothing(N.CHANNEL[])
            right=T.binding_projection(bits,1:32)
            actual=N.equalize([(Int(x),Int(y)) for (x,y) in zip(left,right)])
            actual==(left .== right) || error("Incorrect equalizer")
        end
        agree&=~(first(values) ⊻ bits)
    end
    Int(agree)
end

# Keep the whole minimum layer as certificates. Sharing is scoped to
# result evaluation; syntax and rejected alternatives remain addressable.
function binding_candidates(j,examples,programs)
    (;a,b,ports)=j
    samples=[e.sample for e in examples]
    exact=isempty(ports)
    target=exact ? T.binding_target(samples) : nothing
    exact && target.state!=:constructed && error("Inconsistent binding")
    complete=fibre_check(examples)
    isempty(complete.conflicts) || error("Lost Boolean obstruction")
    values=UInt32[]
    owners=Int[]
    graphs=Vector{NamedTuple}[]
    classes=Vector{Int}[]
    representatives=Dict{UInt32,Int}()
    adapters=T.relation_adapters(first(samples).view.headers,1)
    for program in programs
        bits=exact ? T.check_binding(program;adapters) : zero(UInt32)
        exact && push!(values,bits)
        all(s->T.execute_relation(program,s.view,1;adapters)==s.truth,samples) ||
            error("Unverified training program")
        graph=inline_binding(a,b,program,ports)
        # Re-execute every substitution, including aliases. A holdout
        # can reject an alternative but cannot add to the target.
        for r in (a,b), t in r.training
            T.execute_relation(graph,t.sample.view,1)==t.sample.truth || error("Invalid binding substitution")
        end
        if !all(r->T.execute_relation(graph,r.holdout.sample.view,1)==r.holdout.sample.truth,(a,b))
            push!(owners,0)
            continue
        end
        owner=findfirst(==(graph),graphs)
        if isnothing(owner)
            push!(graphs,graph)
            owner=length(graphs)
        end
        push!(owners,owner)
        key=exact ? bits : UInt32(owner)
        cls=get!(representatives,key) do
            push!(classes,Int[])
            length(classes)
        end
        owner in classes[cls] || push!(classes[cls],owner)
    end
    # A fixed pair of parents may yield identical inlined graphs from
    # distinct abstract inputs. Use the image only after verifying it.
    exact && length(classes)>1 && length(graphs)==1 && (classes=[[1]])
    kept=unique(UInt32[bits for (bits,owner) in zip(values,owners) if owner>0])
    splits=exact ? T.binding_splits(kept) : NamedTuple[]
    agreement=exact ? binding_agreement(kept) : nothing
    language=exact ? T.BINDING_LANGUAGE : nothing
    certificate=(;language,ports,target,complete,values=Int.(values),owners,classes,splits,agreement)
    (;certificate,graphs)
end

function representative(graphs,indices)
    argmin(i->(length(graphs[i]),i),indices)
end
