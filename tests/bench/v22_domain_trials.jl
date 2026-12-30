"""A secondary terminal prediction. The driver owns the complete command."""
module DomainTrial
include("v22_phase_stream.jl")
const P=PhaseStudy
const T=P.T
const G=P.G
const N=P.N
const A=P.A

function measure(f)
    first=N.CHANNEL[].kernel.sequence
    elapsed=@timed f()
    (;ns=round(Int,elapsed.time*1e9),bytes=elapsed.bytes,calls=Int(N.CHANNEL[].kernel.sequence-first)),elapsed.value
end

# Revoke every individual supporting occurrence, each program and the
# actual outcome on disjoint copies. Leave the live dependency index intact.
function challenge(index,d,plan,claim,received)
    isnothing(claim) && return nothing
    programs=String[]
    sources=String[]
    veto=Vector{Int}[]
    for r in claim.rows
        r.status=="known" || continue
        a,b=d.samples[r.veto]
        a.command==b.command && all(k->G.ink(a.frame,k)==G.ink(b.frame,k),r.sites) ||
            error("Original veto escaped the typed domain")
        push!(veto,r.veto)
        push!(programs,r.program)
        append!(sources,(d.samples[i].event for i in r.support))
    end
    sort!(unique!(programs))
    sort!(unique!(sources))
    paid=!isempty(received.uses) && all(r->r.status!="unknown",received.uses)
    haskey(index.owners,claim.id)==paid || error("Domain receipt status ignored")
    if paid
        owner=index.owners[claim.id]
        owner.origin.control===false && owner.origin.source==received.event ||
            error("Wrong domain owner")
        for ref in [programs;sources;received.event]
            other=deepcopy(index)
            T.invalidate_dependents!(other,[ref])
            claim.id in other.invalid && claim.id ∉ index.invalid &&
                !G.domain_permissions(plan,claim,other.invalid) || error("Unpaid domain reuse after withdrawal")
        end
    end
    (;programs,sources,veto,paid)
end

function serve(native)
    d=G.History()
    index=T.DependencyIndex()
    obs=ticket=nothing
    sequence=0
    for raw in eachline(stdin)
        q=T.parse_json(raw)
        if q["op"]=="open"
            P.matching(q,("op","event","step","visible"))
            isnothing(obs) && q["step"]>=0 || error("Reopened domain trial")
            sequence=q["step"]
            obs,_=P.response(q["visible"],Dict("id"=>0))
            G.begin!(d,q["event"],last(obs.frames))
            P.emit((;anchor=d.anchor,native,sequence))
        elseif q["op"]=="ask"
            P.matching(q,("op","command","step"))
            c=Tuple(Int.(q["command"]))
            !isnothing(obs) && isnothing(ticket) && q["step"]==sequence+1 &&
                obs.state=="NOT_FINISHED" && G.legal(c) || error("Late or invalid command")
            cmd=first(c)==6 ? Dict("id"=>6,"x"=>c[2],"y"=>c[3]) : Dict("id"=>first(c))
            sequence+=1
            N.begin_dispatch!()
            baseline,plan=measure(()->G.freeze(d,index,obs,d.before,cmd))
            G.permissions(index,obs,d.before,cmd,plan)
            extra,claim=measure(()->G.domain_reads(d,plan,index.invalid))
            G.domain_permissions(plan,claim,index.invalid) || error("Unbound domain issue")
            ticket=(;action=cmd,before_ref=d.before,generated_read_version=plan.version,generated_reads=plan,
                domain=claim,baseline,extra)
            P.emit(ticket)
        elseif q["op"]=="close"
            P.matching(q,("op","event","step","visible"))
            !isnothing(ticket) && sequence==q["step"] || error("Unpaid domain request")
            event=q["event"]
            after,blob=P.response(q["visible"],ticket.action)
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>d.before,"sequence"=>sequence,
                "action"=>ticket.action,"response_blob"=>blob,"completion"=>"confirmed")
            plan,claim=ticket.generated_reads,ticket.domain
            boundary=T.receipt_query_boundary(obs,after).history
            baseline,result=measure(()->G.settle!(index,obs,after,entry,plan))
            image=boundary==:continuous ? last(after.frames) : nothing
            extra,received=measure(()->G.settle_domain!(index,plan,claim,image,event))
            cost,proof=measure(()->challenge(index,d,plan,claim,received))
            if boundary==:continuous
                G.advance!(d,A.action_frame_diff(event,d.before,T.action_key(ticket.action),d.frame,after.frames;
                    menu=obs.available_actions,progress=(obs.levels_completed,after.levels_completed)))
            else
                G.begin!(d,event,last(after.frames))
            end
            P.emit((;boundary,generated_reads=result,domain=received,baseline,extra,cost,proof))
            obs=after
            ticket=nothing
        elseif q["op"]=="done"
            P.matching(q,("op","step"))
            !isnothing(obs) && isnothing(ticket) && q["step"]==sequence || error("Open obligations")
            P.emit((;sequence,last=d.before))
            return
        else
            error("Unknown operation")
        end
    end
    error("Incomplete terminal experiment")
end

if abspath(PROGRAM_FILE)==@__FILE__
    native=N.contract()
    N.with_backend(native) do
        serve(native)
    end
end
end
