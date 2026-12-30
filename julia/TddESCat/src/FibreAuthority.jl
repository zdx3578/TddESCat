"""Audited compilation, independent receipts and local revocation for FibreInvention.

The registered object is a *generator*. Its result contains only terms
specialised to the previously visible three-frame interface. A call on a
future frame is a separate consumer. Assertions of payment never license
one another, or a world action.
"""
module FibreAuthority
import ..FibreInvention as F
const T=parentmodule(@__MODULE__).TddESCat
const N=T.NativeActionCategory
const REQUIREMENTS=(:prior,:own,:valid)
const INPUTS=(:ordered_conflict,:history)

function clauses(p,address="")
    p isa F.Clause || return NamedTuple[]
    vcat([(;address,p.arity,p.code)],clauses(p.miss,address*"0"),clauses(p.hit,address*"1"))
end

function publish!(book,program,at,proof;parent=nothing,scope=())
    ancestors=String[]
    old=NamedTuple[]
    generation=1
    if !isnothing(parent)
        parent.article.body.acquired<at || throw(ArgumentError("Future generator"))
        push!(ancestors,parent.article.id)
        generation+=parent.body.generation
        old=clauses(parent.program)
        !isequal(F.syntax(program),parent.body.term) || throw(ArgumentError("Unchanged correction"))
    end
    terms=clauses(program)
    changes=(;kept=intersect(old,terms),deleted=setdiff(old,terms),added=setdiff(terms,old))
    isempty(changes.deleted) || throw(ArgumentError("Unsupported rewriting of a paid branch"))
    body=(;generation,scope,term=F.syntax(program),changes)
    roots=sort!(unique(String[proof...]))
    !isempty(roots) && isdisjoint(roots,book.index.invalid) || throw(ArgumentError("No live support"))
    token=T.response_digest((;roots,at,body,ancestors))
    article=T.knowledge_source(:program,"fibre/"*token,generation,at,body;
        premises=REQUIREMENTS,inputs=INPUTS,output=:read_program,parents=ancestors)
    id=T.install_knowledge!(book,article)
    T.register_consumer!(book.index,id,(;kind=:knowledge_source,article,proof_paths=[roots]);reads=ancestors)
    (;article,body,program,roots)
end

struct Bank
    book::T.KnowledgeAdmissions
    base::NamedTuple
    seed::Vector{Tuple{F.Graph,Bool}}
    current::Dict{Tuple,NamedTuple}
    samples::Dict{Tuple,Vector{Tuple{F.Graph,Bool}}}
    evidence::Dict{Tuple,Set{String}}
    grants::Dict{String,NamedTuple}
    pending::Dict{String,NamedTuple}
    function Bank(teachers,at;book=T.KnowledgeAdmissions())
        teaching=F.induce(teachers)
        base=publish!(book,teaching.root,at,union(teachers[1].roots,teachers[2].roots))
        new(book,base,teaching.sample,Dict(),Dict(),Dict(),Dict(),Dict())
    end
    # The persistent ledger contains only data. Compile the selected
    # sources into an ephemeral bank for the present request.
    function Bank(book,base,current)
        for p in Iterators.flatten(((base,),values(current)))
            book.latest[(:program,p.article.body.locator)]=p.article
        end
        new(book,base,Tuple{F.Graph,Bool}[],current,Dict(),Dict(),Dict(),Dict())
    end
end
issuer(b,scope)=get(b.current,scope,b.base)
confirmed(b,p)=p.article.id ∉ b.book.index.invalid &&
    get(b.book.latest,(:program,p.article.body.locator),nothing)==p.article &&
    T.response_digest(p.body)==p.article.body.definition && F.syntax(p.program)==p.body.term

function compile!(b,history,events,reader,at;clients=String[])
    length(history)==2 && all(h->!isempty(h) && issorted(h) && allunique(h) &&
        all(v->length(v)==3 && F.pattern(v)==v,h),history) ||
        throw(ArgumentError("Invalid marked interface"))
    scope=minimum(history)
    p=issuer(b,scope)
    query=(;history,events=Tuple(events))
    verify=q->(;prior=p.article.body.acquired<at,
        own=length(q.events)==3 && allunique(q.events) && isdisjoint(q.events,b.base.roots),
        valid=confirmed(b,p))
    programs=map(h->F.lower(p.program,h),history)
    result=T.read_knowledge!(b.book,p.article,p.body,query;purpose=:computation,reader,at,
           inputs=INPUTS,output=:read_program,verify,reads=union(events,clients)) do _
        (;programs=map(F.syntax,programs))
    end
    result.status===:read || return result
    grant=merge(result,(;history,scope,events=Tuple(events),programs))
    b.grants[result.receipt.id]=grant
end
function authorized(b,g)
    g.status===:read && g.receipt.id ∉ b.book.index.invalid &&
        get(b.grants,g.receipt.id,nothing)===g &&
        g.receipt.source==issuer(b,g.scope).article.id && confirmed(b,issuer(b,g.scope)) &&
        T.response_digest((;programs=map(F.syntax,g.programs)))==g.receipt.answer
end

# The native equalizer decides membership. At rank two only pairs whose
# unary projections match the required marginals need to be represented.
label(s)=parse(Int,s)
function equality(g,rank,code)
    test=label(code)
    if rank==1
        ids=sort!(first.(collect(values(g.bins))))
        hit=findfirst(N.equalize([(label(g.colours[i]),test) for i in ids]))
        return isnothing(hit) ? Int[] : [g.sites[ids[hit]]],length(ids)
    end
    left,right=code[1:4],F.pattern(code[5:8])
    pairs=NTuple{2,Int}[]
    for (i,u) in enumerate(g.words)
        colour=g.colours[i]
        other=colour==left ? right : colour==right ? left : continue
        haskey(g.bins,other) && !allequal(u) || continue
        for j in g.bins[other]
            i<j && !allequal(g.words[j]) && push!(pairs,(i,j))
        end
    end
    hit=findfirst(N.equalize([(label(F.joint(g.words[i],g.words[j])),test) for (i,j) in pairs]))
    isnothing(hit) ? Int[] : [g.sites[k] for k in pairs[hit]],length(pairs)
end

function execute(program,g)
    checks=Any[]
    tested=[0,0]
    while program isa F.Clause
        proof,n=equality(g,program.arity,program.code)
        tested[program.arity]+=n
        push!(checks,Any[program.arity,program.code,proof])
        program=isempty(proof) ? program.miss : program.hit
    end
    (;value=program,checks,tested)
end
fingerprint(problem)=map(p->(;frames=map(T.content_hash,p[1].frames),value=p[2]),problem)

read!(b,grant,problem,before,at,tag)=only(read_many!(b,grant,problem,before,at,[tag]))
function read_many!(b,grant,problem,before,at,tags)
    authorized(b,grant) && at>=grant.receipt.at && before ∉ b.book.index.invalid &&
        !isempty(tags) && allunique(tags) &&
        grant.history==map(p->F.scope(p[1]),problem) &&
        problem[1][2]!=problem[2][2] || throw(ArgumentError("Unbound or stale query"))
    a,z=map((p,part)->execute(p,part[1]),grant.programs,problem)
    answer=a.value===true && z.value===false ? problem[1][2] :
           a.value===false && z.value===true ? problem[2][2] : nothing
    answer==F.invoke(issuer(b,grant.scope).program,problem).value ||
        error("Compilation disagrees with unbound term")
    checks=[a.checks,z.checks]
    key=grant.receipt.id
    digest=T.response_digest(fingerprint(problem))
    map(eachindex(tags)) do i
        tag=tags[i]
        content=(;key,before,at,tag,digest,checks,answer)
        call="fibre-call/"*T.response_digest(content)
        haskey(b.book.index.owners,call) && throw(ArgumentError("Duplicate query"))
        T.register_consumer!(b.book.index,call,(;kind=:fibre_query,content);reads=[key,before])
        if !isnothing(answer)
            b.pending[call]=(;grant,before,at,digest,answer)
        end
        (;answer,checks,call,tested=i==1 ? a.tested.+z.tested : [0,0])
    end
end

function revise!(b,history,records,at)
    !isempty(records) && allunique(r.call for r in records) && allequal(r.event for r in records) ||
        throw(ArgumentError("Not a single settlement"))
    scope=minimum(history)
    p=issuer(b,scope)
    history_roots=get!(Set{String},b.evidence,scope)
    event=first(records).event
    !isempty(event) && event ∉ history_roots && event ∉ b.base.roots && event ∉ b.book.index.invalid ||
        throw(ArgumentError("Repeated evidence"))
    support=Set([event])
    batch=Tuple{F.Graph,Bool}[]
    for r in records
        h=get(b.pending,r.call,nothing)
        !isnothing(h) && h.grant.scope==scope && authorized(b,h.grant) &&
            r.call ∉ b.book.index.invalid && h.at+1==at && r.event==r.group &&
            event!=h.before && event ∉ h.grant.events && r.expect==h.answer &&
            T.response_digest(fingerprint(r.problem))==h.digest ||
            throw(ArgumentError("Unpaid, mutated or stale receipt"))
        append!(batch,F.facts(r.problem,r.actual))
        union!(support,h.grant.events)
        push!(support,h.before,"observed/"*T.response_digest((;r.call,r.actual,event)))
    end
    sample=get!(()->copy(b.seed),b.samples,scope)
    failure=any(r->r.expect!=r.actual,records)
    program=failure ? F.solve(vcat(sample,batch),p.program) : p.program
    foreach(r->delete!(b.pending,r.call),records)
    union!(history_roots,support)
    append!(sample,batch)
    failure || return nothing
    child=publish!(b.book,program,at,history_roots;scope,parent=p)
    stale=[id for (id,g) in b.grants if g.scope==scope && g.receipt.source==p.article.id]
    T.invalidate_dependents!(b.book.index,stale)
    all(r->r.call in b.book.index.invalid,records) || error("Refuted grant survived")
    b.current[scope]=child
end
end
