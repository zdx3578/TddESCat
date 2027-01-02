# An entire supported class has one relative endpoint. Keep the choices
# factored until a paid proof actually needs its individual definitions.
struct EndpointProduct
    block::QuotientBlock
    choices::QuotientChoices
    row::Int
    reference_index::Int
    header::Tuple
    value::Vector{Edit}
    size::Int
    invented::Int
end
struct EndpointBindings
    products::Vector{EndpointProduct}
    total::Int
    invented::Int
end
struct EndpointApprovals
    input::QuotientInput
    matches::Vector{Tuple{EndpointProduct,PortLetters,TrialNode}}
    total::Int
    command_read::Bool
    invented::Bool
end
Base.length(x::Union{EndpointBindings,EndpointApprovals})=x.total
Base.isempty(x::Union{EndpointBindings,EndpointApprovals})=iszero(x.total)

function predict_endpoints(db,book,scan)
    input=scan.input
    scope=quotient_scope(input)
    products=EndpointProduct[]
    matches=Tuple{EndpointProduct,PortLetters,TrialNode}[]
    # A member-relative answer and a screen-relative one can be identical
    # only after rebasing. Neither competing answer needs positive credit.
    outputs=Dict{Symbol,IdDict{Vector{Edit},Vector{Edit}}}()
    total=invented=approved=0
    conflict=used_invention=false
    command_read=true
    filter_quotient!(book,scan,:endpoint) do block,choices,reference_index,row
        reference=block.reference
        answer=block.answers[block.proof.table[block.proof.classes[row]]]
        cache=get!(IdDict{Vector{Edit},Vector{Edit}},outputs,reference)
        value=get!(cache,answer) do
            ox,oy=quotient_origin(input,reference)
            Edit[(x+ox,y+oy,a,b) for (x,y,a,b) in answer]
        end
        n=product_count(choices)
        plain=foldl(Base.checked_mul,(count(q->!is_invented_read(q[3]),c) for c in choices);init=1)
        product=EndpointProduct(block,choices,row,reference_index,(scope,reference,answer),value,n,n-plain)
        total=Base.checked_add(total,n)
        invented=Base.checked_add(invented,product.invented)
        !isempty(products) && value!=first(products).value && (conflict=true)
        push!(products,product)
        root=get(db.roots,product.header,nothing)
        isnothing(root) && return
        axes=port_letters(db,product,false)
        isnothing(axes) && return
        selection=confirmed_paths(axes,root)
        iszero(selection.approved) && return
        # Freeze the prefix roots. Later settlement replaces, never edits, them.
        push!(matches,(product,axes,root))
        approved=Base.checked_add(approved,selection.approved)
        for mask in keys(selection.paths)
            command_read &= reference===:click || isodd(mask)
            used_invention |= mask>=2
        end
    end
    candidates=EndpointBindings(products,total,invented)
    confirmed=EndpointApprovals(input,matches,approved,command_read,used_invention)
    admitted=!conflict && approved>0
    edits=admitted ? first(products).value : Edit[]
    (;candidates,confirmed,edits,admitted,conflict)
end

# Only the intersection with the frozen positive trials may be signed.
# Prune refuted suffixes but retain every distinct successful prefix, in
# exactly the same order as the explicit historical reader enumeration.
function append_approved!(out,product,axes,root)
    path=QuotientOption[]
    rejected=Set{Tuple{Tuple,Int,TrialNode}}()
    function visit(slots,lower,node)
        if isempty(slots)
            yes,no=node.trial
            yes>0 && no==0 && push_ordered_reading!(out,product.block,path,product.reference_index)
            return
        end
        cut,ceiling=port_limits(axes,slots,lower)
        key=(slots,cut,node)
        key in rejected && return
        start=length(out)
        port_steps(axes,slots,cut,ceiling) do letter,option,next
            child=trial_child(node,letter)
            isnothing(child) && return
            push!(path,option)
            visit(next,first(option),child)
            pop!(path)
        end
        start==length(out) && push!(rejected,key)
        nothing
    end
    visit(Tuple(eachindex(axes)),0,root)
end
endpoint_witnesses(confirmed)=confirmed
function endpoint_witnesses(confirmed::EndpointApprovals)
    out=OrderedReading[]
    for (product,axes,root) in confirmed.matches
        append_approved!(out,product,axes,root)
    end
    length(out)==length(confirmed) || error("Missing confirmed endpoint program")
    scan=QuotientBindingScan(confirmed.input)
    items=NamedTuple[]
    for rule in ordered_readings(out)
        candidate=instantiate_quotient(rule,scan)
        isnothing(candidate) && error("Stale endpoint binding")
        push!(items,candidate)
    end
    items
end

endpoint_command_read(x::EndpointApprovals)=x.command_read
endpoint_command_read(items)=all(items) do item
    item.rule.reference===:click || any(axis->isodd(port_mask(axis)),item.rule.axes)
end
endpoint_invented(x::EndpointApprovals)=x.invented
endpoint_invented(items)=any(item->any(is_invented_read,item.rule.axes),items)

function settle_endpoint_trials!(learning,candidates::EndpointBindings,actual)
    count_quotient!(learning,:invented_candidates,candidates.invented)
    isempty(candidates) && return
    settle_trial_products!(learning.trials,candidates.products,actual) do product,valid
        count_quotient!(learning,valid ? :confirmations : :refutations,product.size)
    end
    nothing
end
function settle_endpoint_trials!(learning,candidates,actual)
    count_quotient!(learning,:invented_candidates,
        count(item->any(is_invented_read,item.rule.axes),candidates))
    for candidate in candidates
        old=get(learning.trials,candidate.identity,no_trial)
        valid=candidate.result==actual
        learning.trials[candidate.identity]=(old[1]+Int(valid),old[2]+Int(!valid))
        count_quotient!(learning,valid ? :confirmations : :refutations)
    end
    nothing
end
