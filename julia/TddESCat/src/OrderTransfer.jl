# A transferable reader carries no action licence. A separate source is a
# game family, never a distinct event name or an additional session.
const REBINDING_OUTCOMES=(:retained,:partial,:replaced)

struct OrderTransferLibrary
    target::String
    rows::Dict{String,Vector{NamedTuple}}
    plans::Dict{String,NamedTuple}
    revoked::Dict{String,Set{String}}
    pending::Dict{String,String}
    settled::Dict{String,NamedTuple}
end

function order_transfer_library(target,training;invalid=Set{Tuple{String,String}}())
    rows=Dict{String,Vector{NamedTuple}}()
    seen=Dict{Tuple{String,Pixel},NamedTuple}()
    for r in training
        order_game(r.game)!=order_game(target) || throw(ArgumentError("Target game in transfer training"))
        (r.game,r.event) in invalid && continue
        any(id->(r.game,id) in invalid,Iterators.flatten(((r.before,),r.role.reads,r.role.history))) && continue
        !isnothing(r.value) && r.value ∉ REBINDING_OUTCOMES && error("Unbound role answer")
        # Different bindings from one action stay together for every split.
        semantic_hash((r.role.kind,r.role.shape,r.role.point))==r.role.key || error("Changed source binding")
        address=(r.root,r.role.site)
        if haskey(seen,address)
            prior=seen[address]
            prior.value==r.value && prior.role.key==r.role.key &&
                all(k->order_material(prior.role.axes[k])==order_material(r.role.axes[k]),ASSOCIATION_AXES) ||
                error("Inconsistent repeated role reading")
            continue
        end
        seen[address]=r
        family=get!(Vector{NamedTuple},rows,r.role.key)
        if !isempty(family)
            first_role=first(family).role
            r.role.kind==first_role.kind && r.role.point==first_role.point && r.role.shape==first_role.shape ||
                error("Reused role key for a different template")
        end
        push!(family,r)
    end
    for records in values(rows)
        sort!(records;by=r->(r.root,r.role.site))
    end
    return OrderTransferLibrary(target,rows,Dict(),Dict(),Dict(),Dict())
end

# Learn all inclusion-minimal columns on source games only. Missing values
# may block certification. No unobserved endpoint contributes a negative row.
function transfer_plan(library,key)
    get!(library.plans,key) do
        rows=get(library.rows,key,())
        n=length(rows)
        observed=findall(r->!isnothing(r.value),rows)
        columns=Vector{Vector{Union{Nothing,Int}}}()
        classes=NamedTuple[]
        for axis in ASSOCIATION_AXES
            ids=Dict{Vector{String},Int}()
            values=OrderValue[]
            index=Int[]
            column=Union{Nothing,Int}[]
            unknown=nothing
            for i in observed
                v=rows[i].role.axes[axis]
                v.definition==REBINDING_VIEWS[axis] && v.domain==REBINDING_SCHEMA*String(axis) ||
                    error("Unsupported role dimension")
                if order_finite(v)
                    id=get!(ids,v.known) do
                        push!(values,v)
                        length(values)
                    end
                    push!(column,id)
                    push!(index,id)
                else
                    axis==:mechanism && isempty(v.known) && isnothing(v.possible) ||
                        error("Unrecognized open role support")
                    if isnothing(unknown)
                        push!(values,v)
                        unknown=length(values)
                    end
                    push!(column,nothing)
                    push!(index,unknown)
                end
            end
            push!(columns,column)
            push!(classes,(;values,index))
        end
        choices=[Set([String(rows[i].value)]) for i in observed]
        bindings=[(rows[i].root,rows[i].role.site) for i in observed]
        result=witnessed_joint_refinements(columns,choices;bindings)
        # A column with open bounds cannot license a match. A robust
        # separation in the remaining vocabulary can still suggest a test.
        selected=result.status in ("complete","missing_read") ? result.minimal : Vector{Int}[]
        return (;n,observed,bindings,result,selected,classes)
    end
end

# Each axis is evaluated on the very same binding. Never manufacture a
# joint row by selecting different peers for different dimensions.
function rebinding_comparison(a,b)
    a.key==b.key && a.shape==b.shape && a.point==b.point && a.kind==b.kind ||
        throw(ArgumentError("Unrelated roles or click origins"))
    return map(ASSOCIATION_AXES) do axis
        compare_dimension_scopes(a.axes[axis],b.axes[axis]).relation
    end
end

function transfer_proposal(library,role,code;proposal=nothing,inspection=nothing)
    plan=transfer_plan(library,role.key)
    rows=get(library.rows,role.key,())
    if !isempty(rows)
        source=first(rows).role
        role.kind==source.kind && role.point==source.point && role.shape==source.shape ||
            throw(ArgumentError("Unrelated role in transfer"))
    end
    compatible=Int[]
    exact=Int[]
    signatures=Dict{NTuple{6,Symbol},Int}()
    # A binding is proposed for the current query only. Missing mechanism
    # history remains open even when all five visible inputs coincide.
    groups=[Int[] for _ in plan.selected]
    # Compare a closed reading once, even when repeated by many roles.
    # Reassemble by row position, preserving multiplicities and conflicts.
    comparisons=map(1:6) do axis
        [compare_dimension_scopes(v,role.axes[axis]).relation for v in plan.classes[axis].values]
    end
    positions=isnothing(proposal) ? eachindex(plan.observed) : proposal.order
    if !isnothing(proposal)
        isperm(positions) && length(positions)==length(plan.observed) || error("Lost a transfer candidate")
    end
    for position in positions
        i=plan.observed[position]
        relations=ntuple(k->comparisons[k][plan.classes[k].index[position]],6)
        signatures[relations]=get(signatures,relations,0)+1
        all(==(:equivalent),relations) && push!(exact,i)
        any(x->x in (:strictly_coarser,:incomparable),relations) && continue
        push!(compatible,i)
        for (j,key) in enumerate(plan.selected)
            all(k->relations[k]==:equivalent,key) && push!(groups[j],i)
        end
    end
    if !isnothing(inspection)
        firsts=Set(first(g) for g in groups if !isempty(g))
        inspection[]=(;first_joint=isempty(compatible) ? nothing : first(compatible),
            first_projection=findfirst(k->plan.observed[k] in firsts,positions),
            first_eligible=findfirst(k->plan.observed[k] in compatible,positions))
    end
    if !isnothing(proposal)
        sort!(exact)
        sort!(compatible)
        foreach(sort!,groups)
    end
    subjects=sort!(collect(signatures);by=first)
    counts=[(;axes=collect(keys),n) for (keys,n) in subjects]
    hypotheses=NamedTuple[]
    for (key,hits) in zip(plan.selected,groups)
        isempty(hits) && continue
        answers=unique([rows[i].value for i in hits])
        length(answers)==1 || error("Conflicting projection admitted")
        value=only(answers)
        roots=sort!(unique([rows[i].root for i in hits]))
        games=sort!(unique([order_game(rows[i].game) for i in hits]))
        inputs=[role.axes[k].known for k in key]
        address=semantic_hash((library.target,code,role.key,key,inputs,String(value)))
        withdrawn=sort!(collect(get(library.revoked,address,Set{String}())))
        push!(hypotheses,(;key,hits,roots,games,address,value,withdrawn))
    end
    proposals=unique([h.value for h in hypotheses if isempty(h.withdrawn)])
    status=isempty(plan.observed) ? :no_source : isempty(compatible) ? :no_joint_match :
        isempty(plan.selected) ? :unresolved : isempty(hypotheses) ? :missing_binding :
        isempty(proposals) ? :withdrawn : length(proposals)>1 ? :conflict : :probe
    expected=status==:probe ? only(proposals) : nothing
    return (;role.key,role.site,plan.n,observed=length(plan.observed),comparisons=length.(comparisons),counts,compatible,exact,
        separation=plan.result.status,minimal=plan.selected,hypotheses,expected,status)
end

function propose_order_transfer(library,request)
    request.game==library.target || error("Unbound target game")
    haskey(library.settled,request.root) && error("Order trial already settled")
    code=request.action["id"]
    proposals=[transfer_proposal(library,role,code) for role in request.roles]
    frozen=(;request.root,request.game,request.before,request.action,proposals)
    seal=content_hash(JSON.json(frozen))
    get!(library.pending,request.root,seal)==seal || error("Changed open trial")
    return frozen
end

function review_order_transfer!(library,proposal,rows)
    length(proposal.proposals)==length(rows) && proposal.game==library.target ||
        error("Missing pre-action proposal")
    seal=content_hash(JSON.json(proposal))
    answers=semantic_hash([(r.root,r.before,r.game,r.action,r.event,r.role.key,r.role.site,
        isnothing(r.value) ? nothing : String(r.value)) for r in rows])
    if haskey(library.settled,proposal.root)
        prior=library.settled[proposal.root]
        prior.seal==seal && prior.answers==answers || error("Changed settled order trial")
        return deepcopy(prior.reviews)
    end
    get(library.pending,proposal.root,nothing)==seal || error("Unregistered or changed role forecast")
    reviews=NamedTuple[]
    for (p,r) in zip(proposal.proposals,rows)
        r.event==first(rows).event && (isnothing(r.value) || r.value in REBINDING_OUTCOMES) ||
            error("Mixed event or unknown endpoint")
        r.root==proposal.root && r.before==proposal.before && r.game==proposal.game &&
            r.action==proposal.action && p.site==r.role.site && p.key==r.role.key ||
            error("Role claim moved to another event")
        result=isnothing(r.value) ? :unread : isnothing(p.expected) ? :abstain :
            p.expected==r.value ? :agreement : :conflict
        # Every directly contradicted reading loses this local binding.
        # Other target games, hypotheses, commands and uses stay independent.
        withdraw=[h.address for h in p.hypotheses if !isnothing(r.value) &&
            isempty(h.withdrawn) && h.value!=r.value]
        push!(reviews,(;r.event,r.value,result,withdraw))
    end
    # No sibling in the same raw action may read an early settlement.
    for review in reviews, address in review.withdraw
        push!(get!(Set{String},library.revoked,address),review.event)
    end
    library.settled[proposal.root]=(;seal,answers,reviews=deepcopy(reviews))
    delete!(library.pending,proposal.root)
    return reviews
end
