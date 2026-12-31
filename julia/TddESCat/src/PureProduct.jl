# Finite product of a synthesized projection with the consumer. The
# first bit records the existential accumulator before its post-map.
# The second says whether the observed word contains a failed guard.
function extract(proof)
    proof.status=="verified" && certify(proof.body)==proof || return nothing
    b=proof.body
    b.handler==REL && length(b.ports)==1 && first(b.nodes).op=="input" || return nothing
    inner=outer=false
    axis=0
    for (i,n) in pairs(b.nodes)
        i==1 && continue
        n.args==[i-1] || return nothing
        if n.op=="image" && axis==0
            axis=n.axis
        elseif n.op=="complement"
            if iszero(axis)
                inner=!inner
            else
                outer=!outer
            end
        else
            return nothing
        end
    end
    iszero(axis) ? nothing : (;inner,outer,axis)
end

function challenge(proof,consumer)
    query=extract(proof)
    isnothing(query) && return state("transition")
    consumer in ("agreement","changed") || return state("consumer")
    transition(q,x)=(q[1] || xor(x,query.inner),q[2] || !x)
    answer(q)=xor(q[1],query.outer)
    expected(q)=xor(q[2],consumer=="agreement")
    initial=(false,false)
    queue=[(initial,Bool[])]
    reached=Set{Tuple{Bool,Bool}}()
    rows=NamedTuple[]
    bad=nothing
    cursor=1
    while cursor<=length(queue)
        current,path=queue[cursor]
        cursor+=1
        for x in (false,true)
            q=transition(current,x)
            q in reached && continue
            push!(reached,q)
            word=[path;x]
            domain=query.axis==1 ? (length(word),1) : (1,length(word))
            predicted=only(run(proof.body,[BitVector(word)],domain))
            predicted==answer(q) && expected(q)==(consumer=="agreement" ? all(word) : any(!,word)) ||
                error("Invalid transition translation")
            push!(rows,(;q,word,zero=transition(q,false),one=transition(q,true),predicted,goal=expected(q)))
            isnothing(bad) && predicted!=expected(q) && (bad=word)
            push!(queue,(q,word))
        end
    end
    # Fixed-support checks are independent of the generated traversal.
    canonical=NamedTuple[]
    for support in 1:3
        word=[x for (i,x) in enumerate((false,true)) if !iszero(support & 1<<(i-1))]
        domain=query.axis==1 ? (length(word),1) : (1,length(word))
        value=only(run(proof.body,[BitVector(word)],domain))
        goal=consumer=="agreement" ? all(word) : any(!,word)
        push!(canonical,(;word,value,goal))
    end
    all(r->r.value==r.goal,canonical)==isnothing(bad) || error("Conflicting completeness checks")
    (;status=isnothing(bad) ? "closed" : "refuted",proof.definition,consumer,query,
        start=(transition(initial,false),transition(initial,true)),rows,bad,canonical,
        authority=false)
end

function repair(samples,consumer)
    examples=copy(samples)
    history=NamedTuple[]
    while true
        cursor=T.relation_search(examples;binary=false)
        result=T.advance_relation!(cursor,examples;binary=false)
        while result.state=="pending"
            result=T.advance_relation!(cursor,examples;binary=false)
        end
        result.state=="complete" && !isempty(result.programs) ||
            return (;status="unproved",history,authority=false)
        sample=first(examples)
        added=NamedTuple[]
        count=length(examples)
        for graph in result.programs
            proof=relation(graph,sample.view,sample.output)
            report=challenge(proof,consumer)
            report.status=="unproved" && return (;status="unproved",history,authority=false)
            for ex in examples
                T.execute_relation(graph,ex.view,ex.output)==ex.truth==
                    run(proof.body,ex.view.inputs,ex.view.domain) || error("Counterexample replay drift")
            end
            push!(history,(;graph,proof,report,count))
            isnothing(report.bad) && continue
            word=report.bad
            domain=report.query.axis==1 ? (length(word),1) : (1,length(word))
            view=merge(sample.view,(;domain,inputs=[BitVector(word)]))
            # The target comes from the consumer, never the proposed wire.
            truth=Bool[consumer=="agreement" ? all(word) : any(!,word)]
            fresh=T.relation_example(view,sample.output,truth)
            fresh in examples && error("Repeated failed obligation")
            fresh in added || push!(added,fresh)
        end
        isempty(added) && return (;status="closed",history,authority=false)
        append!(examples,added)
    end
end
