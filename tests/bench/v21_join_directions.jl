# Replay the two finite joins used by session_guard at pre-action time.
# Canonical row order is fixed independently of Julia's hash table order.
# Identical operands can share physical work, never confirmation credit.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function measure_pair_direction(left,right,backend)
    run=@timed T.ordered_join_result(T.execute_join_backend(left,right,backend,"default"),length(left),length(right))
    return (;run.value,receipt=(;backend,ns=T.compression_ns(run),run.bytes,compile_ns=T.member_compile_ns(run),
        count=length(run.value.pairs),ordering=T.semantic_hash(run.value.pairs)))
end

function direction_problem!(evidence,stage,left,right)
    id=T.semantic_hash((;stage,left,right))
    haskey(evidence,id) && return evidence[id]
    direct,other=T.exact_join_routes(length(left),length(right))
    reference=nothing
    receipts=NamedTuple[]
    for (pass,order) in (("first",(direct,other)),("repeat",(other,direct)))
        for name in order
            isnothing(name) && continue
            r=measure_pair_direction(left,right,name)
            push!(receipts,(;pass,r.receipt...))
            isnothing(reference) && (reference=r.value)
            T.exact_join_pair_certificate(left,right,reference,r.value) || error("Missing pair witness")
            (direct=="galley" && other==name) || reference.pairs==r.value.pairs ||
                error("Different enumeration order")
        end
    end
    evidence[id]=(;id,stage,receipts,pairs=reference.pairs)
    return evidence[id]
end

function replay_join_directions(public)
    game=pinned_source(public)
    evidence=Dict{String,NamedTuple}()
    tasks=NamedTuple[]
    previous=nothing
    function prepare(q)
        q.action["id"]==0 && return
        f=last(previous.observation.frames)
        ref=previous.event["event_id"]
        ref==q.before || error("Unbound prefix")
        groups=T.color_components(f,4).groups
        shape=groups[argmin(length.(groups))]
        c=Int(last(first(shape)))
        others=filter(!=(c),sort!(unique(Int.(vec(f)))))
        pigment=isempty(others) ? c : first(others)
        role=T.effect_role((;family=:selection,basis=shape))
        reads=T.observed_relation_context(f,role.binding,ref).context.atoms
        edges=sort!(collect(keys(reads["adjacent-4"].rows)))
        ends=sort!(Tuple[(a,) for (a,b) in keys(reads["color-4"].rows) if b==pigment])
        inner=direction_problem!(evidence,"path",Tuple[(j,) for (_,j) in edges],Tuple[(i,) for (i,_) in edges])
        paths=sort!(unique!(Tuple[(edges[i][1],edges[j][2]) for (i,j) in inner.pairs]))
        outer=direction_problem!(evidence,"terminal",Tuple[(j,) for (_,j) in paths],ends)
        push!(tasks,(;ref,q.sequence,pigment,inner=inner.id,outer=outer.id))
    end
    each_receipt(public,typemax(Int);before_action=prepare) do row
        previous=row
    end
    problems=[(;v.id,v.stage,v.receipts) for v in sort!(collect(values(evidence));by=r->r.id)]
    println((;game,tasks=length(tasks),distinct=length(problems)))
    flush(stdout)
    return (;game,tasks,problems)
end

function join_directions(out,paths;version=2)
    !ispath(out) && !isempty(paths) || error("Supply a new report and original public paths")
    Base.cumulative_compile_timing(true)
    try
        run=if version==2
            @timed replay_join_directions.(paths)
        else
            @timed Base.ScopedValues.with(T.JOIN_PAIR_PROTOCOL=>version) do
                replay_join_directions.(paths)
            end
        end
        T.atomic_json(out,(;version,results=run.value,ns=T.compression_ns(run),run.bytes,compile_ns=T.member_compile_ns(run)))
    finally
        Base.cumulative_compile_timing(false)
    end
end
if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    join_directions(ARGS[2],ARGS[3:end];version=parse(Int,first(ARGS)))
end
