# Transfer only a computation. All artifacts kept in checkpoints are
# ordinary data. Later authentication reconstructs the teaching problem
# and every changed subprogram. No function or opaque worker is saved.
function fibre_store()
    (;verified=Dict{Tuple{String,Int},NamedTuple}(),pool=NamedTuple[],
        roots=String[],proofs=Dict{String,Vector{NamedTuple}}(),sources=Dict{String,NamedTuple}(),
        current=Dict{Tuple,String}(),batches=Dict{Tuple,Vector{NamedTuple}}(),
        granted=Dict{Tuple,Vector{String}}())
end

function fibre_candidate(t,programs=nothing)
    f=t.failure
    !isnothing(f) && length(t.events)==length(t.target)==length(t.rows)==3 &&
        length(f.ports)==1 && allunique(t.groups) && allunique(t.events) &&
        allequal(first.(t.rows)) && 0<only(f.ports)<length(first(t.rows)) &&
        t.rows[1][only(f.ports)+1]!=t.rows[2][only(f.ports)+1] &&
        all(r->r[only(f.ports)+1]!=-1,t.rows) && valid_repair(t,programs)
end

fibre_frame(frame)=vec(permutedims(frame))
function fibre_lesson(t)
    t.created<2t.verified_at<2t.through && length(t.events)==3 &&
        allunique([t.events;t.verified;t.test]) && issubset([t.events;t.verified;t.test],t.roots) &&
        allunique(t.roots) && all(s->!isempty(s),t.roots) && !isempty(t.role) &&
        t.issued+1==t.settled<=t.created && t.probe ∉ t.rows &&
        length(first(t.rows))==length(t.probe) && t.probe[1]==t.rows[1][1] ||
        throw(ArgumentError("Unverified or repeated teaching query"))
    p=FibreInvention.target(t.rows,t.labels,t.ports,t.events,t.raw,t.visible)
    t.old==first(p)[2]!=last(p)[2] && any(v->v[2]==t.actual,p) ||
        throw(ArgumentError("Unpaid prediction or unrelated answer"))
    (;role=t.role,roots=t.roots,probe=p,t.actual)
end
function imported_fibre(q)
    x=q["origins"]
    f=q["old"]
    ports=Int.(x["old"])
    f["ports"]==ports && f["row"]==3 && f["event"]==last(x["events"]) &&
        response_digest(f["program"])==response_digest(term_shape(revision_term(Slot(0),ports))) ||
        throw(ArgumentError("Not a failed literal projection"))
    frame(x)=length(x)==8192 ? hex2bytes(x) : throw(ArgumentError("Truncated observation"))
    (;role=q["role"],roots=sort!(String.(q["roots"])),events=String.(x["events"]),
      verified=q["verified"],test=q["test"],verified_at=q["verified_at"],through=q["through"],
      created=q["created"],issued=f["issued"],settled=f["settled"],old=f["expected"],ports,
      rows=[Int.(r) for r in x["rows"]],labels=Int.(x["labels"]),probe=Int.(q["probe"]),
      raw=Tuple(frame.(q["raw"])),visible=frame(q["visible"]),actual=q["actual"])
end

function fibre_proof(t)
    compact=merge(t,(;raw=map(content_hash,t.raw),visible=content_hash(t.visible)))
    "fibre-example/"*response_digest(compact)
end
function fibre_teacher(t)
    lesson=fibre_lesson(t)
    merge(lesson,(;roots=[lesson.roots;fibre_proof(t)]))
end
function fibre_root(ledger,invalid)
    isempty(ledger.roots) && return nothing
    root=last(ledger.roots)
    root in invalid ? nothing : root
end
fibre_data(issuer)=(;issuer.article,issuer.body,issuer.roots)
function fibre_issuer(data)
    merge(data,(;program=FibreInvention.restore(data.body.term)))
end
function publish_fibres!(index,ledger,lessons,at)
    all(t->2t.through<at,lessons) && isnothing(fibre_root(ledger,index.invalid)) ||
        throw(ArgumentError("Future or duplicate teaching source"))
    teachers=map(fibre_teacher,lessons)
    bank=FibreAuthority.Bank(teachers,at;book=KnowledgeAdmissions(index))
    p=bank.base
    id=p.article.id
    push!(ledger.roots,id)
    ledger.proofs[id]=lessons
    ledger.sources[id]=fibre_data(p)
    empty!(ledger.current)
    empty!(ledger.granted)
    (;id,p.body.generation,p.body.term)
end
function install_fibre_teachers!(knowledge,rows,sequence)
    tasks=knowledge.constructions.method_tasks
    isempty(tasks) && length(rows)==2 || throw(ArgumentError("Transfer requires an empty library"))
    lessons=NamedTuple[imported_fibre(q) for q in rows]
    h=revision_history(knowledge,8)
    source=publish_fibres!(knowledge.dependencies,h.fibre,lessons,2sequence+1)
    tasks[REVISION_HISTORY]=merge(h,(;sequence))
    source
end

# The teacher pool receives only gaps that were actually signed, after a
# different paid success of the same repaired reader. One group can never
# manufacture the two required teaching observations.
function fibre_teach!(index,history,plan,probes,frame,after,answers,event)
    ledger=history.fibre
    !isnothing(fibre_root(ledger,index.invalid)) && return nothing
    for q in probes
        t=history.active[q.id]
        actual=t.purpose===:terminal ? revision_at(after,q.member) :
            get(answers,(t.purpose,t.rows[1][1],q.member),nothing)
        (actual==t.failure.expected || actual==last(t.target)) || continue
        first=ledger.verified[(q.id,q.member)]
        roots=sort!(unique(String[t.events;t.groups;t.dependencies;t.teaching;first.before;
            first.event;plan.before;event]))
        event ∉ t.events && event!=first.event && isdisjoint(roots,index.invalid) || continue
        info=(;role=String(t.purpose),roots,t.events,verified=first.event,test=event,
            verified_at=first.sequence,through=plan.sequence,created=t.at,t.failure.issued,
            t.failure.settled,old=t.failure.expected,t.failure.ports,rows=q.rows,
            labels=t.target,probe=q.probe,raw=fibre_raw(history,t),visible=fibre_frame(frame),actual)
        latest=fibre_teacher(info)
        for previous in ledger.pool
            previous.role!=latest.role && isdisjoint(previous.roots,latest.roots) &&
                isdisjoint(previous.roots,index.invalid) || continue
            teachers=[fibre_teacher(previous),latest]
            sample=vcat((FibreInvention.facts(v.probe,v.actual) for v in teachers)...)
            root=FibreInvention.solve(sample)
            all(v->FibreInvention.invoke(root,v.probe).value==v.actual,teachers) || continue
            return publish_fibres!(index,ledger,NamedTuple[previous,info],2plan.sequence+1)
        end
        any(l->l.test==event && l.role==info.role,ledger.pool) || push!(ledger.pool,info)
    end
    nothing
end
