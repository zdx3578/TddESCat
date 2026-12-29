# Independent caller and revocation index for the opt-in experiment.
using TddESCat
include(joinpath(@__DIR__,"../../julia/TddESCat/src/BranchRevisions.jl"))
const T=TddESCat
const B=BranchRevisions
const N=T.NativeActionCategory
exact(q,names...)=Set(keys(q))==Set(names) || error("Additional or missing field")
frame(x)=length(x)==8192 ? hex2bytes(x) : error("Invalid screen size")

function request(x,raw)
    exact(x,"rows","labels","old","events")
    events=String.(x["events"])
    rows=[Int.(r) for r in x["rows"]]
    old=Int.(x["old"])
    labels=Int.(x["labels"])
    length(events)==length(rows)==length(labels)>=3 && allunique(events) && length(old)==1 ||
        error("Insufficient or repeated evidence")
    previous=B.Basis(rows[1:end-1],labels[1:end-1],raw[1:end-1],old)
    B.conflicts(previous,old) && error("Never a function before the alleged counterexample")
    b=B.refine(rows,labels,old,raw)
    isnothing(b) && error("No new legal field")
    b
end

function source(q)
    x=q["origins"]
    b=request(x,frame.(q["raw"]))
    f=q["old"]
    f["row"]==length(b.rows) && f["issued"]+1==f["settled"]<=q["created"]<2*q["verified_at"]<2*q["through"] &&
        f["event"]==last(x["events"]) && f["expected"]!=last(b.labels) &&
        f["ports"]==x["old"] && T.response_digest(f["program"])==
            T.response_digest(T.term_shape(T.revision_term(T.Slot(0),f["ports"]))) &&
        any(i->b.labels[i]==f["expected"] && b.rows[i][1]==last(b.rows)[1] &&
            all(p->b.rows[i][p+1]==last(b.rows)[p+1],f["ports"]),1:length(b.rows)-1) ||
        error("Not a paid counterexample")
    q["verified"]!=q["test"] && isdisjoint(x["events"],[q["verified"],q["test"]]) &&
        issubset([x["events"];q["verified"];q["test"]],q["roots"]) || error("Overlapping evidence")
    terms=B.learn(b,Int.(q["probe"]),frame(q["visible"]),q["actual"])
    (;terms,role=q["role"],roots=String.(q["roots"]),fields=b.fields)
end

function issue_pair!(book,a,b,at)
    teaching=B.induce(a,b)
    isnothing(teaching) && error("Independent witnesses do not determine one program")
    B.issue!(book,teaching,union(a.roots,b.roots),at)
end

function empty_trial(source_a,source_b,at,opening,seq)
    book=T.KnowledgeAdmissions()
    issuer=issue_pair!(book,source_a,source_b,at)
    issuer.article.body.acquired<2*seq || error("Premature binding")
    (;book,issuer,opening,seq,history=Dict{String,Vector{UInt8}}(),cases=Dict{String,NamedTuple}(),
      active=Dict{String,NamedTuple}(),used=String[],sample=Ref{Any}(nothing))
end

function issue!(t,q)
    exact(q,"op","sequence","before","visible","tasks","calls")
    seq=q["sequence"]
    seq==t.seq+1 && q["before"]==t.opening || error("Unbound pre-action query")
    image=frame(q["visible"])
    fresh=NamedTuple[]
    for r in q["tasks"]
        exact(r,"name","basis")
        name=r["name"]
        events=String.(r["basis"]["events"])
        haskey(t.cases,name) && error("Repeated task")
        b=request(r["basis"],[t.history[e] for e in events])
        t.cases[name]=(;b,events)
        push!(fresh,(;name,b.fields))
    end
    answers=NamedTuple[]
    votes=Set{Tuple{Int,Int}}()
    for r in q["calls"]
        exact(r,"name","instance","member","row")
        (;b,events)=t.cases[r["name"]]
        key=r["instance"]
        x=Int.(r["row"])
        n=r["member"]
        length(x)==8 && x[8]==image[n] && first(x)==first(first(b.rows)) &&
            (n,first(x)) ∉ votes || error("Wrong cache obligation or repeated vote")
        push!(votes,(n,first(x)))
        h=get!(t.active,key) do
            (;name=r["name"],member=n,issuer=t.issuer,observations=Tuple[],
              evidence=String[],grant=nothing,reader=nothing)
        end
        h.name==r["name"] && h.member==n && !isnothing(h.issuer) || error("Changed or denied reader")
        if isnothing(h.reader)
            result=B.generation!(t.book,h.issuer,b,key,events,2*seq)
            result.status===:read || error("Conditional instruction denied")
            rule=h.issuer.body.rule
            concrete=B.bind_shape(b,rule.shape)
            c=B.compile_reader(concrete,rule.program)
            result.value.fields==concrete.fields || error("Changed binding")
            h=merge(h,(;grant=result.receipt.id,reader=c))
            t.active[key]=h
            push!(t.used,h.grant)
        end
        h.grant ∉ t.book.index.invalid && h.issuer.article.id ∉ t.book.index.invalid || error("Stale grant")
        p=B.forecast(h.reader,b,h.issuer.body.rule,x,image)
        generation=h.issuer.article.body.version
        content=(;key,n,x,seq,grant=h.grant,source=h.issuer.article.id,generation,p.value,p.read)
        call="branch-call/"*T.response_digest(content)
        T.register_consumer!(t.book.index,call,(;kind=:branch_query,content);reads=[h.grant,t.opening])
        push!(t.used,call)
        push!(answers,(;content...,call))
        if isnothing(t.sample[]) && !isnothing(p.value) && generation==1
            t.sample[]=(;b,events,key,x,image,p,call)
        end
    end
    (;image,seq,wire=(;fresh,answers))
end

function settle!(t,pending,q)
    exact(q,"op","sequence","event","group","continuous","result")
    (;seq,image,wire)=pending
    event=q["event"]
    seq==q["sequence"] && !haskey(t.history,event) || error("Unissued or repeated receipt")
    result=frame(q["result"])
    t.history[event]=image
    outcomes=NamedTuple[]
    for a in wire.answers
        h=t.active[a.key]
        task=t.cases[h.name]
        actual=nothing
        amendment=nothing
        if q["continuous"] && q["group"]==event && !isnothing(a.value) &&
            event ∉ task.events && event ∉ h.evidence
            actual=Int(result[a.n]==first(a.x))
            push!(h.observations,(a.x,image,actual))
            push!(h.evidence,event)
            if a.value!=actual
                # Withdraw the failed permission, preserving the immutable
                # issue and raw receipt as evidence for the next search.
                T.invalidate_dependents!(t.book.index,[a.grant])
                a.call in t.book.index.invalid || error("Counterexample did not close its caller")
                rule=B.correct(task.b,h.observations;parent=t.issuer.body.rule.program)
                proof=sort!(unique([h.evidence;"observed/"*T.response_digest((;a,event,actual))]))
                changed=nothing
                if !isnothing(rule)
                    changed=B.issue!(t.book,rule,proof,2*seq+1;parent=a.source,generation=a.generation+1)
                    rule!=h.issuer.body.rule || error("Failed strategy reissued unchanged")
                end
                t.active[a.key]=merge(h,(;issuer=changed,grant=nothing,reader=nothing))
                amendment=(;closed=a.grant,rule,source=isnothing(changed) ? nothing : changed.article.id)
            end
        end
        push!(outcomes,(;a.key,actual,amendment))
    end
    merge(t,(;opening=event,seq)),(;outcomes)
end

function teardown!(t,source_a,source_b,alternate)
    sample=t.sample[]
    # This is a separate authorization after the last action. It cannot
    # modify any already issued row or grant retrospective credit.
    T.invalidate_dependents!(t.book.index,[source_b["test"]])
    t.issuer.article.id in t.book.index.invalid && issubset(t.used,t.book.index.invalid) ||
        error("Dependent call survived a missing teacher")
    renewed=issue_pair!(t.book,source_a,source(alternate),2*t.seq+1)
    renewed.article.id!=t.issuer.article.id && renewed.body==t.issuer.body || error("Changed definition or stale grant")
    rebuilt=nothing
    if !isnothing(sample)
        (;b,events,key,x,image,p,call)=sample
        denied=B.generation!(t.book,t.issuer,b,key,events,2*t.seq+2)
        denied.status===:withdrawn || error("Former authority was silently revived")
        ok=B.generation!(t.book,renewed,b,key,events,2*t.seq+2)
        ok.status===:read && ok.receipt.id ∉ t.book.index.invalid &&
            call in t.book.index.invalid && B.predict(B.compile_reader(b,ok.value.program),x,image)==p ||
            error("Failed reproof")
        rebuilt=(;key,old=call,fresh=ok.receipt.id,p.value)
    end
    (;retired=t.issuer.article.id,verified=length(t.used),renewed=renewed.article.id,rebuilt)
end

function main()
    t=pending=a=b=proof=nothing
    at=0
    for line in eachline(stdin)
        q=T.parse_json(line)
        op=q["op"]
        if op=="learn"
            exact(q,"op","teachers")
            isnothing(a) && length(q["teachers"])==2 || error("Repeated source authority")
            proof=q["teachers"]
            a,b=map(source,proof)
            at=2*maximum(s["through"] for s in proof)+1
            m=issue_pair!(T.KnowledgeAdmissions(),a,b,at)
            out=(;m.body,m.article.id)
        elseif op=="open"
            exact(q,"op","opening","sequence")
            isnothing(t) && !isnothing(a) || error("Duplicate or premature opening")
            t=empty_trial(a,b,at,q["opening"],q["sequence"])
            out=(;t.issuer.article.id)
        elseif op=="offer"
            !isnothing(t) && isnothing(pending) || error("Late or unpaired offer")
            pending=issue!(t,q)
            out=pending.wire
        elseif op=="settle"
            !isnothing(pending) || error("Payment without an offer")
            t,out=settle!(t,pending,q)
            pending=nothing
        elseif op=="close"
            exact(q,"op","alternate")
            !isnothing(t) && isnothing(pending) || error("Unsettled trial")
            out=teardown!(t,a,proof[2],q["alternate"])
            t=nothing
        else
            error("Unsupported operation")
        end
        println(stdout,T.JSON.json(out))
        flush(stdout)
    end
    isnothing(t) && isnothing(pending) || error("Unfinished branch experiment")
end

N.with_backend(N.contract()) do
    main()
end
