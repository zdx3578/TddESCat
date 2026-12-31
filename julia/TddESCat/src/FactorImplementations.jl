# One use may have independently established implementations. Only an
# entire path for this definition AND this parent version can justify it.
const EDIT_ARCHIVE=SPACE*"proofs/"

editor_use(schema,rule)="relation-use/"*T.semantic_hash((schema,rule.definition,rule.prior))

function implementation(item,invalid)
    !hasproperty(item,:alternatives) && return live(item,invalid) ? item : nothing
    item.usage in invalid && return nothing
    selected=Base.structdiff(item,(;alternatives=nothing))
    for path in Iterators.flatten(((selected,),Iterators.reverse(item.alternatives)))
        path.usage==item.usage || error("Crossed editor proofs")
        live(path,invalid) || continue
        last_rule=last(path.chain)
        path.seal==T.semantic_hash((path.usage,last_rule.id,path.portable,path.support,path.roots)) ||
            error("Changed implementation evidence")
        return path
    end
    nothing
end

function editor_publication!(k,book,schema,portable,rule,ancestor,support)
    usage=editor_use(schema,rule)
    chain=isnothing(ancestor) ? NamedTuple[] : copy(ancestor.chain)
    push!(chain,rule)
    previous=isnothing(ancestor) ? String[] : ancestor.support
    # Path-specific callers and all ancestors are bound here. A losing
    # path cannot silently borrow a different path's sources or holdout.
    deps=unique(String[schema;support;previous;rule.parents;rule.id;rule.definition;
        rule.lineage;rule.definitions;portable isa Bool ? String[] : [T.semantic_hash(portable)]])
    invalid=k.dependencies.invalid
    isdisjoint(deps,invalid) && isdisjoint(rule.roots,invalid) || return nothing
    reads=setdiff(unique([deps;rule.roots]),[rule.id])
    T.register_consumer!(k.dependencies,rule.id,(;kind=:relation_edit,
        rule.definition,rule.through,rule.prior);reads)
    rule.id in invalid && return nothing
    latest=get(book.stats,EDITS*schema,nothing)
    matching=!isnothing(latest) && get(latest,:usage,nothing)==usage
    earlier=matching ? latest : get(book.stats,EDIT_ARCHIVE*usage,nothing)
    alternatives=NamedTuple[]
    if !isnothing(earlier)
        append!(alternatives,earlier.alternatives)
        push!(alternatives,Base.structdiff(earlier,(;alternatives=nothing)))
    end
    path_ids=String[last(p.chain).id for p in alternatives]
    rule.id in path_ids && error("Repeated editor proof")
    push!(path_ids,rule.id)
    required=String[schema,rule.definition]
    isnothing(rule.prior) || push!(required,rule.prior)
    proof_paths=Vector{String}[sort!(unique(setdiff([p.support;p.roots],[usage]))) for p in alternatives]
    push!(proof_paths,sort!(unique([deps;rule.roots])))
    origin=(;kind=:relation_use,schema,rule.definition,rule.prior,proof_paths)
    T.register_consumer!(k.dependencies,usage,origin;reads=required)
    usage in invalid && return nothing
    if !matching && !isnothing(latest) && hasproperty(latest,:usage)
        # Superseded definitions remain auditable. Their proofs are never
        # considered alternatives to the newly published definition.
        book.stats[EDIT_ARCHIVE*latest.usage]=latest
        delete!(book.stats,EDIT_ARCHIVE*usage)
    end
    push!(deps,usage)
    seal=T.semantic_hash((usage,rule.id,portable,deps,rule.roots))
    book.stats[EDITS*schema]=(;chain,rule.through,rule.roots,support=deps,usage,portable,seal,alternatives)
    if portable!==false
        registry=get(book.stats,PUBLISHED,(;schemas=String[]))
        book.stats[PUBLISHED]=(;schemas=unique([registry.schemas;schema]))
    end
    (;usage,path_ids,portable)
end

# The re-bound producer is slot two of the new parent. Other positive
# operands retain their order while skipping the original selected slot.
# Negative operands refer only to predecessor input frames.
function portable_inputs(step,witness)
    ext=step.extension
    (isnothing(ext) || isempty(ext.ports)) && return true
    view=witness.holdout.sample.view
    n=length(view.headers)-length(ext.ports)
    n>=3 && isodd(n) && view.phase=="before" && view.complete &&
        all(==(1),view.headers) && view.roles==collect(eachindex(view.headers)) &&
        hasproperty(step,:index) && allunique(ext.ports) || return false
    width=(n+3)÷2
    slot=step.index
    2<=slot<=width || return false
    relocate(i)=i<=1 || i>slot ? i : i==slot ? 2 : i+1
    ports=Tuple{Int,Int}[]
    for (a,b) in ext.ports
        a!=b && all(i->i isa Int && !iszero(i) && i<=width,(a,b)) || return false
        push!(ports,(relocate(a),relocate(b)))
    end
    for t in (witness.training...,witness.holdout)
        hasproperty(t,:raw) && length(t.raw)==width || return false
        u=t.sample.view
        base=mask_view((;images=t.raw),slot)
        base.inputs==u.inputs[1:n] || return false
        for (j,port) in pairs(ext.ports)
            if minimum(port)>0
                reading(nothing,Int[],0,t.raw,port)==u.inputs[n+j] || return false
            elseif minimum(port)<=-(t.at÷2)
                return false
            end
        end
    end
    (;version=1,phase="before",width,ports)
end
