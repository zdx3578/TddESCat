# Run in two source trees with identical settled rows. The append and
# withdrawal controls deliberately have no later guaranteed observation.
using TddESCat
const T=TddESCat

function episode(sample; kind=:append,limit=5)
    if kind===:new
        owner=T.ScalarFrontier()
        merge!(owner.role_language,sample.prev.role_language)
        for term in sample.prev.terms
            T.remember_term!(owner,term;immediate=true)
        end
        selected=sample.f.order
    else
        owner=T.refit_numeric_frontier(sample.prev)
        selected=kind===:append ? [last(sample.f.order)] : last(sample.f.order,min(limit,length(sample.f.order)))
    end
    n=0
    # No answer, target or future reading participates in the boundary.
    # The driver sees only which events are known to be appended.
    run=if kind===:new && length(selected)>1 && isdefined(T,:frozen_numeric_refit)
        pending=[(;sample=(event_id=id,),effects=()) for id in selected]
        T.frozen_numeric_refit(owner,pending,Set{String}())
    else
        T.RefitSingletons(owner)
    end
    for event in selected
        row=sample.f.rows[event]
        options=(;row.capacity,row.phase,row.reads,guard_input=get(row,:guard_input,nothing),refit=run)
        if kind===:withdraw
            T.observe_numeric!(owner,event,row.before,nothing,row.state;options...)
        end
        n+=T.observe_numeric!(owner,event,row.before,row.after,row.state;options...)
        T.advance_numeric!(owner,1)
    end
    isdefined(T,:check_numeric_refit) && T.check_numeric_refit(owner,run)
    (;owner,requested=run.requested,scheduled=run.scheduled,n)
end
function full(samples,kind)
    data=[episode(sample;kind) for sample in samples]
    owners=[d.owner for d in data]
    (;owners,requested=sum(d.requested for d in data),scheduled=sum(d.scheduled for d in data),n=sum(d.n for d in data))
end
function check(result)
    ep=T.CognitiveEpoch()
    data=T.pack_cognition(result.owners;epoch=ep)
    T.content_hash(T.JSON.json((;schema_version=1,types=ep.types,nodes=ep.nodes,data.root)))
end
function measure_refit(path,expected,mode,minimum=3)
    minimum>=2 || error("Need both a cold and a warm trial")
    raw=read(path,String)
    T.content_hash(raw)==expected || error("Unexpected numeric frontier source")
    table=T.unpack_cognition(T.parse_json(raw))
    length(table)>=8 || error("Insufficient archive")
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true,T.NUMERIC_RELEVANCE=>true,T.NUMERIC_ROLE_DEMAND=>true) do
        for kind in (mode=="all" ? (:new,:append,:withdraw) : (Symbol(mode),))
            samples=kind===:new ? first(table,3) : kind===:withdraw ? first(table,8) : table
            first_result=nothing
            for i in 1:(kind===:new ? max(7,minimum) : minimum)
                GC.gc()
                m=@timed full(samples,kind)
                r=m.value
                verified=(;kind,expected,tables=length(samples),changed=r.n,r.requested,r.scheduled,
                    claims=sum(length(o.claims) for o in r.owners),digest=check(r))
                isnothing(first_result) && (first_result=verified)
                first_result==verified || error("Different result on identical refit")
                println(T.JSON.json((;i,verified,m.time,m.bytes,m.gctime,m.compile_time)))
                flush(stdout)
            end
        end
    end
end

length(ARGS) in (3,4) && ARGS[3] in ("all","new","append","withdraw") ||
    error("Expected INPUT.json SHA256 all|new|append|withdraw [ROUNDS]")
measure_refit(ARGS[1:3]...,length(ARGS)==4 ? parse(Int,ARGS[4]) : 3)
