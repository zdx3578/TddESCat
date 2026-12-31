# An unbound edit is itself a finite relation problem. Its inputs are
# programs verified on different parents. Its output is a program which
# can be rebound without the two parents, their addresses or answers.
const BINDINGS=SPACE*"bindings"
binding_jobs(book)=get(book.stats,BINDINGS,(;jobs=NamedTuple[])).jobs

function missing_binding!(book,a,b,schema,portable,ancestor,support)
    roots=sort!(unique([T.relation_teaching(a);T.relation_teaching(b)]))
    version=isnothing(ancestor) ? nothing : last(ancestor.chain).id
    id=T.semantic_hash((schema,version,a.parent,b.parent,a.settled,b.settled,roots))
    jobs=binding_jobs(book)
    any(j->j.id==id,jobs) && error("Repeated binding obligation")
    item=(;id,a,b,schema,portable,ancestor,roots,support,pending=nothing)
    book.stats[BINDINGS]=(;jobs=NamedTuple[jobs;item])
    id
end

function binding_examples(a,b)
    examples=NamedTuple[]
    for r in (a,b), t in r.training
        (;view,output,truth)=t.sample
        inputs=BitVector[T.execute_relation(q.replacement,view,output) for q in (a,b)]
        lifted=merge(view,(;inputs,roles=collect(eachindex(inputs)),headers=fill(output,length(inputs))))
        push!(examples,(;t.at,t.roots,sample=T.relation_example(lifted,output,truth)))
    end
    examples
end

function inline_binding(a,b,program)
    (;view,output)=a.holdout.sample
    interface=T.relation_interface(view.headers,output)
    children=[T.relation_term(w.replacement,interface) for w in (a,b)]
    terms=T.ConceptTerm[]
    for node in program
        push!(terms,iszero(node.port) ? T.Call(node.symbol,terms[node.args]) : children[node.port])
    end
    T.relation_program(last(terms),view.headers)
end

function binding_step!(k,book,snap;budget=4096)
    queue=binding_jobs(book)
    isempty(queue) && return nothing
    current=first(queue)
    book.stats[BINDINGS]=(;jobs=queue[2:end])
    (;id,a,b,schema,portable,ancestor,support,pending)=current
    report(state;core=Tuple{Int,Int}[],proof=nothing,graphs=NamedTuple[],link=nothing)=
        (;id,state,core,proof,graphs,link)
    live(current,k.dependencies.invalid) && issubset(current.roots,snap.permissions) ||
        return report("withdrawn")
    active=cleared(book,EDITS*schema,k.dependencies.invalid)
    parent=isnothing(ancestor) ? nothing : last(ancestor.chain)
    if !isnothing(active) && (isnothing(parent) || last(active.chain).id!=parent.id)
        return report("superseded")
    end
    !isnothing(parent) && isnothing(active) && return report("withdrawn")
    examples=isnothing(pending) ? binding_examples(a,b) : pending.examples
    core=indistinguishable(examples)
    isempty(core) || return report("reading";core)
    task=search_edit(k,snap,id,examples,pending,budget)
    result=task.result
    proof=(;result.state,result.tested,result.classes,result.aliases,result.programs,
        result.witnesses,result.signature,result.continuation)
    if result.state=="pending"
        # Round robin, one bounded slice per new paid activity. The
        # search itself remains bound to the original evidence.
        book.stats[BINDINGS]=(;jobs=NamedTuple[binding_jobs(book);merge(current,(;task.pending))])
        return report("pending";proof)
    end
    result.state=="complete" || return report(result.state;proof)
    # Training alone generated the candidates. Both original holdouts
    # can disprove them, but never pay the newly constructed program.
    graphs=Vector{NamedTuple}[]
    for program in result.programs
        graph=inline_binding(a,b,program)
        if all(r->T.execute_relation(graph,r.holdout.sample.view,1)==r.holdout.sample.truth,(a,b))
            graph in graphs || push!(graphs,graph)
        end
    end
    isempty(graphs) && return report("refuted";proof,graphs)
    length(graphs)==1 || return report("ambiguous";proof,graphs)
    rule=T.induce_relation_editor(a,b;ancestor=parent,composition=only(graphs),published=snap.at)
    rule.status==:generated || return report(String(rule.status);proof,graphs)
    link=publish!(k,book,schema,portable,rule,ancestor,unique([support;id]))
    isnothing(link) && return report("withdrawn";proof,graphs)
    report("generated";proof,graphs,link)
end
