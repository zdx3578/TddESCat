# 只接收匿名差异子句。每个目标段重新用原生联合求解器构造基。
include("v22_observed_use.jl")

function import_rules(line,issue)
    k=T.OnlineKnowledge()
    result=NamedTuple[]
    for (i,r) in enumerate(JSON.parse(line))
        width,source=r
        width isa Int && width>0 && !isempty(source) || error("Invalid release")
        clauses=[(;fields=Int.(v)) for v in source]
        all(c->!isempty(c.fields) && issorted(c.fields) && allunique(c.fields) &&
            all(j->1<=j<=width,c.fields),clauses) || error("Outside release signature")
        token=T.semantic_hash((width,clauses))
        s=(;prefix=token,anchor=token,phase=:after,menu=Int[],generation=0,
           protection=(),permissions=(),issue.build,issue.catalog)
        bases=T.joint_method_bases!(k,s,clauses,width)
        push!(result,(;slot=i,width,bases))
    end
    result
end

function bind_rules(rules,local_plans,arity,confirmed)
    offers=NamedTuple[]
    for r in rules
        r.width==arity && !isempty(local_plans) || continue
        pool=T.extend_search_method(local_plans,r.bases)
        enabled=get(confirmed,r.slot,nothing)
        push!(offers,(;r.slot,pool,fields=first(pool),confirmed=enabled))
    end
    # 确认在先，再比读取列数。实收不能决定本次调用哪一个程序。
    active=filter(x->!isnothing(x.confirmed),offers)
    sort!(active;by=x->(length(x.fields),x.fields,x.slot))
    (;offers,selected=isempty(active) ? nothing : first(active).slot)
end

function charge!(pending,e,delivery,confirmed)
    chosen=delivery.groups
    result=delivery.record
    valid=Vector{Int}[]
    if !isnothing(result.previous) && result.trial=="verified"
        push!(valid,result.tested)
    end
    for (q,plan) in zip(result.alternatives,Iterators.drop(e.issue.plans,1))
        q.valid && push!(valid,plan.fields)
    end
    result.method.valid===true && push!(valid,e.issue.method.fields)
    covered=!isempty(valid)
    # 已有同答的子投影同时证明细化也能区分各个异答。投影的定义域是原件，
    # 同一个有序词在所有被取列上相同，不会拆开同一父组内的同答。
    work=unique(x.fields for x in pending.offers if !any(p->issubset(p,x.fields),valid))
    checked=Dict{Vector{Int},Any}()
    if !isempty(work)
        n=result.members
        parent=T.search_parents(e.blocks,n)
        paid=Int[last(e.shared[i].answers) for i in T.search_parents(e.shared,n)]
        for fields in work
            test=T.apply_partition(e.blocks,parent,paid,e.streams,fields,e.actual)
            test.status==:conflict || test.status==:verified && T.check_partition(test.groups,delivery.groups) ||
                error("Unverifiable transferred program")
            checked[fields]=test
        end
    end
    tests=NamedTuple[]
    used=nothing
    for x in pending.offers
        test=get(checked,x.fields,nothing)
        ok=isnothing(test) || test.status==:verified
        witness=ok ? Int[] : collect(test.witness)
        enabled=!isnothing(x.confirmed)
        if !ok
            delete!(confirmed,x.slot)
        elseif !covered && !enabled
            confirmed[x.slot]=e.origin
        elseif !covered && x.slot==pending.selected
            enabled && x.confirmed!=e.origin && !isnothing(test) || error("Unlicensed substitution")
            chosen=test.groups
            used=x.slot
        end
        push!(tests,(;x.slot,valid=ok,witness,covered,enabled,derived=isnothing(test)))
    end
    (;tests,used,checked=length(checked)),chosen
end

function compare_streams(frames,out,methods,commitments,results)
    rules=Ref(NamedTuple[])
    confirmed=Dict{Int,String}()
    arity=Ref(0)
    function issue(ticket,reset)
        timing=@timed begin
            if reset
                empty!(confirmed)
                arity[]=0
                rules[]=import_rules(readline(methods),ticket)
            end
            bind_rules(rules[],ticket.plans,arity[],confirmed)
        end
        offer=timing.value
        body=(;i=ticket.sequence,source=ticket.seal,reset,rules=reset ? rules[] : nothing,offer)
        println(commitments,JSON.json((;body,seal=T.semantic_hash(body),ns=round(Int,timing.time*1e9),
                                       allocated=timing.bytes)))
        flush(commitments)
        offer
    end
    function receive(bound,e,delivery)
        timing=@timed charge!(bound,e,delivery,confirmed)
        report,chosen=timing.value
        arity[]=delivery.record.root.role.arity
        println(results,JSON.json((;origin=e.origin,report,ns=round(Int,timing.time*1e9),
                                   allocated=timing.bytes)))
        chosen
    end
    replay(frames,out;comparison=(;issue,receive))
    eof(methods) || error("Unconsumed transfer package")
end

function holdout(dir)
    T.active_search_inventory().digest!="reference" || error("No native method verification")
    files=("assisted.jsonl","promises.jsonl","measurements.jsonl")
    all(f->!ispath(joinpath(dir,f)),files) || error("Reused output")
    open(joinpath(dir,"frames.jsonl")) do frames
        open(joinpath(dir,"rules.jsonl")) do methods
            open(joinpath(dir,files[1]),"w") do out
                open(joinpath(dir,files[2]),"w") do promises
                    open(joinpath(dir,files[3]),"w") do results
                        @time compare_streams(frames,out,methods,promises,results)
                    end
                end
            end
        end
    end
end

N.with_backend(N.contract()) do
    holdout(only(ARGS))
end
