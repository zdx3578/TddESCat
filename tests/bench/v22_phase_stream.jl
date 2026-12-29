"""One signed ordinary prediction before each unlabelled SDK reply."""
module PhaseStudy
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include("../../scripts/v22_revision_clients.jl")

include("v22_phase_questions.jl")

function emit(row)
    println("PHASE ",T.JSON.json(row))
    flush(stdout)
end

function matching(row,names)
    Set(keys(row))==Set(names) || error("Unrequested information in phase trial")
end

# The paid chain may have lost both the raw event and the validity of the
# following transition, whose before reference is that same raw event.
function reconstruct(deltas,ref,obs,ticket)
    i=only(findall(x->x.event==ref,deltas))
    i==length(deltas) && return nothing
    j=i+1
    initial=j==length(deltas) ? last(obs.frames) : deltas[j+1].initial
    d=G.begin!(G.History(),deltas[j].event,initial)
    for k in j+1:length(deltas)
        G.advance!(d,deltas[k])
    end
    result=T.freeze_generated_reads(d,T.DependencyIndex(),obs,ticket["before_ref"],ticket["action"])
    ref ∉ result.reads || error("Retired support reappeared")
    result
end

function probe(k,deltas,obs,ticket,receipt,event)
    plan=ticket["generated_reads"]
    hasproperty(plan,:region) || return nothing
    r=plan.region
    active=receipt.status=="settled"
    if !active
        !haskey(k.dependencies.owners,r.id) && receipt.region.status=="unknown" ||
            error("A boundary acquired a complete response")
        return (;id=r.id,qualified=false,changes=NamedTuple[])
    end
    owner=k.dependencies.owners[r.id]
    owner.origin.source==event && owner.origin.seal==plan.seal && !owner.origin.control &&
        owner.origin.qualified==(receipt.region.status=="supported") ||
        error("Regional use was not bound to this response")
    changes=NamedTuple[]
    for ref in sort!(unique(reduce(vcat,(o.proof for o in r.options))))
        copy=deepcopy(k.dependencies)
        T.invalidate_dependents!(copy,[ref])
        ref in owner.reads && r.id in copy.invalid && r.id ∉ k.dependencies.invalid ||
            error("Withdrawal failed or changed actual history")
        restored=reconstruct(deltas,ref,obs,ticket)
        push!(changes,(;ref,retired=r.id,restored))
    end
    (;id=r.id,owner.origin.qualified,changes)
end

function accept_offer(pending,c,before,adaptive,waiting,paid)
    c in paid && return false
    isnothing(pending) && return adaptive && waiting
    pending.command==c && pending.before==before
end

# Select a repeatable non-coordinate trial from the public menu. Count only
# adjacent commands in the current settled history, never cross a boundary.
function menu_request(d,menu)
    available=Set((Int(a),-1,-1) for a in menu if 1<=a<=5)
    isempty(available) && return nothing
    previous=isempty(d.samples) ? nothing : last(d.samples).command
    paired=Dict{G.Command,Int}()
    total=Dict{G.Command,Int}()
    for (i,s) in enumerate(d.samples)
        c=s.command
        c in available || continue
        total[c]=get(total,c,0)+1
        if i>1 && d.samples[i-1].command==previous
            paired[c]=get(paired,c,0)+1
        end
    end
    offers=sort!([(get(paired,c,0),get(total,c,0),c) for c in available])
    body=(;version=1,before=d.before,previous,command=last(first(offers)),offers,control=false)
    (;body...,id=T.semantic_hash(body))
end

function paid_loss(k,ticket,receipt,event)
    hasproperty(receipt,:region) && receipt.region.status=="refuted" || return nothing
    plan=ticket["generated_reads"]
    r=receipt.region
    miss=only(r.outcomes)
    owner=k.dependencies.owners[r.id].origin
    receipt.status=="settled" && plan.region.status=="issued" && !miss.complete &&
        !isnothing(miss.mismatch) && owner.source==receipt.event==event && !owner.qualified &&
        owner.status=="refuted" && owner.seal==receipt.source==plan.seal && r.id==plan.region.id ||
        error("Missing paid, refuted issue")
    (;r.id,event,plan.before,plan.command,miss.mismatch)
end

function serve(native)
    knowledge=history=obs=ticket=nothing
    deltas=A.ActionFrameDiff[]
    sequence=0
    paid=Set{G.Command}()
    seeds=pending=removed=loss=nothing
    exhausted=adaptive=waiting=false
    menu_mode=false
    menu_offer=nothing
    budget=0
    for raw in eachline(stdin)
        q=T.parse_json(raw)
        if q["op"]=="open"
            matching(q,("op","event","visible"))
            isnothing(knowledge) || error("Reopened paid command sequence")
            knowledge=T.OnlineKnowledge()
            obs,_=response(q["visible"],Dict("id"=>0))
            history=G.begin!(G.History(),q["event"],last(obs.frames))
            emit((;anchor=history.anchor,native))
        elseif q["op"]=="menu"
            matching(q,("op","step"))
            (sequence==0 || menu_mode) && isnothing(seeds) && !isnothing(history) &&
                isnothing(ticket) && isnothing(menu_offer) && !exhausted && q["step"]==sequence+1 ||
                error("Late or repeated menu proposal")
            menu_mode=true
            if obs.state=="NOT_FINISHED"
                menu_offer=menu_request(history,obs.available_actions)
            end
            exhausted=isnothing(menu_offer)
            emit((;proposal=menu_offer))
        elseif q["op"]=="recover"
            budget=get(q,"supplement",0)
            matching(q,budget>0 ? ("op","step","supplement") : ("op","step"))
            !menu_mode && isnothing(ticket) && isnothing(seeds) && !isnothing(loss) &&
                q["step"]==sequence+1 && loss.event==history.before ||
                error("Recovery requires the immediately preceding refutation")
            adaptive=true
            seeds=Set{String}(s.event for s in history.samples)
            emit((;cause=loss))
        elseif q["op"] in ("discover","consider")
            matching(q,("op","step"))
            !menu_mode && isnothing(ticket) && !isnothing(history) && q["step"]==sequence+1 &&
                isnothing(pending) && !exhausted && !waiting || error("Unpaid or repeated proposal")
            if isnothing(seeds)
                adaptive=q["op"]=="consider"
                !adaptive || sequence==0 || error("Only a fresh reset can enter active sampling")
                seeds=Set{String}(s.event for s in history.samples)
            end
            adaptive==(q["op"]=="consider") || error("Changed sampling contract")
            extra=(;)
            if 6 in obs.available_actions && obs.state=="NOT_FINISHED"
                pending=discover(history,paid,seeds;balanced=budget>0)
                if budget>length(seeds) && !isnothing(pending)
                    lacking=unpaired(history)
                    if !isnothing(lacking)
                        extra=(;deferred=pending,lacking)
                        pending=nothing
                    end
                end
            end
            exhausted=isnothing(pending) && !adaptive
            waiting=isnothing(pending) && adaptive
            emit((;proposal=pending,extra...))
        elseif q["op"]=="ask"
            matching(q,("op","step","command"))
            c=Tuple(Int.(q["command"]))
            isnothing(ticket) && !isnothing(history) && G.legal(c) && q["step"]==sequence+1 ||
                error("Unordered or unbound command")
            if menu_mode
                !isnothing(menu_offer) && menu_offer.command==c && menu_offer.before==history.before ||
                    error("Unannounced menu trial")
            elseif !isnothing(seeds)
                accept_offer(pending,c,history.before,adaptive,waiting,paid) ||
                    error("Fixed or altered command after autonomous issue")
            end
            waiting=false
            sequence+=1
            N.begin_dispatch!()
            ticket=obligations(knowledge,history,obs,c,sequence)
            if !isnothing(pending)
                removed=cohort(history,ticket,seeds)
            end
            emit(ticket)
        elseif q["op"]=="close"
            matching(q,("op","step","event","visible"))
            !isnothing(ticket) && q["step"]==sequence || error("Late or unissued response")
            event=q["event"]
            cmd=ticket["action"]
            prior=history.before
            after,blob=response(q["visible"],cmd)
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>prior,"sequence"=>sequence,
                "action"=>cmd,"response_blob"=>blob,"completion"=>"confirmed")
            result=payment!(knowledge,history,obs,after,entry,ticket)
            receipt=result.check["generated_reads"]
            withdrawal=probe(knowledge,deltas,obs,ticket,receipt,event)
            loss=paid_loss(knowledge,ticket,receipt,event)
            extra=if isnothing(pending)
                adaptive && push!(seeds,event)
                (;)
            else
                group=challenge_group(knowledge,deltas,obs,ticket,result.check["generated_reads"],removed)
                (;group)
            end
            push!(paid,T.action_key(cmd))
            if result.boundary==:continuous
                push!(deltas,A.action_frame_diff(event,prior,T.action_key(cmd),last(obs.frames),after.frames;
                    menu=obs.available_actions,progress=(obs.levels_completed,after.levels_completed)))
            else
                empty!(deltas)
            end
            emit((;result...,withdrawal,extra...))
            pending=removed=menu_offer=nothing
            obs=after
            ticket=nothing
        elseif q["op"]=="done"
            matching(q,("op","steps"))
            isnothing(ticket) && isnothing(pending) && isnothing(menu_offer) &&
                sequence==q["steps"] && (sequence>0 || (menu_mode && exhausted)) || error("Open obligations")
            emit((;steps=sequence,last=history.before))
            return
        else
            error("Unexpected phase request")
        end
    end
    error("Unclosed phase stream")
end

if abspath(PROGRAM_FILE)==@__FILE__
    native=N.contract()
    N.with_backend(native) do
        serve(native)
    end
end
end
