"""Withdraw only programs that would change a signed member, before reading its reply."""
module PhaseMenuWithdrawal
include("v22_phase_stream.jl")
const P=PhaseStudy
const T=P.T
const D=P.G
const N=P.N
const A=P.A

function denied(index,obs,action,plan)
    try
        D.permissions(index,obs,plan.before,action,plan)
    catch err
        err isa ErrorException && err.msg=="Changed, withdrawn or late generated reader" || rethrow()
        return true
    end
    error("Revoked plan retained permission")
end

function cut(index,refs)
    other=deepcopy(index)
    T.invalidate_dependents!(other,refs)
    issubset(refs,other.invalid) || error("Missing withdrawal")
    other
end

function prepare(d,index,obs,deltas,plan,action)
    hasproperty(plan,:phase_projection) || return nothing
    rows=plan.phase_projection.rows
    changed=findall(eachindex(rows)) do i
        value=rows[i].value
        !isnothing(value) && any(!=(plan.phases[i].value),value)
    end
    isempty(changed) && return nothing
    length(deltas)==length(d.samples)>0 && d.before==plan.before || error("Missing original support")
    programs=sort!(unique(String[rows[i].program for i in changed]))
    sets=[[id] for id in programs]
    length(programs)>1 && push!(sets,programs)
    retirements=NamedTuple[]
    retired=NamedTuple[]
    for refs in sets
        arm=cut(index,refs)
        denied(arm,obs,action,plan)
        reply=D.freeze(d,arm,obs,d.before,action)
        D.permissions(arm,obs,d.before,action,reply)
        rest(p)=Base.structdiff(p,(;phase_projection=nothing,seal=nothing))
        rest(plan)==rest(reply) && plan.phase_projection.id!=reply.phase_projection.id ||
            error("Retirement changed the underlying request")
        push!(retirements,(;refs,reply.seal,reply.phase_projection))
        push!(retired,(;refs,plan=reply))
    end
    ticket=Dict("action"=>action,"before_ref"=>plan.before)
    sources=NamedTuple[]
    for k in sort!(unique(Int[k for i in changed for k in rows[i].active]))
        source=d.samples[k].event
        arm=cut(index,[source])
        denied(arm,obs,action,plan)
        suffix=P.reconstruct(deltas,source,obs,ticket)
        push!(sources,(;source,plan=suffix))
    end
    # Establish the original obligation again from raw transitions in a
    # separate history. No invalidated ledger is edited to restore an answer.
    original=D.begin!(D.History(),d.anchor,first(deltas).initial)
    for delta in deltas
        D.advance!(original,delta)
    end
    recovered=D.freeze(original,index,obs,d.before,action)
    recovered.seal==plan.seal && D.permissions(index,obs,d.before,action,plan) ||
        error("Failed to reconstruct the pristine reader")
    issue=(;changed,programs=retirements,sources,restored=recovered.seal)
    (;issue,retired,recovered,pristine=deepcopy(index))
end

function verify_revocation(index,before,event,plan,refs)
    id=plan.phase_projection.id
    owner=index.owners[id]
    owner.origin.source==event["event_id"] && owner.origin.seal==plan.seal &&
        !owner.origin.control && issubset(refs,owner.reads) || error("Unbound projection owner")
    arm=cut(index,refs)
    id in arm.invalid && id ∉ index.invalid && denied(arm,before,event["action"],plan) ||
        error("Projection survived its lost proof")
    id
end

function settle(trial,index,before,after,event,plan,result)
    isnothing(trial) && return nothing
    result.status=="settled" || return (;boundary=result.status)
    programs=NamedTuple[]
    for r in trial.retired
        revoked=verify_revocation(index,before,event,plan,r.refs)
        prior=cut(trial.pristine,r.refs)
        changed=D.settle!(prior,before,after,event,r.plan)
        changed.source==r.plan.seal && changed.uses==result.uses && changed.failures==result.failures ||
            error("Fallback rewrote the original forecast")
        push!(programs,(;revoked,r.refs,payment=changed.phase_projection))
    end
    sources=NamedTuple[]
    for r in trial.issue.sources
        revoked=verify_revocation(index,before,event,plan,[r.source])
        answer=isnothing(r.plan) ? nothing : D.settle!(T.DependencyIndex(),before,after,event,r.plan)
        payment=isnothing(answer) ? nothing : get(answer,:phase_projection,nothing)
        push!(sources,(;revoked,r.source,payment))
    end
    restored=D.settle!(trial.pristine,before,after,event,trial.recovered)
    restored==result && D.settle!(index,before,after,event,plan)==result ||
        error("Changed settlement or contaminated live ledger")
    (;programs,sources,restored=T.semantic_hash(restored))
end

function serve()
    history=obs=index=action=plan=trial=nothing
    deltas=A.ActionFrameDiff[]
    n=games=0
    for line in eachline(stdin)
        packet=T.parse_json(line)
        op=packet["op"]
        if op=="open"
            P.matching(packet,("op","event","visible"))
            isnothing(history) || error("Unclosed episode")
            games+=1
            n=0
            empty!(deltas)
            obs,_=P.response(packet["visible"],Dict("id"=>0))
            history=D.begin!(D.History(),packet["event"],last(obs.frames))
            index=T.DependencyIndex()
            P.emit((;anchor=history.anchor))
        elseif op=="issue"
            P.matching(packet,("op","step","command"))
            isnothing(plan) && packet["step"]==n+1 || error("Unordered issue")
            n+=1
            c=Tuple(Int.(packet["command"]))
            D.legal(c) && 1<=first(c)<=5 || error("Unbound command")
            action=Dict("id"=>first(c))
            N.begin_dispatch!()
            plan=D.freeze(history,index,obs,history.before,action)
            D.permissions(index,obs,history.before,action,plan)
            trial=prepare(history,index,obs,deltas,plan,action)
            P.emit((;step=n,plan.seal,challenge=isnothing(trial) ? nothing : trial.issue))
        elseif op=="reply"
            P.matching(packet,("op","step","event","visible"))
            !isnothing(plan) && packet["step"]==n || error("Payment without an issue")
            ref=packet["event"]
            after,blob=P.response(packet["visible"],action)
            event=Dict{String,Any}("event_id"=>ref,"before_ref"=>history.before,"sequence"=>n,
                "action"=>action,"response_blob"=>blob,"completion"=>"confirmed")
            result=D.settle!(index,obs,after,event,plan)
            challenge=settle(trial,index,obs,after,event,plan,result)
            if result.status=="settled"
                delta=A.action_frame_diff(ref,history.before,plan.command,last(obs.frames),after.frames;
                    menu=obs.available_actions,progress=(obs.levels_completed,after.levels_completed))
                D.advance!(history,delta)
                push!(deltas,delta)
            else
                D.begin!(history,ref,last(after.frames))
                empty!(deltas)
            end
            P.emit((;step=n,paid=T.semantic_hash(result),challenge))
            obs=after
            trial=plan=nothing
        elseif op=="finish"
            P.matching(packet,("op","steps"))
            isnothing(plan) && n==packet["steps"] || error("Unsettled trial")
            P.emit((;steps=n,last=history.before))
            history=nothing
        elseif op=="done"
            P.matching(packet,("op",))
            isnothing(history) || error("Incomplete game")
            P.emit((;games))
            return
        else
            error("Unknown phase withdrawal")
        end
    end
    error("Incomplete menu study")
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        serve()
    end
end
end
