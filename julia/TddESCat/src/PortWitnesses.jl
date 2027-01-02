# Authorization is the intersection with the complete history *before*
# issue. Only the readers needed to witness the conclusion are executed as
# paid applications. Parallel explanations retain their own independent tests.
const PortPath=Vector{QuotientOption}
struct PortSelection
    approved::Int
    paths::Dict{Int,PortPath}
end
struct PortBindings
    products::Vector{PortProduct}
    total::Int
    approved::Int
    witnesses::Vector{NamedTuple}
end
Base.length(bindings::PortBindings)=bindings.total
Base.isempty(bindings::PortBindings)=iszero(bindings.total)
member_witnesses(bindings::PortBindings)=bindings.witnesses
member_witnesses(candidates)=filter(x->x.verified,candidates)

function port_precedes(a,b)
    length(a)!=length(b) && return length(a)<length(b)
    for field in (1,2),i in eachindex(a,b)
        a[i][field]!=b[i][field] && return a[i][field]<b[i][field]
    end
    false
end
function port_mask(axis)
    sensitive=axis.program[1] in (:current_kind,:click,:displacement,:from_effect)
    Int(sensitive)+2Int(is_invented_read(axis))
end
function confirmed_paths(db,product)
    root=get(db.roots,product.header,nothing)
    missing=PortSelection(0,Dict())
    isnothing(root) && return missing
    axes=port_letters(db,product,false)
    isnothing(axes) && return missing
    confirmed_paths(axes,root)
end
function confirmed_paths(axes::PortLetters,root::TrialNode)
    missing=PortSelection(0,Dict())
    cache=Dict{Tuple{Tuple,Int,TrialNode},PortSelection}()
    leaf=PortSelection(1,Dict(0=>QuotientOption[]))
    function visit(slots,lower,prior)
        if isempty(slots)
            yes,no=prior.trial
            return yes>0 && no==0 ? leaf : missing
        end
        cut,ceiling=port_limits(axes,slots,lower)
        get!(cache,(slots,cut,prior)) do
            paths=Dict{Int,PortPath}()
            approved=0
            port_steps(axes,slots,cut,ceiling) do letter,option,next
                child=trial_child(prior,letter)
                isnothing(child) && return
                suffix=visit(next,first(option),child)
                approved=Base.checked_add(approved,suffix.approved)
                for (kind,tail) in suffix.paths
                    mask=kind | port_mask(option[3])
                    path=QuotientOption[option;tail]
                    if !haskey(paths,mask) || port_precedes(path,paths[mask])
                        paths[mask]=path
                    end
                end
            end
            PortSelection(approved,paths)
        end
    end
    visit(Tuple(eachindex(axes)),0,root)
end

function verified_port_witness(db,product,path,scan)
    block=product.block
    scope,observed,relative=product.header[1:3]
    rule=QuotientRule(block.reference,QuotientAxis[q[3] for q in path],block.proof,block.answers,
                      block.unresolved,block.dependencies,block.kinds)
    binding=bind_quotient(rule,scan)
    !isnothing(binding) && binding.representative==product.row ||
        error("Stale port binding")
    identity=(scope,observed,binding.identity)
    isnothing(relative) || (identity=(identity,relative))
    yes,no=get(db,identity,no_trial)
    yes>0 && no==0 || error("Unconfirmed port witness")
    mask=foldl(|,(port_mask(a) for a in rule.axes);init=0)
    (;product.value,identity,sensitive=isodd(mask),verified=true,distinction=nothing,rule,
      reading=binding.identity,sources=rule.dependencies,invented=mask>=2)
end

function predict_port(db,rules,scan,scope,sites,observed,relative)
    products=PortProduct[]
    best=Dict{Int,Tuple{PortProduct,PortPath}}()
    approved=total=0
    filter_quotient!(rules,scan,:member) do block,choices,_,row
        product=port_product(block,choices,row,scope,observed,relative,scan.input)
        push!(products,product)
        total=Base.checked_add(total,product.size)
        selection=confirmed_paths(db,product)
        approved=Base.checked_add(approved,selection.approved)
        for (kind,path) in selection.paths
            if !haskey(best,kind) || port_precedes(path,best[kind][2])
                best[kind]=(product,path)
            end
        end
    end
    witnesses=NamedTuple[]
    if approved>0 && allequal(p.value for p in products)
        # A single program suffices unless the two required properties have
        # disjoint support. Break ties with the original program order.
        demand=reduce(|,keys(best))
        masks=haskey(best,demand) ? (demand,) : (1,2)
        selected=sort!([best[m] for m in masks];lt=(a,b)->port_precedes(a[2],b[2]))
        for (product,path) in selected
            push!(witnesses,verified_port_witness(db,product,path,scan))
        end
    end
    candidates=PortBindings(products,total,approved,witnesses)
    value=isempty(witnesses) ? -1 : first(witnesses).value
    sensitive=any(x->x.sensitive,witnesses)
    invented=any(x->x.invented,witnesses)
    (;scope,sites,candidates,observed,value,sensitive,invented,distinctions=NamedTuple[])
end
