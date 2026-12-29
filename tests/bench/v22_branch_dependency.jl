# Reuse the exact original producer. stdin is closed by the caller, so the
# line-oriented entry point cannot take additional requests in this audit.
include(joinpath(@__DIR__,"v22_branch_transfer.jl"))

function probe(book,issuer,b,events,key,at,x,f)
    grant=B.generation!(book,issuer,b,key,events,at)
    if grant.status!==:read
        return (;status=grant.status)
    end
    rule=issuer.body.rule
    r=B.compile_reader(B.bind_shape(b,rule.shape),rule.program)
    value=B.forecast(r,b,rule,x,f)
    (;status=:read,id=grant.receipt.id,value...)
end

function recheck(t,proof,claim,input,at)
    key=claim["instance"]
    (;b,events)=t.cases[claim["reader"]]
    h=t.active[key]
    child=h.issuer
    parent=t.issuer
    trigger=claim["event"]
    unique=claim["amendment"]["source"]
    closed=claim["amendment"]["closed"]
    child.article.id==unique && child.article.body.parents==(parent.article.id,) &&
        trigger in child.roots && h.evidence==[trigger] &&
        closed in t.book.index.invalid && claim["call"] in t.book.index.invalid ||
        error("Expected the original counterexample to be the only observation of this reader")
    rule=B.correct(b,h.observations;parent=parent.body.rule.program)
    rule==child.body.rule && isnothing(B.correct(b,Tuple[];parent=parent.body.rule.program)) ||
        error("Missing or unneeded observation")
    x=input.x
    f=input.f
    grant=h.grant
    current=deepcopy(t.book)
    answer=probe(current,child,b,events,key,at,x,f)
    answer.status===:read && answer.value==input.y || error("Different conditional reply: $answer")
    previous=probe(deepcopy(t.book),parent,b,events,key,at,x,f)
    previous.status===:read && previous.value!=answer.value || error("The claimed change is ineffective")
    controls=NamedTuple[]
    for (kind,removed) in ((:first,proof[1]["test"]),(:second,proof[2]["test"]),
                          (:observed,trigger),(:witness,only(filter(s->startswith(s,"observed/"),child.roots))))
        book=deepcopy(current)
        T.invalidate_dependents!(book.index,[removed])
        denied=probe(book,child,b,events,key,at+1,x,f)
        p=probe(book,parent,b,events,key,at+1,x,f)
        ancestor=kind in (:first,:second)
        gone=book.index.invalid
        child.article.id in gone && answer.id in gone && denied.status===:withdrawn &&
            (parent.article.id in gone)==ancestor && p.status==(ancestor ? :withdrawn : :read) &&
            (isnothing(grant) || grant in gone) &&
            (isnothing(input.call) || input.call in gone) ||
            error("A missing payment or ancestor still has an active reader")
        rebound=nothing
        if kind===:second
            fresh=issue_pair!(book,source(proof[1]),source(proof[3]),at+2)
            fresh.body==parent.body && fresh.article.id!=parent.article.id || error("No alternative proof")
            new_rule=B.correct(b,h.observations;parent=fresh.body.rule.program)
            rebuilt=B.issue!(book,new_rule,child.roots,at+3;parent=fresh.article.id,generation=2)
            retried=probe(book,rebuilt,b,events,key,at+4,x,f)
            old=probe(book,child,b,events,key,at+4,x,f)
            rebuilt.article.id!=unique && rebuilt.body==child.body &&
                retried.status===:read && retried.id!=answer.id && retried.value==answer.value &&
                old.status===:withdrawn && retried.id ∉ gone && answer.id in gone ||
                error("Alternative formation revived an old permission")
            rebound=(;parent=fresh.article.id,child=rebuilt.article.id,retried,old=old.status)
        elseif kind in (:observed,:witness)
            refused=try
                B.issue!(book,rule,child.roots,at+2;parent=parent.article.id,generation=2)
                false
            catch ex
                ex isa ArgumentError && ex.msg=="Missing proof" || rethrow()
                true
            end
            refused || error("Re-signed unsupported revision")
        end
        push!(controls,(;kind,removed,child=denied.status,parent=p.status,rebound))
    end
    (;parent=parent.article.id,child=child.article.id,child.roots,grant,call=input.call,
      replayed=answer,prior=previous,controls)
end

function diagnostic(q)
    proof=q["proofs"]
    a,b=source(proof[1]),source(proof[2])
    t=empty_trial(a,b,2*max(proof[1]["through"],proof[2]["through"])+1,q["opening"],64)
    t.issuer.article.id==q["teacher"] || error("Substituted parent")
    claim=q["claim"]
    question=saved=counterexample=nothing
    for block in q["transactions"]
        pending=issue!(t,block["offer"])
        T.response_digest(pending.wire)==T.response_digest(block["wire"]) || error("Changed original issuance")
        for reply in pending.wire.answers
            reply.key==claim["instance"] || continue
            if reply.seq==claim["sequence"]
                counterexample=(;x=reply.x,f=pending.image,y=claim["actual"],call=nothing)
                reply.call==claim["call"] && reply.value==claim["expected"] || error("Changed refutation")
            elseif reply.seq>claim["sequence"]
                isnothing(question) && !isnothing(reply.value) && reply.generation==2 ||
                    error("Repeated or unreadable intervention")
                question=(;x=reply.x,f=pending.image,y=reply.value,reply.call)
                saved=deepcopy(t)
            end
        end
        t,out=settle!(t,pending,block["settle"])
        T.response_digest(out)==T.response_digest(block["paid"]) || error("Different actual payment")
        if t.seq==claim["sequence"]
            saved=deepcopy(t)
        end
    end
    isnothing(counterexample) && error("Missing counterexample")
    test=isnothing(question) ? counterexample : question
    record=recheck(saved,proof,claim,test,2*t.seq+2)
    (;record,source=isnothing(question) ? "prior_input_only" : "observed_call",
      transactions=t.seq-64,authorized=false)
end

N.with_backend(N.contract()) do
    result=diagnostic(T.parse_json(read(only(ARGS),String)))
    println(stdout,T.JSON.json(result))
end
