# Proposal construction must not write to the live ledger. The dispatch
# ticket freezes the resulting purposes, including their original bindings.
function joint_workspace(k)
    constructions=(;search_events=Dict{String,NamedTuple}(),search_frontiers=Dict{String,NamedTuple}())
    (;constructions,k.dependencies,joint_cache=Dict{String,NamedTuple}())
end

function joint_proof(k,e,prior,rows)
    length(e.bindings)==length(rows) && allunique(e.bindings) &&
        all(!isempty,e.bindings) || throw(ArgumentError("Unbound joint sources"))
    solve()=witnessed_joint_refinements(e.columns,e.choices;bindings=e.bindings,limit=e.limit,resume=prior)
    # Only completed numerical proofs have no source-bound cursor. Never
    # reuse a query, a cost, or permission from another occurrence.
    (!hasproperty(k,:joint_cache) || !isnothing(prior)) && return solve()
    key=semantic_hash((e.columns,rows,e.limit))
    cache=k.joint_cache
    haskey(cache,key) && return deepcopy(cache[key])
    proof=solve()
    isnothing(proof.cursor) && (cache[key]=deepcopy(proof))
    proof
end

# Use raw coordinates for both training and lookup. Integer class numbers
# are private to the finite projection and never stand for a query value.
function joint_diagram(e,key;restricted=false)
    blocks=Dict{Tuple,Vector{Int}}()
    for i in eachindex(e.choices)
        point=Tuple(e.columns[j][i] for j in key)
        push!(get!(Vector{Int},blocks,point),i)
    end
    # Give a dense label to each *whole* allowed set after intersection,
    # not to each original row. An empty label may occur away from the
    # current fibre only in the restricted case.
    labels=Dict{Tuple,Int}()
    table=Vector{Int}[]
    answers=zeros(Int,length(e.choices))
    for block in sort!(collect(values(blocks));by=first)
        options=sort!(collect(common_choices(e.choices,block)))
        isempty(options) && !restricted && error("Joint projection lost an obligation")
        label=get!(labels,Tuple(options)) do
            push!(table,options)
            length(table)
        end
        for i in block
            answers[i]=label
        end
    end
    query=e.query[key]
    request=(;columns=e.columns[key],answers,query)
    (;key,table,request)
end

function joint_images(e,keys;restricted=false)
    diagrams=[joint_diagram(e,key;restricted) for key in keys]
    # Use the same finite image, preimage, colift and back-substitution
    # service for every layer, including keys with no coordinates.
    goal_authority_active()
    proofs=NativeActionCategory.structure_factors!(NativeActionCategory.CHANNEL[],
        (d.request for d in diagrams))
    map(diagrams,proofs) do d,p
        isnothing(p.conflict) && p.factor[p.projection]==d.request.answers ||
            error("Permission factor failed to reconstruct its source")
        options=isempty(p.support) ? Int[] : d.table[p.value]
        (;d.key,p.support,options)
    end
end

function query_factor(e,proof)
    images=NamedTuple[]
    answer(scope,need;options=Int[],core=Int[])=
        (;scope,need,options,core,images)
    (!isempty(proof.unread) || !isempty(proof.missing) || isempty(e.choices)) &&
        return answer("unknown","evidence")
    if proof.status=="complete"
        append!(images,joint_images(e,proof.minimal))
        any(i->isempty(i.support),images) && return answer("unknown","transfer")
        options=sort!(unique!(Int[v for image in images for v in image.options]))
        return answer("global",length(options)==1 ? "verify" : "distinguish";options)
    end
    proof.status in ("inseparable","inconsistent_row") || return answer("unknown","evidence")
    append!(images,joint_images(e,[collect(eachindex(e.columns))];restricted=true))
    (;support,options)=only(images)
    isempty(support) && return answer("unknown","transfer")
    if isempty(options)
        core=joint_obstruction(e.choices,support)
        return answer("conflict",length(core)==1 ? "operation" : "reading";core)
    end
    # Only this fibre is licensed. The global failure remains in proof.
    answer("local",length(options)==1 ? "verify" : "distinguish";options)
end
