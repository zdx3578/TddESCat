# An unbound edit is itself a finite relation problem. Its inputs are
# programs verified on different parents. Its output is a program which
# can be rebound without the two parents, their addresses or answers.
include("FactorBindingChecks.jl")
include("FactorDistinctions.jl")
include("FactorReadObligations.jl")

const BINDINGS=SPACE*"bindings"
binding_jobs(book)=get(book.stats,BINDINGS,(;jobs=NamedTuple[])).jobs

function binding_seal(j)
    version=isnothing(j.ancestor) ? nothing : last(j.ancestor.chain).id
    T.semantic_hash((j.id,j.a,j.b,j.schema,j.portable,version,j.roots,j.support,j.ports,j.role))
end

function missing_binding!(book,a,b,schema,portable,ancestor,support;role=nothing)
    roots=sort!(unique([T.relation_teaching(a);T.relation_teaching(b)]))
    version=isnothing(ancestor) ? nothing : last(ancestor.chain).id
    id=T.semantic_hash((schema,version,a.parent,b.parent,a.settled,b.settled,roots))
    jobs=binding_jobs(book)
    any(j->j.id==id,jobs) && error("Repeated binding obligation")
    body=(;id,a,b,schema,portable,ancestor,roots,support,ports=Int[],pending=nothing,role)
    item=merge(body,(;seal=binding_seal(body)))
    book.stats[BINDINGS]=(;jobs=NamedTuple[jobs;item])
    id
end

function binding_examples(a,b,ports=Int[])
    examples=NamedTuple[]
    for r in (a,b), t in r.training
        (;view,output,truth)=t.sample
        lifted=binding_input(a,b,view,output,ports)
        push!(examples,(;t.at,t.roots,sample=T.relation_example(lifted,output,truth)))
    end
    examples
end

function inline_binding(a,b,program,ports=Int[])
    (;view,output)=a.holdout.sample
    interface=T.relation_interface(view.headers,output)
    children=T.ConceptTerm[T.relation_term(w.replacement,interface) for w in (a,b)]
    append!(children,(T.Slot(i-1) for i in ports))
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
    (;id,a,b,schema,portable,ancestor,support,pending,ports)=current
    report(state;core=Tuple{Int,Int}[],proof=nothing,graphs=NamedTuple[],link=nothing)=
        (;id,state,core,proof,graphs,link)
    live(current,k.dependencies.invalid) && issubset(current.roots,snap.permissions) ||
        return report("withdrawn")
    active=cleared(book,EDITS*schema,k.dependencies.invalid)
    parent=isnothing(ancestor) ? nothing : last(ancestor.chain)
    current.seal==binding_seal(current) &&
        max(a.settled,b.settled)<=snap.at || error("Changed or premature binding")
    if !isnothing(active) && (isnothing(parent) || last(active.chain).id!=parent.id)
        return report("superseded")
    end
    !isnothing(parent) && isnothing(active) && return report("withdrawn")
    examples=binding_examples(a,b,ports)
    !isnothing(pending) && examples!=pending.examples && error("Changed pending binding examples")
    core=indistinguishable(examples)
    if !isempty(core)
        proof=T.advance_search!(k,snap,BindingRead(:observed_use,snap.prefix,current))
        if !isnothing(proof.role)
            expanded=merge(current,(;ports=[ports;proof.role]))
            next=merge(expanded,(;seal=binding_seal(expanded)))
            book.stats[BINDINGS]=(;jobs=NamedTuple[binding_jobs(book);next])
        else
            suspend_binding!(book,current,proof)
        end
        return report("reading";core,proof)
    end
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
    (;certificate,graphs)=binding_candidates(current,examples,result.programs)
    proof=merge(proof,(;certificate))
    isempty(graphs) && return report("refuted";proof,graphs)
    if length(certificate.classes)>1
        remember_dispute!(book,current,graphs,certificate,snap)
        return report("ambiguous";proof,graphs)
    end
    chosen=representative(graphs,only(certificate.classes))
    rule=T.induce_relation_editor(a,b;ancestor=parent,composition=graphs[chosen],published=snap.at)
    rule.status==:generated || return report(String(rule.status);proof,graphs)
    link=publish!(k,book,schema,portable,rule,ancestor,unique([support;id]))
    isnothing(link) && return report("withdrawn";proof,graphs)
    report("generated";proof,graphs,link)
end
