# A signed issue sees one current command. Settlement receives only the
# corresponding public result and its independent confirmation group.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../../scripts/v22_revision_clients.jl"))

function close_trial(k,sequence,restore)
    T.verify_revision_tasks(k) || error("Unverified ledger")
    if restore
        k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        T.verify_revision_tasks(k) || error("Unverified checkpoint")
    end
    history=T.revision_history(k,8)
    ledger=history.fibre
    root=T.fibre_root(ledger,k.dependencies.invalid)
    isnothing(root) && return (;root,retired=0,withdrawn=0,selective=NamedTuple[],pool=length(ledger.pool))
    support=ledger.proofs[root]
    grants=[r.call for batches in values(ledger.batches) for b in batches for r in b.paid]
    variants=NamedTuple[]
    tested=Set{String}()
    for (_,records) in sort!(collect(ledger.batches);by=first)
        for b in records
            isnothing(b.child) && continue
            b.event in tested && continue
            push!(tested,b.event)
            branch=deepcopy(k.dependencies)
            T.invalidate_dependents!(branch,[b.event])
            root ∉ branch.invalid && b.child in branch.invalid || error("Nonlocal or incomplete removal")
            dropped=sort!([id for id in keys(ledger.sources) if id in branch.invalid && id ∉ k.dependencies.invalid])
            kept=sort!([id for id in keys(ledger.sources) if id ∉ branch.invalid])
            for (id,p) in ledger.sources
                affected=b.event in p.roots
                affected==(id in branch.invalid) || error("Missing or extra affected generator")
            end
            push!(variants,(;b.event,dropped,kept))
        end
    end
    # Check both upstream supports independently. This local trial is
    # discarded afterwards. Neither withdrawal can change a future trial.
    for proof in support
        branch=deepcopy(k.dependencies)
        T.invalidate_dependents!(branch,[proof.test])
        issubset(keys(ledger.sources),branch.invalid) && issubset(grants,branch.invalid) ||
            error("A paid child survived a withdrawn teaching witness")
    end
    (;root,retired=length(ledger.sources),withdrawn=length(grants),selective=variants,pool=length(ledger.pool))
end

function main()
    k=history=obs=issued=nothing
    seq=0
    review=false
    for line in eachline(stdin)
        q=T.parse_json(line)
        op=q["op"]
        exact(xs...)=Set(keys(q))==Set(("op",xs...))
        if op in ("start","start-policy")
            review=op=="start-policy"
            exact("sequence","event","visible","teachers") && isnothing(k) || error("Repeated start")
            seq=q["sequence"]
            k=T.OnlineKnowledge()
            history=G.History()
            obs,_=response(q["visible"],Dict("id"=>0))
            G.begin!(history,q["event"],last(obs.frames))
            source=isempty(q["teachers"]) ? nothing : T.install_fibre_teachers!(k,q["teachers"],seq)
            out=(;ready=history.before,source)
        elseif op=="reset"
            exact("sequence","event","visible") && !isnothing(k) && isnothing(issued) &&
                q["sequence"]==seq+1 || error("Unpaid or late reset")
            seq=q["sequence"]
            obs,_=response(q["visible"],Dict("id"=>0))
            history=G.History()
            G.begin!(history,q["event"],last(obs.frames))
            out=(;ready=history.before)
        elseif op=="issue"
            exact("sequence","command") && isnothing(issued) && q["sequence"]==seq+1 ||
                error("Changed pre-action inputs")
            cmd=Tuple(q["command"])
            first(cmd) in obs.available_actions || error("Unavailable command")
            seq+=1
            N.begin_dispatch!()
            ticket=obligations(k,history,obs,cmd,seq)
            review && (ticket["step_review_version"]=1)
            plan=T.freeze_generated_methods(k,last(obs.frames),history.before,cmd,seq;decision_record=ticket,version=8)
            T.check_method_permission(k.dependencies,plan,history.before,cmd)
            issued=(;ticket,plan)
            out=issued
        elseif op=="pay"
            exact("event","group","visible") && !isnothing(issued) || error("Unissued payment")
            (;plan,ticket)=issued
            event=q["event"]
            after,blob=response(q["visible"],ticket["action"])
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>plan.before,"sequence"=>seq,
                "action"=>ticket["action"],"response_blob"=>blob,"completion"=>"confirmed")
            clients=payment!(k,history,obs,after,entry,ticket)
            paid=collect_answers!(k,plan,obs,after,event,q["group"],ticket,clients)
            out=(;paid,clients...)
            obs=after
            issued=nothing
        elseif op=="close"
            exact("restore") && !isnothing(k) && isnothing(issued) || error("Unsettled close")
            out=close_trial(k,seq,q["restore"])
            k=obs=history=nothing
        else
            error("Unsupported worker task")
        end
        println(stdout,T.JSON.json(out))
        flush(stdout)
    end
    isnothing(k) && isnothing(issued) || error("Outstanding transaction")
end

N.with_backend(N.contract()) do
    main()
end
