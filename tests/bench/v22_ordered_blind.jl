# A pure historical or separately signed question. No post-action fields
# are present during issue, even for the alternative menu on a held-out grid.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../../scripts/v22_revision_clients.jl"))
include(joinpath(@__DIR__,"v22_transfer_source_rule.jl"))

function send_trial(x)
    println(stdout,T.JSON.json(x))
    flush(stdout)
end

function prepare_trial(k,h,obs,cmd,seq)
    N.begin_dispatch!()
    first(cmd) in obs.available_actions || error("Unavailable menu entry")
    ticket=obligations(k,h,obs,cmd,seq)
    plan=T.freeze_generated_methods(k,last(obs.frames),h.before,cmd,seq;decision_record=ticket,version=7)
    T.check_method_permission(k.dependencies,plan,h.before,cmd)
    (;ticket,plan)
end

function trials()
    k=history=obs=issue=nothing
    sealed=nothing
    seq=0
    for line in eachline(stdin)
        q=T.parse_json(line)
        exact(xs...)=Set(keys(q))==Set(("op",xs...))
        kind=q["op"]
        if kind=="start"
            isnothing(issue) && exact("event","visible","fresh","sequence") || error("Unsettled opening")
            if q["fresh"]===true
                isnothing(k) || error("Open historical game")
                k=T.OnlineKnowledge()
                history=G.History()
            else
                q["sequence"]==seq+1 || error("Nonconsecutive reset")
            end
            seq=q["sequence"]
            obs,_=response(q["visible"],Dict("id"=>0))
            G.begin!(history,q["event"],last(obs.frames))
            send_trial((;ready=history.before))
        elseif kind=="seal"
            !isnothing(k) && isnothing(issue) && isnothing(sealed) && exact("method") ||
                error("Duplicate or unresolved transfer")
            sealed=seal_source(k,seq,q["method"])
            send_trial(sealed.token)
        elseif kind=="insert"
            !isnothing(k) && isnothing(issue) && !isnothing(sealed) && exact("method") &&
                seq==21 && q["method"]==sealed.token.method || error("Wrong transfer")
            send_trial(transfer_source!(k,sealed))
        elseif kind=="issue"
            isnothing(issue) && exact("command","sequence") && q["sequence"]==seq+1 ||
                error("Unbound or post-labelled command")
            seq=q["sequence"]
            issue=prepare_trial(k,history,obs,Tuple(q["command"]),seq)
            send_trial(issue)
        elseif kind=="menu"
            isnothing(issue) && exact("sequence") && q["sequence"]==seq+1 &&
                all(a->1<=a<=5,obs.available_actions) || error("Unexpected menu")
            # Separate copies prevent even an incidental registration or
            # cache mutation from reaching the real issue or another menu.
            items=[prepare_trial(deepcopy(k),deepcopy(history),obs,(a,-1,-1),seq+1)
                for a in sort!(collect(obs.available_actions))]
            send_trial((;items))
        elseif kind=="without"
            !isnothing(issue) && exact("disabled") && !isempty(q["disabled"]) ||
                error("Unbound withdrawal")
            roots=String.(q["disabled"])
            known=T.revision_publications(k)
            all(in(known),roots) && allunique(roots) || error("Unknown root")
            alternative=deepcopy(k)
            T.invalidate_dependents!(alternative.dependencies,roots)
            (;plan,ticket)=issue
            other=T.freeze_generated_methods(alternative,last(obs.frames),plan.before,plan.command,
                plan.sequence;decision_record=ticket,version=7)
            T.check_method_permission(alternative.dependencies,other,plan.before,plan.command)
            T.check_method_permission(k.dependencies,plan,plan.before,plan.command)
            retired=sort!(unique([c.id for c in plan.calls if c.id in alternative.dependencies.invalid]))
            !isempty(retired) && other.seal!=plan.seal || error("Ineffective ancestor removal")
            send_trial((;other,retired))
        elseif kind=="inspect"
            !isnothing(issue) && exact() && T.verify_revision_tasks(k) ||
                error("Unissued inspection")
            send_trial((;unpaid=issue.plan.seal))
            k=history=obs=issue=nothing
        elseif kind=="pay"
            !isnothing(issue) && exact("event","visible","group") || error("Unissued payment")
            (;plan,ticket)=issue
            event=q["event"]
            after,blob=response(q["visible"],ticket["action"])
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>plan.before,"sequence"=>seq,
                "action"=>ticket["action"],"response_blob"=>blob,"completion"=>"confirmed")
            clients=payment!(k,history,obs,after,entry,ticket)
            paid=collect_answers!(k,plan,obs,after,event,q["group"],ticket,clients)
            send_trial((;paid,clients...))
            obs=after
            issue=nothing
        elseif kind=="close"
            !isnothing(k) && isnothing(issue) && exact() && T.verify_revision_tasks(k) ||
                error("Incomplete order history")
            send_trial((;closed=history.before))
            k=history=obs=nothing
        else
            error("Unknown trial message")
        end
    end
    isnothing(k) && isnothing(issue) || error("Unsettled trial")
end

N.with_backend(N.contract()) do
    trials()
end
