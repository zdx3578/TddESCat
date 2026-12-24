# Only read the confirmed frames named by paid requests. A withdrawal
# cannot consume a host ticket and cannot supply a new training example.
include("v21_member_terms.jl")

function exercise_profile(base,d,target)
    subjects=Dict(d=>target)
    profile(context)=MT.observed_neighbor_profile((;context,subjects),d)
    initial=profile(base)
    isnothing(initial) && error("No initial public profile")
    edges=base.atoms["adjacent-$d"]
    colors=base.atoms["color-$d"]
    neighbors=sort!([v for (u,v) in keys(edges.rows) if u==target])
    length(neighbors)==initial.roles || error("Unexpected component multiplicity")
    function remove(ref)
        probe=MT.member_reference_clone(base)
        profile(probe)==initial || error("Clone did not preserve the active proof")
        MT.withdraw_relation_premises!(probe,[ref])
        answer=profile(probe)
        MT.restore_relation_premises!(probe,[ref])
        restored=profile(probe)
        restored==initial && isempty(probe.withdrawn) || error("Failed to reopen the original scope")
        return (;ref,answer,reopened=MT.semantic_hash(restored))
    end
    firstcolor=nothing
    edge=nothing
    if !isempty(neighbors)
        v=first(neighbors)
        edge=remove(edges.rows[(target,v)])
        key=minimum(r for r in keys(colors.rows) if first(r)==v)
        firstcolor=remove(colors.rows[key])
    end
    sibling=base.atoms[d==4 ? "color-8" : "color-4"]
    cuts=(;event=remove(base.scope.frame_ref),edge,firstcolor,
        palette=remove(colors.completion_ref),adjacency=remove(edges.completion_ref),
        independent=remove(sibling.completion_ref))
    restored=profile(MT.member_reference_clone(base))
    restored==initial && isempty(base.withdrawn) || error("Withdrawal escaped the detached trial")
    return (;initial,cuts,restored)
end

function profile_withdrawals(public,output)
    ispath(output) && error("Output already exists")
    store=MT.RunStore(public)
    _,calls=member_terms(public)
    records=NamedTuple[]
    lookup=Dict{Tuple,Int}()
    frames=Dict{Tuple,MT.RelationEvaluation}()
    bindings=Int[]
    for (index,row) in pairs(calls)
        x=row["input"]
        scope=Tuple(x["scope"])
        d=only(n for n in (4,8) if Set(x["rights"])==Set(["adjacent-$n","color-$n"]))
        target=x["target"]
        code=get!(lookup,(scope,d,target)) do
            base=get!(frames,scope) do
                term_context(store,x)
            end
            result=exercise_profile(base,d,target)
            push!(records,(;scope,d,target,index,result...))
            return length(records)
        end
        push!(bindings,code)
    end
    MT.atomic_json(output,(;bindings,records))
    println((;calls=length(calls),frames=length(frames),distinct=length(records)))
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && profile_withdrawals(ARGS...)
