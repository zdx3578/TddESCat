# A failed binding is retained at its original input boundary. New,
# transferable port programs or a newly supplied public predecessor can
# make it computable. A new timestamp by itself cannot.
const WAITING_READS=SPACE*"read-obligations"
waiting_reads(book)=get(book.stats,WAITING_READS,(;entries=NamedTuple[])).entries

function suspend_binding!(book,job,proof)
    waiting=waiting_reads(book)
    any(r->r.job.id==job.id,waiting) && error("Repeated waiting binding")
    req=(;job,proof.key,blocked=nothing)
    book.stats[WAITING_READS]=(;entries=NamedTuple[waiting;req])
end

function teacher_tables(j)
    items=NamedTuple[]
    attach(r,t)=hasproperty(r,:sites) ? merge(t,(;r.sites)) : t
    for r in (j.a,j.b)
        append!(items,(attach(r,t) for t in r.training))
    end
    append!(items,[attach(r,r.holdout) for r in (j.a,j.b)])
    items
end

# Permute caller ports, never addresses. In particular, changing the
# selected producer does not allow its neighbouring roles to exchange.
local_role(slot,i)=i<=1 || i>slot ? i : i==2 ? slot : i-1
external_role(slot,i)=i<=1 || i>slot ? i : i==slot ? 2 : i+1

function read_hints(book,j,width,at,invalid)
    candidates=NamedTuple[]
    for schema in get(book.stats,PUBLISHED,(;schemas=String[])).schemas
        x=cleared(book,EDITS*schema,invalid)
        isnothing(x) && continue
        p=get(x,:portable,false)
        (p isa Bool || p.width!=width || x.through>=at || !isdisjoint(x.roots,j.roots)) && continue
        rule=last(x.chain)
        for pair in p.ports
            port=map(i->local_role(j.role,i),pair)
            push!(candidates,(;rule.id,port))
        end
    end
    candidates
end

struct BindingExpansion
    kind::Symbol
    origin::String
    demand::NamedTuple
    d::Any
    hints::Vector{NamedTuple}
    key::String
end

# A fixed historical table can be widened only with the same executable
# reader on every row, including both frozen counterexample-only rows.
function T.search_step!(k,s,e::BindingExpansion)
    req=e.demand
    j=req.job
    d=e.d
    at=2length(s.permissions)
    s.phase===:before && e.origin==s.prefix && j.seal==binding_seal(j) &&
        live(j,k.dependencies.invalid) && max(j.a.settled,j.b.settled)<at ||
        throw(ArgumentError("Changed or unconfirmed read obligation"))
    rows=teacher_tables(j)
    tests=binding_examples(j.a,j.b,j.ports)
    before=fibre_check(tests)
    !isempty(before.conflicts) || error("Discharged read obligation")
    stamped(state;port=nothing,origin=nothing,scanned=0,columns=BitVector[],after=before,
            sources=String[])=begin
        body=(;j.id,e.key,state,at,port,origin,scanned,columns,before,after,sources)
        (;body...,binding=T.semantic_hash((s.prefix,body)))
    end
    # Widening the argument list of an existing ancestor requires a
    # separate substitution proof. No unproved cast is attempted here.
    (!isnothing(j.ancestor) || isnothing(j.role) || j.portable===false ||
        !all(t->hasproperty(t,:raw) && hasproperty(t,:sites),rows)) && return stamped("unbound")
    width=length(first(rows).raw)
    all(t->0<t.at÷2<length(s.permissions) && first(t.roots)==s.permissions[t.at÷2+1] &&
        length(t.raw)==width && length(t.sites)==length(t.sample.truth) &&
        all(v->length(v)==length(t.sites),t.raw) && allunique(t.sites),rows) ||
        error("Incomplete binding sources")
    if !isnothing(d)
        d.anchor==s.anchor && d.before==s.prefix && D.source_ids(d)==s.permissions ||
            error("Unbound historical input")
    end
    limit=isnothing(d) ? 0 : minimum(t.at÷2 for t in rows)-1
    if limit>0
        order=T.ExperimentSearch.derive_order(N.CHANNEL[],length(s.permissions))
        all(i->order.input[i]==i-1,2:length(s.permissions)) || error("Unproved input order")
    end
    checked=0
    visited=Set{Tuple{Int,Int}}()
    function try_read(pair,origin)
        minimum(pair) < -limit && return nothing
        key=minmax(pair...)
        key in visited && return nothing
        push!(visited,key)
        # Search and eligibility use only the teaching rows. The two
        # held-out inputs are bound after a candidate passes.
        read(t)=reading(d,t.sites,t.at÷2,t.raw,pair)
        columns=BitVector[read(rows[i]) for i in eachindex(tests)]
        after=fibre_check(revise_columns(tests,columns))
        split_core(before,after) || return nothing
        append!(columns,read.(rows[end-1:end]))
        sources=String[]
        lag=max(0,-minimum(pair))
        if lag>0
            for t in rows
                append!(sources,s.permissions[t.at÷2-lag:t.at÷2])
            end
            unique!(sources)
            isdisjoint(sources,k.dependencies.invalid) || return nothing
        end
        stamped("expanded";port=pair,origin,scanned=checked,columns,after,sources)
    end
    for hint in e.hints
        checked+=1
        result=try_read(hint.port,hint.id)
        isnothing(result) || return result
    end
    for core in before.conflicts
        pair=separating_port(d,rows,nothing,core,limit)
        checked+=pair.scanned
        isnothing(pair.port) && continue
        result=try_read(pair.port,nothing)
        isnothing(result) || return result
    end
    stamped("unresolved";scanned=checked)
end

function open_read(k,book,s,d)
    for req in waiting_reads(book)
        j=req.job
        live(j,k.dependencies.invalid) || continue
        max(j.a.settled,j.b.settled)<2length(s.permissions) || continue
        valid=!isnothing(j.role) && hasproperty(j.a.holdout,:raw)
        hints=valid ? read_hints(book,j,length(j.a.holdout.raw),2length(s.permissions),k.dependencies.invalid) :
            NamedTuple[]
        key=T.semantic_hash((req.key,s.build,s.catalog,s.anchor,!isnothing(d),hints))
        req.blocked==key && continue
        return T.advance_search!(k,s,BindingExpansion(:before_use,s.prefix,req,d,hints,key))
    end
    nothing
end

function extended_teachers(j,port,columns)
    rows=teacher_tables(j)
    length(columns)==length(rows) || error("Missing reader inputs")
    extended=revise_columns(rows,columns)
    n=length(j.a.training)
    a=merge(j.a,(;training=extended[1:n],holdout=extended[end-1]))
    b=merge(j.b,(;training=extended[n+1:end-2],holdout=extended[end]))
    T.relation_witness(a)==T.relation_witness(b)==:observed || error("Broken parent edit")
    previous=j.portable===true ? Tuple{Int,Int}[] : j.portable.ports
    ports=Tuple{Int,Int}[previous;[map(i->external_role(j.role,i),port)]]
    allunique(ports) || error("Repeated read")
    portable=(;version=1,phase="before",width=length(first(rows).raw),ports)
    schema=T.semantic_hash(("extended-binding/v1",j.schema,portable))
    (;a,b,portable,schema)
end

function settle_read!(k,book,s,issue)
    isnothing(issue) && return nothing
    entries=copy(waiting_reads(book))
    i=findfirst(x->x.job.id==issue.id,entries)
    isnothing(i) && error("Unknown reader obligation")
    req=entries[i]
    j=req.job
    body=Base.structdiff(issue,(;binding=nothing))
    s.phase===:after && s.at==issue.at+1 &&
        issue.binding==T.semantic_hash((s.permissions[issue.at÷2],body)) &&
        j.seal==binding_seal(j) || error("Detached reader issue")
    result(state;schema=nothing)=(;j.id,issue.binding,state,schema)
    if !live(j,k.dependencies.invalid) || !issubset(j.roots,s.permissions) ||
            !issubset(issue.sources,s.permissions[1:issue.at÷2]) ||
            !isdisjoint(issue.sources,k.dependencies.invalid) || issue.origin in k.dependencies.invalid
        deleteat!(entries,i)
        payment=result("withdrawn")
    elseif issue.state=="expanded"
        lifted=extended_teachers(j,issue.port,issue.columns)
        ports=[j.ports;length(lifted.a.holdout.sample.view.headers)]
        support=unique(String[j.support;issue.sources;issue.binding;
            isnothing(issue.origin) ? String[] : [issue.origin]])
        next=merge(j,lifted,(;ports,support,pending=nothing))
        next=merge(next,(;seal=binding_seal(next)))
        check=fibre_check(binding_examples(next.a,next.b,next.ports))
        check==issue.after && split_core(issue.before,check) || error("Unproved read gain")
        deleteat!(entries,i)
        book.stats[BINDINGS]=(;jobs=NamedTuple[binding_jobs(book);next])
        payment=result("expanded";schema=next.schema)
    else
        issue.state in ("unbound","unresolved") || error("Unknown reader outcome")
        entries[i]=merge(req,(;blocked=issue.key))
        payment=result(issue.state)
    end
    book.stats[WAITING_READS]=(;entries)
    payment
end
