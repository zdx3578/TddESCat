# Counterfactual suffixes all consume the same independently paid clients.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../../scripts/v22_revision_clients.jl"))
include(joinpath(@__DIR__,"v22_transfer_source_rule.jl"))

function measure(f,cost,stage)
    w=N.CHANNEL[]
    start=w.kernel.sequence
    elapsed=w.elapsed_ns
    metered=@timed f()
    cost[stage]=(;ns=round(Int,1e9*metered.time),alloc=metered.bytes,
        compile=round(Int,1e9*metered.compile_time),calls=w.kernel.sequence-start,
        bridge=Int(w.elapsed_ns-elapsed))
    metered.value
end

function eliminate!(k,source)
    teacher=source.a.test
    root=source.token.method
    t=k.constructions.method_tasks[root]
    all(p->teacher in p.support,t.proofs) || error("A separate proof survives")
    T.invalidate_dependents!(k.dependencies,[teacher])
    disabled=k.dependencies.invalid
    root in disabled || error("Unretired first declaration")
    h=T.revision_history(k)
    filter!(p->first(p) ∉ disabled,h.active)
    filter!(p->first(p) ∉ disabled,h.gaps)
    (;root,teacher)
end

function recalculation()
    source=current=h=obs=nothing
    seq=0
    cut=false
    arms=String[]
    models=Dict{String,Any}()
    for line in eachline(stdin)
        request=T.parse_json(line)
        exact(xs...)=Set(keys(request))==Set(("op",xs...))
        kind=request["op"]
        cost=Dict{String,Any}()
        if kind=="start"
            exact("sequence","event","visible","fresh") && request["fresh"] &&
                isempty(models) && isnothing(current) || error("Foreign replay start")
            seq=request["sequence"]
            arms=isnothing(source) ? ["live"] : ["live","cold","direct","cut"]
            !isnothing(source) && seq!=21 && error("Wrong opening")
            cut=false
            for key in arms
                k=models[key]=T.OnlineKnowledge()
                if !isnothing(source) && key in ("live","cut")
                    measure(cost,key*"/load") do
                        transfer_source!(k,source)
                    end
                end
            end
            obs,_=response(request["visible"],Dict("id"=>0))
            h=G.History()
            G.begin!(h,request["event"],last(obs.frames))
            body=(;ready=h.before)
        elseif kind=="issue"
            isnothing(current) && exact("sequence","command") && request["sequence"]==seq+1 ||
                error("Open or post-labelled issue")
            seq+=1
            N.begin_dispatch!()
            cmd=Tuple(request["command"])
            first(cmd) in obs.available_actions || error("Wrong menu")
            ticket=measure(cost,"common/clients") do
                obligations(models["live"],h,obs,cmd,seq)
            end
            proposals=Dict{String,Any}()
            witness=nothing
            for key in circshift(arms,mod(seq,length(arms)))
                k=models[key]
                make()=begin
                    plan=T.freeze_generated_methods(k,last(obs.frames),h.before,cmd,seq;decision_record=ticket,version=7)
                    T.check_method_permission(k.dependencies,plan,h.before,cmd)
                    plan
                end
                p=measure(make,cost,key*"/freeze")
                if key=="cut" && !cut && any(c->c.method==source.token.method,p.calls)
                    check=measure(cost,"cut/withdraw") do
                        eliminate!(k,source)
                    end
                    reduced=measure(make,cost,"cut/recalculate")
                    reduced.seal!=p.seal || error("Vacuous retirement")
                    witness=(;check...,before=p.seal,after=reduced.seal,sequence=seq)
                    p=reduced
                    cut=true
                end
                proposals[key]=p
            end
            current=(;ticket,proposals)
            body=isnothing(source) ? (;ticket,plan=proposals["live"]) :
                (;ticket,plans=Dict(k=>v.seal for (k,v) in proposals),witness)
        elseif kind=="pay"
            !isnothing(current) && exact("event","visible","group") || error("Unexpected receipt")
            (;ticket,proposals)=current
            plan=proposals["live"]
            event=request["event"]
            after,blob=response(request["visible"],ticket["action"])
            entry=Dict{String,Any}("event_id"=>event,"before_ref"=>plan.before,"sequence"=>seq,
                "action"=>ticket["action"],"response_blob"=>blob,"completion"=>"confirmed")
            result=measure(cost,"common/payment") do
                payment!(models["live"],h,obs,after,entry,ticket)
            end
            outcomes=Dict{String,Any}()
            for key in circshift(arms,mod(seq,length(arms)))
                k=models[key]
                outcomes[key]=measure(cost,key*"/settle") do
                    paid=collect_answers!(k,proposals[key],obs,after,event,request["group"],ticket,result)
                    if key=="direct"
                        # A second witness cannot be independent of this same
                        # event. Forget the queue, never any literal repair.
                        isempty(paid.publications) || error("Direct search learned a rule")
                        empty!(T.revision_history(k).waiting)
                    end
                    paid
                end
            end
            body=isnothing(source) ? (;paid=outcomes["live"],result...) :
                (;receipts=outcomes,result.check,result.boundary)
            current=nothing
            obs=after
        elseif kind=="seal"
            isnothing(current) && exact("method") && isnothing(source) ||
                error("Late source transfer")
            source=seal_source(models["live"],seq,request["method"])
            body=source.token
        elseif kind=="close"
            isnothing(current) && !isempty(models) && exact() || error("Unsettled close")
            for key in arms
                measure(cost,key*"/verify") do
                    T.verify_revision_tasks(models[key]) || error("Invalid restoration")
                end
            end
            body=(;closed=h.before)
            empty!(models)
            obs=h=nothing
        else
            error("Unexpected transaction")
        end
        println(stdout,T.JSON.json((;cost,body)))
        flush(stdout)
    end
    isempty(models) && isnothing(current) || error("Truncated replay")
end

N.with_backend(N.contract()) do
    recalculation()
end
