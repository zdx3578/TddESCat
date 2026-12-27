# This memo stores finite diagrams only. Roles, coordinates and readings
# are independently renamed by the caller within each block. A proof never
# carries an environment, registration hypothesis or dispatch eligibility.
mutable struct SectionMemo
    worker::Worker
    entries::Dict{NamedTuple,NamedTuple}
    calls::Int
    queries::Int
    sent::Int
    received::Int
    nanoseconds::UInt64
    limit::Int
    function SectionMemo(;limit=2048)
        worker=CHANNEL[]
        isnothing(worker) && error("Visible members require a live CAP worker")
        limit>=0 || throw(ArgumentError("negative visibility cache"))
        new(worker,Dict(),0,0,0,0,0,limit)
    end
end

section_cost(m::SectionMemo)=(;m.calls,m.queries,m.sent,m.received,m.nanoseconds,entries=length(m.entries))

function section_reply(q,fields)
    size=length(q.roles)
    length(fields)>=3 || error("missing visibility counts")
    cover,edges,agreed=fields[1:3]
    0<=agreed<=edges<=min(q.n,size-q.n) && length(fields)==3+2size+2edges+agreed ||
        error("incomplete visibility diagram")
    first=3+size
    common=collect(zip(fields[4+size:first+edges],fields[first+edges+1:first+2edges]))
    matched=fields[first+2edges+1:first+2edges+agreed]
    all(i->1<=i<=edges,matched) || error("invalid agreement index")
    (;cover,feature=fields[4:first],common,equal=common[matched],classes=fields[end-size+1:end])
end

function (m::SectionMemo)(q)
    w=m.worker
    CHANNEL[]===w || error("visibility worker has changed")
    size=length(q.roles)
    1<=size<=64 && 0<=q.n<=size &&
        all(v->length(v)==size && all(i->1<=i<=size,v),(q.roles,q.sites,q.readings)) ||
        error("invalid visible members")
    m.calls+=1
    prior=get(m.entries,q,nothing)
    if !isnothing(prior)
        return deepcopy(prior)
    end
    request=IOBuffer()
    println(request,size)
    println(request,q.n)
    for column in (q.roles,q.sites,q.readings)
        println(request,join(column,' '))
    end
    m.sent+=AdjacentEffects.action_payload_bytes("visible",request)
    start=w.elapsed_ns
    fields=exchange(w,request,"visible")
    m.nanoseconds+=w.elapsed_ns-start
    m.queries+=1
    m.received+=sizeof("visible\n")+sum(i->ndigits(i)+1,fields)
    result=section_reply(q,fields)
    AdjacentEffects.check_section_block(q,result)
    if m.limit>0
        length(m.entries)>=m.limit && empty!(m.entries)
        m.entries[deepcopy(q)]=deepcopy(result)
    end
    result
end
