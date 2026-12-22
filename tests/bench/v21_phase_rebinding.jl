# Paired retrieval on the original query domain. Keep the same projection
# language, source multiplicity, click binding and six-axis verification.
include("v21_order_transfer.jl")

function direct_order(role,rows,plan)
    # Current action outcomes are unavailable. Compare closed pre-action
    # extensions, the contact relation and the relative time context.
    keys=map(plan.observed) do i
        r=rows[i].role
        match=map(T.ASSOCIATION_AXES) do axis
            x,y=role.axes[axis],r.axes[axis]
            T.order_finite(x) && T.order_finite(y) && x.known==y.known
        end
        (!all(match),!(match[3] && match[5]),!match[4],!match[2],!match[6],-count(identity,match))
    end
    return (;order=sortperm(keys))
end

function measure_proposal(library,role,code,index,vector)
    plan=T.transfer_plan(library,role.key)
    rows=get(library.rows,role.key,())
    inspection=Ref{NamedTuple}()
    run=@timed begin
        ranking=vector ? T.propose_phase_roles(index,role,plan.bindings) : direct_order(role,rows,plan)
        answer=T.transfer_proposal(library,role,code;proposal=ranking,inspection)
        (;ranking,answer)
    end
    (;answer,ranking)=run.value
    active=Set(i for h in answer.hypotheses if isempty(h.withdrawn) for i in h.hits)
    first_read=findfirst(k->plan.observed[k] in active,ranking.order)
    proof=(;run.time,run.gctime,run.bytes,inspection[]...,first_read,
        ties=vector ? ranking.groups : Int[],unbindings=get(ranking,:unbindings,0),
        scalar_products=get(ranking,:comparisons,0),order=ranking.order,scores=get(ranking,:scores,nothing))
    return (;answer,proof)
end

function phase_fold(io,path,limit,training,config)
    library=T.order_transfer_library(pinned_source(path),training)
    index=T.RolePhaseIndex(config)
    build=@timed begin
        for rows in values(library.rows),row in rows
            !isnothing(row.value) && T.index_phase_role!(index,row)
        end
    end
    step=0
    function propose(q)
        trials=NamedTuple[]
        for role in q.roles
            step+=1
            key=role.key
            plan=T.transfer_plan(library,key)
            isempty(plan.observed) && continue
            run(vector)=measure_proposal(library,role,q.action["id"],index,vector)
            exact,phase=isodd(step) ? (run(false),run(true)) : reverse((run(true),run(false)))
            exact.answer==phase.answer || error("Role proposal changed an inspected answer")
            push!(trials,(;key,role.site,n=length(plan.observed),exact=exact.proof,phase=phase.proof))
        end
        proposal=T.propose_order_transfer(library,q)
        println(io,T.JSON.json((;q.root,q.game,q.before,q.action,trials)))
        flush(io)
        return proposal
    end
    receive(p,rows)=T.review_order_transfer!(library,p,rows)
    result=visit_order_prefix(path,limit;propose,receive)
    return (;result...,build=(;build.time,build.gctime,build.bytes),words=length(index.space.words))
end

function phase_transfer(file,limit,paths)
    !ispath(file) && length(paths)>1 || error("Expected new FILE LIMIT PUBLIC_DIR...")
    config=TOML.parsefile(joinpath(ROOT,"config/v21_role_vectors.toml"))["symbols"]
    sources=order_sources(paths,limit)
    open(file,"w") do io
        for path in paths
            target=T.order_game(pinned_source(path))
            training=Iterators.flatten(rs for (g,rs) in sources if T.order_game(g)!=target)
            result=phase_fold(io,path,limit,training,config)
            println(T.JSON.json(result))
            flush(stdout)
        end
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && phase_transfer(ARGS[1],parse(Int,ARGS[2]),ARGS[3:end])
