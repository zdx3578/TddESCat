"""Generate pure refinements with a learnt order of restrictions and partial returns.

Only an ordered instruction vector and (after feedback) an equality partition
travel between problems. No screen address, target, call site or role does.
A positive instruction asks whether the answer factors through that prefix
on this fibre. A negative one only restricts the fibre.
"""
module BranchRevisions
import TddESCat as T

struct Basis
    rows::Vector{Vector{Int}}
    labels::Vector{Int}
    raw::Vector{Vector{UInt8}}
    fields::Vector{Int}
end
function lookup(row,raw,p)
    p<0 && return -p<=length(raw) ? Int(raw[-p]) : -1
    p<length(row) ? row[p+1] : -1
end
column(b,p)=Int[lookup(row,f,p) for (row,f) in zip(b.rows,b.raw)]
probes(b)=Iterators.flatten((1:length(first(b.rows))-1,-1:-1:-length(first(b.raw))))
extend(b,p)=Basis(b.rows,b.labels,b.raw,[b.fields;p])
function conflicts(b,ports)
    groups=Dict{Tuple,Int}()
    for i in eachindex(b.rows)
        key=(first(b.rows[i]),(lookup(b.rows[i],b.raw[i],p) for p in ports)...)
        get!(groups,key,b.labels[i])==b.labels[i] || return true
    end
    false
end

function refine(rows,labels,old,raw=[UInt8[] for _ in rows])
    1<=length(old)<=2 && allunique(old) && !isempty(rows) &&
        length(rows)==length(labels)==length(raw) && allequal(length.(rows)) &&
        allequal(length.(raw)) && !isempty(first(rows)) && all(r->first(r)!=-1,rows) || return
    b=Basis(rows,labels,raw,old)
    all(p->p>0 && -1 ∉ column(b,p),old) && conflicts(b,old) || return
    for p in probes(b)
        p in old && continue
        if -1 ∉ column(b,p) && !conflicts(b,[old;p])
            return extend(b,p)
        end
    end
    nothing
end

struct Reader
    width::Int
    fields::Vector{Int}
    heads::Set{Int}
    fibres::Vector{Dict{Tuple,Union{Nothing,Int}}}
    program::Vector{Int}
end

# A query performs a dictionary lookup per read. The verifier in Python
# independently restricts the set of raw exemplars instead of sharing this trie.
function compile_reader(b,program)
    m=length(b.fields)
    1<=m<=3 && sort(abs.(program))==collect(1:m) && last(program)>0 ||
        throw(ArgumentError("Unbound or incomplete read program"))
    fields=b.fields[abs.(program)]
    keys=Tuple[(first(r),) for r in b.rows]
    fibres=Dict{Tuple,Union{Nothing,Int}}[]
    for p in fields
        table=Dict{Tuple,Union{Nothing,Int}}()
        for (i,x) in pairs(column(b,p))
            x==-1 && throw(ArgumentError("Missing source cell"))
            key=(keys[i]...,x)
            keys[i]=key
            if get!(table,key,b.labels[i])!=b.labels[i]
                table[key]=nothing
            end
        end
        push!(fibres,table)
    end
    any(isnothing,values(last(fibres))) && throw(ArgumentError("Conflicting full projection"))
    Reader(length(first(b.rows)),fields,Set(first.(b.rows)),fibres,program)
end

function predict(c,row,raw=UInt8[])
    read=Int[]
    length(row)==c.width && first(row) in c.heads || return (;value=nothing,read)
    key=(first(row),)
    for (p,table,action) in zip(c.fields,c.fibres,c.program)
        push!(read,p)
        x=lookup(row,raw,p)
        x==-1 && break
        key=(key...,x)
        haskey(table,key) || break
        output=table[key]
        action>0 && !isnothing(output) && return (;value=output,read)
    end
    (;value=nothing,read)
end

function enumerate_programs(visit,n)
    1<=n<=3 || return
    prefix=Int[]
    function walk()
        length(prefix)==n && return visit(copy(prefix))
        for i in 1:n
            i in prefix || -i in prefix || begin
                push!(prefix,i)
                walk()
                if length(prefix)<n
                    prefix[end]=-i
                    walk()
                end
                pop!(prefix)
            end
        end
    end
    walk()
end

function consistent(b,observations)
    out=NamedTuple[]
    enumerate_programs(length(b.fields)) do program
        c=compile_reader(b,program)
        work=0
        tests=0
        for (q,f,paid) in Iterators.flatten((observations,zip(b.rows,b.raw,b.labels)))
            a=predict(c,q,f)
            a.value==paid || return
            work+=length(a.read)
            key=(first(q),)
            for (i,p) in pairs(a.read)
                tests+=count(eachindex(b.rows)) do j
                    (first(b.rows[j]),(lookup(b.rows[j],b.raw[j],k) for k in a.read[1:i-1])...)==key
                end
                key=(key...,lookup(q,f,p))
            end
        end
        push!(out,(;program,work,tests))
    end
    out
end

function learn(b,q,f,paid)
    empty=Vector{Int}[]
    isnothing(b) && return empty
    all(p->conflicts(b,[p]),b.fields) && !isnothing(paid) || return empty
    joint=-collect(eachindex(b.fields))
    joint[end]*=-1
    isnothing(predict(compile_reader(b,joint),q,f).value) || return empty
    [s.program for s in consistent(b,[(q,f,paid)])]
end

function induce(a,b)
    a.role!=b.role && !isempty(a.roots) && !isempty(b.roots) && isdisjoint(a.roots,b.roots) || return
    common=intersect(a.terms,b.terms)
    length(common)==1 || return
    (;program=only(common),shape=Int[])
end

function pattern(values)
    ids=Dict{Int,Int}()
    [get!(ids,v,length(ids)+1) for v in values]
end
function bind_shape(b,wanted)
    isempty(wanted) && return b
    length(b.fields)<3 || return
    for p in probes(b)
        p in b.fields && continue
        xs=column(b,p)
        -1 ∉ xs && !allequal(xs) && pattern(xs)==wanted && return extend(b,p)
    end
    nothing
end

# Align output fibres at two values of one argument. Every partial one-to-one
# relation on a finite set admits a permutation extension. A missing target
# has a unique image iff just one codomain element remains unused.
function transport(b,q,f,axis)
    length(b.fields)==2 && axis in (1,2) && length(q)==length(first(b.rows)) || return
    a,z=b.fields[axis],b.fields[3-axis]
    x=lookup(q,f,a)
    context=lookup(q,f,z)
    -1 in (x,context) && return
    slices=Dict{Int,Dict{Int,Int}}()
    alphabet=Set{Int}()
    for (row,image,y) in zip(b.rows,b.raw,b.labels)
        first(row)==first(q) || continue
        get!(Dict{Int,Int},slices,lookup(row,image,a))[lookup(row,image,z)]=y
        push!(alphabet,y)
    end
    haskey(slices,x) && !haskey(slices[x],context) || return
    goal=slices[x]
    images=Set{Int}()
    for s in values(slices)
        haskey(s,context) || continue
        left=Dict{Int,Int}()
        right=Dict{Int,Int}()
        consistent=true
        for (k,y) in s
            haskey(goal,k) || continue
            w=goal[k]
            if get!(left,y,w)!=w || get!(right,w,y)!=y
                consistent=false
                break
            end
        end
        consistent && !isempty(left) || continue
        if haskey(left,s[context])
            push!(images,left[s[context]])
        else
            union!(images,setdiff(alphabet,keys(right)))
        end
        length(images)>1 && return
    end
    length(images)==1 ? only(images) : nothing
end

function forecast(c,b,rule,q,f)
    haskey(rule,:transport) || return predict(c,q,f)
    axis=rule.transport
    value=transport(b,q,f,axis)
    isnothing(value) && (value=predict(c,q,f).value)
    (;value,read=[b.fields[axis],b.fields[3-axis]])
end

function correct(b,observations;parent=nothing)
    isempty(observations) && return
    any(o->isnothing(last(o)),observations) && return
    function select(v,shape)
        options=consistent(v,observations)
        isempty(options) && return
        c=argmin(x->(x.work,x.tests,Tuple(abs.(x.program)),Tuple(-x.program)),options)
        (;c.program,shape)
    end
    first=select(b,Int[])
    !isnothing(first) && return first
    if !isnothing(parent) && length(b.fields)==2
        c=compile_reader(b,parent)
        for axis in (1,2)
            r=(;program=parent,shape=Int[],transport=axis)
            all(forecast(c,b,r,q,f).value==y for (q,f,y) in observations) && return r
        end
    end
    length(b.fields)<3 || return
    seen=Set{Vector{Int}}()
    for p in probes(b)
        p in b.fields && continue
        xs=column(b,p)
        (-1 in xs || allequal(xs)) && continue
        shape=pattern(xs)
        shape in seen && continue
        push!(seen,shape)
        amended=select(extend(b,p),shape)
        !isnothing(amended) && return amended
    end
    nothing
end

const REQUIREMENTS=(:before,:disjoint,:replayed)
const INPUTS=(:failed_key,:visible_columns,:prior_conflicts)

function issue!(book,rule,support,at;parent=nothing,generation=1)
    roots=sort!(unique(collect(String,support)))
    length(roots)>=2 && isdisjoint(roots,book.index.invalid) || throw(ArgumentError("Missing proof"))
    m=length(rule.program)
    1<=m<=3 && sort(abs.(rule.program))==collect(1:m) && last(rule.program)>0 ||
        throw(ArgumentError("Invalid refinement"))
    !haskey(rule,:transport) || (rule.transport in (1,2) && m==2 && isempty(rule.shape)) ||
        throw(ArgumentError("Invalid transport"))
    # Separate the graph rewrite for binding the fields from the positions
    # where its compiled classifier may return before the final join.
    old=T.revision_term(T.Slot(0),1:m-1)
    term=T.revision_term(T.Slot(0),abs.(rule.program))
    dpo=T.revision_pushouts(old,term,m+1)
    dpo.status===:rewritten || error("Invalid refinement boundary")
    body=(;rule,source=T.term_shape(old),target=T.term_shape(term),dpo.kept,dpo.deleted,dpo.added)
    parents=isnothing(parent) ? String[] : [parent]
    token=T.response_digest((;roots,at,body,parents))
    article=T.knowledge_source(:program,"branch/"*token,generation,at,body;
        premises=REQUIREMENTS,inputs=INPUTS,output=:read_program,parents)
    id=T.install_knowledge!(book,article)
    T.register_consumer!(book.index,id,(;kind=:knowledge_source,article,proof_paths=[roots]);reads=parents)
    (;article,body,roots)
end

function generation!(book,issuer,b,reader,events,at)
    rule=issuer.body.rule
    problem=bind_shape(b,rule.shape)
    isnothing(problem) && return (;status=:unbound,value=nothing,receipt=nothing)
    c=compile_reader(problem,rule.program)
    historical=all(forecast(c,problem,rule,x,f).value==y for (x,f,y) in zip(b.rows,b.raw,b.labels))
    query=(;b.rows,b.labels,retained=b.fields[1:end-1],events)
    verify=q->(;before=issuer.article.body.acquired<at,
        disjoint=length(q.events)==length(q.rows) && allunique(q.events) &&
                 isdisjoint(q.events,issuer.roots),replayed=historical)
    T.read_knowledge!(book,issuer.article,issuer.body,query;purpose=:computation,reader,at,
        inputs=INPUTS,output=:read_program,verify,reads=events) do _
        (;program=rule.program,fields=problem.fields,observed=[column(problem,p) for p in problem.fields])
    end
end
end
