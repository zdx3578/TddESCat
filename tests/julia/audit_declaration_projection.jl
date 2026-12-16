# Retrospective check of the projection on original sealed dispatch chunks.
# It measures body counts at the chunk boundary, not time saved in a new game.
using TddESCat
const T=TddESCat
const FIELDS=(:definition,:definition_version,:semantic_digest,:qualification,:query_ref,:before_ref,
    :action,:operand,:window,:phase,:predicate,:semantics,:channel,:context,:guard,:holds,:value,:reads,
    :port,:source_slice,:binding,:numeric_scope,:expression,:relation_reads,:definition_reads)
const NAMES=Set(string.(FIELDS))

function inspect_projection(projected,lazy)
    votes=[(;claims=projected)]
    declarations=lazy ? T.forecast_claims(votes) : [q for f in votes for q in f.claims]
    reads=String[]
    composition=T.append_forecast_reads!(reads,declarations)
    return (;reads,composition,definitions=collect(T.claim_definitions(declarations)),
        references=collect(T.claim_references(declarations)))
end

function replay_chunk(rows,memory)
    # Never join separate ports, guards or typed readers. Withdrawals are already
    # excluded from the historical dispatch. Branch boundaries can split a class.
    groups=Dict{Tuple,Vector{Int}}()
    queries=NamedTuple[]
    for (i,r) in enumerate(rows)
        @assert keys(r)==NAMES
        q=NamedTuple{FIELDS}(Tuple(r[string(k)] for k in FIELDS))
        # Parsed read vectors hold strings with erased element type. Restore
        # the same typed, ordered evidence used by the online projection.
        push!(queries,merge(q,(reads=String.(q.reads),definition_reads=String.(q.definition_reads))))
        if q.expression isa AbstractDict && keys(q.expression)==Set(("code","ports","guard")) &&
                q.value isa Union{Int,Nothing}
            group=(q.definition_version,q.port,q.channel,q.predicate,q.semantics)
            push!(get!(Vector{Int},groups,group),i)
        end
    end
    previous=collect(eachindex(queries))
    projected=T.ProjectedClaims()
    for idx in sort!(collect(values(groups));by=first)
        length(idx)>1 || continue
        inputs=Tuple{Union{Int,Nothing},String}[(queries[i].value,queries[i].guard) for i in idx]
        plan=T.discover_projection!(memory,inputs)
        2length(plan.leaders)<=length(idx) || continue
        for (k,i) in enumerate(idx)
            previous[i]=idx[plan.leaders[plan.slots[k]]]
        end
        push!(projected.programs,(;plan.columns,plan.transferred,plan.refinements,verified=length(inputs)))
    end
    for (i,q) in enumerate(queries)
        if previous[i]==i
            push!(projected,q)
        else
            a=T.DeclarationAlias(q.definition,q.qualification,q.query_ref,q.expression,q.reads,q.definition_reads)
            T.append_alias!(projected,projected.slots[previous[i]],a)
        end
        @assert isequal(projected[i],q)
    end
    summary=T.declaration_summary([(;claims=projected)])
    @assert length(queries)==length(projected)==length(projected.bodies)+summary.aliases
    @assert T.ranking_disagreement([(;claims=projected)])==T.query_disagreement(queries,q->q.definition,String)
    function snapshot(claims)
        item=(;action=first(claims).action,chosen=nothing,reason="receipt",
            forecasts=[(;claims,choice=nothing,qualification=nothing)])
        return only(T.receipt_action_item(item).forecasts).claims
    end
    original=snapshot(queries)
    fast=snapshot(projected)
    @assert length(fast)==length(original) && all(isequal(a,b) for (a,b) in zip(fast,original))
    direct=T.projected_receipt_claims(projected,IdDict())
    templates=isnothing(direct) ? length(queries) : length(direct.templates)
    @assert inspect_projection(projected,false)==inspect_projection(projected,true)
    eager_bytes=@allocated inspect_projection(projected,false)
    lazy_bytes=@allocated inspect_projection(projected,true)
    return merge(summary,(;logical=length(queries),bodies=length(projected.bodies),templates,eager_bytes,lazy_bytes))
end

function replay(store,inventory,name,memory)
    function read_indexed(folder)
        path=joinpath(store.public_dir,folder,name)
        T.content_hash_file(path)==inventory["public/$folder/$name"] || error("Source digest mismatch")
        return T.read_json(path)
    end
    decision=read_indexed("decisions")
    digest=read_indexed("commands")["dispatch"]["decision_sha256"]
    @assert digest==inventory["public/decisions/$name"]
    stats=NamedTuple[]
    for chunk in T.effect_declarations_storage(decision)["chunks"]
        bytes=transcode(T.CodecZlib.ZlibDecompressor,T.read_blob(store,chunk["sha256"]))
        @assert length(bytes)==chunk["bytes"]
        rows=T.decode_declarations(bytes,chunk)
        @assert length(rows)==chunk["count"]
        push!(stats,replay_chunk(rows,memory))
    end
    fields=(:logical,:bodies,:aliases,:programs,:verified,:refinements,:transferred,:usage,:templates,
        :eager_bytes,:lazy_bytes)
    totals=(;(k=>sum(getproperty.(stats,k)) for k in fields)...)
    @assert totals.logical==length(read_indexed("checks")["effect_query_checks"])
    println(T.JSON.json((;name,digest,chunks=length(stats),totals...)))
    flush(stdout)
end

store=T.RunStore(ARGS[1])
inventory=Dict(f["path"]=>f["sha256"] for f in T.read_json(joinpath(ARGS[1],"artifact-index.json"))["files"])
memory=T.DeclarationProjectionMemory()
for name in ARGS[2:end]
    replay(store,inventory,name,memory)
end
