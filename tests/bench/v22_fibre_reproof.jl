# Archive-only reversal, once between source use and a genuinely separate stream.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../../scripts/v22_revision_clients.jl"))

function ancestor_cut!(k,sequence)
    h=T.revision_history(k,8)
    f=h.fibre
    old=T.fibre_root(f,k.dependencies.invalid)
    isnothing(old) && error("Missing prior method")
    lessons=f.proofs[old]
    evidence=last(lessons).test
    support=first(lessons).roots
    original=sort!(collect(keys(f.sources)))
    calls=[x.call for records in values(f.batches) for row in records for x in row.paid]
    stale=length(intersect(calls,k.dependencies.invalid))
    !isempty(calls) && length(f.roots)==1 && length(original)>1 || error("Prior lineage not paid")
    index=k.dependencies
    T.verify_revision_tasks(k) || error("Invalid before removal")
    T.invalidate_dependents!(index,[evidence])
    all(x->x in index.invalid,original) && all(x->x in index.invalid,calls) &&
        isnothing(T.fibre_root(f,index.invalid)) && isdisjoint(support,index.invalid) ||
        error("Wrong revocation boundary")
    refused=false
    try
        T.publish_fibres!(index,f,lessons,2sequence+1)
    catch e
        e isa ArgumentError || rethrow()
        refused=true
    end
    refused && only(f.roots)==old || error("Revoked evidence republished")
    T.verify_revision_tasks(k) || error("Unverified removal")
    (;old,evidence,original,stale,refused,sequence,calls=length(calls),
       retained=first(lessons).test,surviving=count(t->isdisjoint(t.roots,index.invalid),f.pool))
end

function receipt_recovery(k,sequence)
    T.verify_revision_tasks(k) || error("Unverified state after restoration")
    k=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    T.verify_revision_tasks(k) || error("Lost restoration at restart")
    index=k.dependencies
    f=T.revision_history(k,8).fibre
    current=T.fibre_root(f,index.invalid)
    previous=first(f.roots)
    old=last(f.proofs[previous]).test
    if isnothing(current)
        previous in index.invalid && old in index.invalid && length(f.roots)==1 &&
            all(i->i in index.invalid,keys(f.sources)) || error("Old authority returned")
        retired=[x.call for records in values(f.batches) for row in records for x in row.paid]
        all(i->i in index.invalid,retired) || error("Old payment reactivated")
        candidates=[row for row in f.pool if isdisjoint(row.roots,index.invalid)]
        pairs=independent=0
        for i in eachindex(candidates), j in 1:i-1
            a,b=candidates[i],candidates[j]
            a.role==b.role && continue
            pairs+=1
            independent+=isdisjoint(a.roots,b.roots)
        end
        return (;status="blocked",sequence,previous,old,retired=length(retired),
            pairs,independent,eligible=length(candidates))
    end
    length(f.roots)==2 && current!=previous &&
        previous in index.invalid && old in index.invalid ||
        error("No independent new source")
    original=String[]
    descendants=Set([current])
    for (key,batches) in f.batches
        for b in batches
            if first(key)==current
                isnothing(b.child) || push!(descendants,b.child)
            else
                isnothing(b.child) || b.child in index.invalid || error("Former offspring reactivated")
                append!(original,[r.call for r in b.paid])
            end
        end
    end
    renewed=[x.call for (key,batches) in f.batches if first(key)==current for b in batches for x in b.paid]
    all(i->i in index.invalid,original) && isdisjoint(original,renewed) &&
        isdisjoint(descendants,index.invalid) &&
        all(i->old ∉ f.sources[i].roots,descendants) || error("Unlicensed resumption")
    teachers=f.proofs[current]
    for t in teachers
        trial=deepcopy(index)
        T.invalidate_dependents!(trial,[t.test])
        issubset(descendants,trial.invalid) && issubset(renewed,trial.invalid) ||
            error("New source survives a withdrawn witness")
    end
    (;status="renewed",current,previous,old,teachers=[t.test for t in teachers],scopes=sort!(collect(descendants)),
       retired=length(original),paid=length(renewed),sequence)
end

function replenish!(held,k,seq)
    T.verify_revision_tasks(k) && T.verify_revision_tasks(held) || error("Changed teachers")
    incoming=T.revision_history(k,8).fibre
    history=T.revision_history(held,8)
    saved=history.fibre
    existing=only(saved.roots)
    a,b=saved.proofs[existing]
    invalid=held.dependencies.invalid
    existing in invalid && b.test in invalid && isdisjoint(a.roots,invalid) &&
        isempty(incoming.roots) && !isempty(incoming.pool) || error("Ineligible transfer")
    for (i,t) in enumerate(incoming.pool)
        t.role==b.role && isdisjoint(a.roots,t.roots) && isdisjoint(t.roots,invalid) || continue
        lessons=NamedTuple[a,t]
        models=T.fibre_teacher.(lessons)
        sample=vcat((T.FibreInvention.facts(x.probe,x.actual) for x in models)...)
        root=T.FibreInvention.solve(sample)
        all(x->T.FibreInvention.invoke(root,x.probe).value==x.actual,models) || continue
        source=T.publish_fibres!(held.dependencies,saved,lessons,2seq+1)
        held.constructions.method_tasks[T.REVISION_HISTORY]=merge(history,(;sequence=seq))
        T.verify_revision_tasks(held) || error("Unverified substitute authority")
        return (;source,sequence=seq,position=i,pool=length(incoming.pool),t.test)
    end
    error("No alternate verified identity")
end

# Same pre-outcome request after disabling precisely the renewed source.
# The main branch and any ordinary reader are left untouched.
function without(k,frame,plan,ticket)
    h=T.revision_history(k,8)
    history=h.fibre
    isempty(history.roots) && return nothing
    length(history.roots)==2 || return nothing
    root=last(history.roots)
    invalid=union(k.dependencies.invalid,[root])
    p=h.previous
    ready=!isnothing(p) && p.event==plan.before && size(frame)==p.size &&
        h.sequence+1==plan.sequence && first(plan.command) ∉ (0,7)
    clients,profile=T.revision_clients(ticket,plan.before,plan.command,frame)
    old=T.fibre_preview(h,plan,frame,clients,profile,invalid,ready)
    isnothing(old.source) && isempty(old.calls) || error("Shadow used the revoked source")
    old
end

function main()
    k=T.OnlineKnowledge()
    h=G.History()
    held=obs=pending=nothing
    seq=0
    closed=removed=false
    for line in eachline(stdin)
        q=T.parse_json(line)
        op=q["op"]
        fields(names...)=Set(keys(q))==Set(("op",names...))
        closed && error("After closure")
        if op=="start" || op=="reset"
            isnothing(pending) && (op=="start" ?
                (fields("sequence","visible","event","teachers") && isnothing(obs) && isempty(q["teachers"]) &&
                 (isnothing(held) ? q["sequence"]==64 : q["sequence"]==seq+1)) :
                (fields("sequence","visible","event") && q["sequence"]==seq+1)) || error("Not an empty start")
            seq=q["sequence"]
            obs,_=response(q["visible"],Dict("id"=>0))
            h=G.History()
            G.begin!(h,q["event"],last(obs.frames))
            out=op=="start" ? (;ready=h.before,source=nothing) : (;ready=h.before)
        elseif op=="issue"
            fields("sequence","command") && !isnothing(obs) && isnothing(pending) &&
                q["sequence"]==seq+1 || error("Incorrect issue")
            cmd=Tuple(q["command"])
            first(cmd) in obs.available_actions || error("Illegal command")
            seq+=1
            N.begin_dispatch!()
            ticket=obligations(k,h,obs,cmd,seq)
            plan=T.freeze_generated_methods(k,last(obs.frames),h.before,cmd,seq;decision_record=ticket,version=8)
            T.check_method_permission(k.dependencies,plan,h.before,cmd)
            pending=(;ticket,plan)
            shadow=without(k,last(obs.frames),plan,ticket)
            out=isnothing(shadow) ? pending : merge(pending,(;shadow))
        elseif op=="pay"
            fields("visible","event","group") && !isnothing(pending) || error("Not an open payment")
            (;ticket,plan)=pending
            event=q["event"]
            after,blob=response(q["visible"],ticket["action"])
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>plan.before,"sequence"=>seq,
                "action"=>ticket["action"],"response_blob"=>blob,"completion"=>"confirmed")
            clients=payment!(k,h,obs,after,entry,ticket)
            paid=collect_answers!(k,plan,obs,after,event,q["group"],ticket,clients)
            out=(;paid,clients...)
            pending=nothing
            obs=after
        elseif op=="remove"
            fields() && isnothing(pending) && !removed || error("Not an independent removal")
            out=ancestor_cut!(k,seq)
            removed=true
        elseif op=="detach"
            fields() && isnothing(pending) && removed && isnothing(held) ||
                error("Unsettled or repeated isolation")
            held=k
            k=T.OnlineKnowledge()
            obs=nothing
            out=(;start=seq+1)
        elseif op=="restore"
            fields() && isnothing(pending) && !isnothing(held) && !isnothing(obs) ||
                error("Missing replacement evidence")
            out=replenish!(held,k,seq)
            k=held
            held=nothing
        elseif op=="finish"
            fields() && isnothing(pending) && removed && isnothing(held) || error("Unsettled or missing removal")
            out=receipt_recovery(k,seq)
            closed=true
        else
            error("Unknown phase")
        end
        println(stdout,T.JSON.json(out))
        flush(stdout)
    end
    closed || error("Unclosed receipt")
end

N.with_backend(N.contract()) do
    main()
end
