# Finite, typed, reproducible expressions. A sort fixes both the unit and
# the reference frame. Numeric pigment identifiers cannot be used as distances.
const SiteLinks = Set{Tuple{Address,Address}}
const ReadTypes = (
    truth=(:boolean,:predicate), number=(:integer,:scalar),
    count=(:cardinality,:collection), phase=(:window,:action),
    duration=(:windows,:action), age=(:commands,:segment),
    site=(:pixel,:screen), offset=(:pixels,:screen), colour=(:label,:palette),
    image=(:raster,:screen), sites=(:support,:screen), links=(:relation,:screen),
    command=(:issued,:menu), action=(:kind,:menu),
    numbers=(:sequence,:scalar), labels=(:sequence,:palette))
struct ReadPrimitive
    family::Symbol
    inputs::Tuple{Vararg{Symbol}}
    result::Symbol
    guard::Symbol
    symmetric::Bool
end

function effect_catalogue()
    book=Dict{Symbol,ReadPrimitive}()
    function add(name,group,args,out;when=:defined,sym=false)
        haskey(book,name) && error("duplicate read primitive")
        all(t->haskey(ReadTypes,t),(out,args...)) || error("unknown read sort")
        book[name]=ReadPrimitive(group,args,out,when,sym)
    end
    for name in keys(ReadTypes)
        add(Symbol(:equal_,name),:logic,(name,name),:truth;sym=true)
        add(Symbol(:select_,name),:control,(:truth,name,name),name;when=:lazy)
    end
    add(:and,:logic,(:truth,:truth),:truth;when=:lazy)
    add(:or,:logic,(:truth,:truth),:truth;when=:lazy)
    add(:not,:logic,(:truth,),:truth)
    for op in (:plus,:minus,:times,:quotient,:modulo,:gcd,:min,:max)
        add(op,:arithmetic,(:number,:number),:number;
            when=op in (:modulo,:quotient) ? :positive_divisor : :checked,
            sym=op in (:plus,:times,:gcd,:min,:max))
    end
    for op in (:absolute,:sign)
        add(op,:arithmetic,(:number,),:number;when=:checked)
    end
    for k in (:number,:duration,:count,:age,:phase)
        add(Symbol(:less_,k),:comparison,(k,k),:truth)
        k==:number || add(Symbol(:measure_,k),:projection,(k,),:number)
    end
    add(:windows,:temporal,(:number,),:duration;when=:positive)
    add(:finish,:temporal,(:phase,:duration),:truth)
    add(:elapsed,:temporal,(:age,:age),:age;when=:ordered)
    add(:kind,:addressing,(:command,),:action)
    add(:click,:addressing,(:command,),:site;when=:parameterized)
    add(:at,:addressing,(:image,:site),:colour;when=:inside)
    add(:inside,:spatial,(:image,:site),:truth)
    add(:offset,:spatial,(:site,:site),:offset;when=:checked)
    add(:translate,:spatial,(:site,:offset),:site;when=:checked)
    add(:step,:spatial,(:number,:number),:offset)
    add(:dx,:spatial,(:offset,),:number)
    add(:dy,:spatial,(:offset,),:number)
    add(:scale,:spatial,(:offset,:number),:offset;when=:checked)
    add(:sites_of,:domain,(:image,:colour),:sites)
    add(:single,:domain,(:site,),:sites)
    for op in SiteAggregates
        add(op,:aggregation,(:sites,),:site;when=:nonempty)
    end
    add(:size,:aggregation,(:sites,),:count)
    add(:contains,:membership,(:sites,:site),:truth)
    add(:subset,:quantifier,(:sites,:sites),:truth)
    add(:exists,:quantifier,(:sites,),:truth)
    add(:unique,:quantifier,(:sites,),:truth)
    add(:only,:addressing,(:sites,),:site;when=:singleton)
    for op in (:union,:intersection,:difference)
        add(op,:sets,(:sites,:sites),:sites;sym=op!=:difference)
    end
    add(:move_all,:domain,(:sites,:offset),:sites;when=:checked)
    add(:arrows,:correspondence,(:sites,:offset),:links;when=:checked)
    add(:replicate,:correspondence,(:site,:sites),:links)
    add(:reverse,:relation,(:links,),:links)
    add(:join,:relation,(:links,:links),:links;when=:bounded)
    add(:sources,:relation,(:links,),:sites)
    add(:targets,:relation,(:links,),:sites)
    add(:image_of,:relation,(:sites,:links),:sites)
    add(:restrict,:relation,(:sites,:links),:links)
    add(:combine,:relation,(:links,:links),:links;sym=true)
    add(:sequence,:sequence,(:number,),:numbers)
    add(:append,:sequence,(:numbers,:numbers),:numbers)
    add(:sum,:fold,(:numbers,),:number;when=:checked)
    add(:prefix_sum,:fold,(:numbers,),:numbers;when=:checked)
    add(:previous,:sequence,(:numbers,:number),:number;when=:positive_index)
    add(:sample,:sequence,(:labels,:phase),:colour;when=:positive_index)
    add(:span,:sequence,(:labels,),:count)
    add(:frequency,:aggregation,(:labels,:colour),:count)
    add(:period,:temporal,(:labels,),:duration;when=:repeated)
    book
end
const ReadCatalog=effect_catalogue()

struct ReadPort
    name::Symbol
    kind::Symbol
    phase::Symbol
    function ReadPort(name,kind,phase=:before)
        haskey(ReadTypes,kind) && phase in (:before,:projected,:after) ||
            throw(ArgumentError("invalid read signature"))
        new(name,kind,phase)
    end
end

# These DAGs are built with backward edges only. Source values live outside
# the reusable plan. A second use of a port is an equality constraint.
struct ReadGraph
    ports::Vector{ReadPort}
    kinds::Vector{Symbol}
    ops::Vector{Tuple{Symbol,Tuple{Vararg{Int}}}}
    shared::Dict{Tuple{Symbol,Tuple{Vararg{Int}}},Int}
end
function ReadGraph(ports::ReadPort...)
    allunique(p.name for p in ports) || throw(ArgumentError("duplicate read name"))
    ReadGraph(collect(ReadPort,ports),Symbol[p.kind for p in ports],Tuple{Symbol,Tuple{Vararg{Int}}}[],
        Dict{Tuple{Symbol,Tuple{Vararg{Int}}},Int}())
end

function compose_read!(g::ReadGraph,op::Symbol,args::Int...)
    spec=get(ReadCatalog,op,nothing)
    !isnothing(spec) && length(args)==length(spec.inputs) &&
        all(i->checkbounds(Bool,g.kinds,args[i]) && g.kinds[args[i]]==spec.inputs[i],eachindex(args)) ||
        throw(ArgumentError("unknown or ill-typed read operation $op"))
    key=(op,spec.symmetric && args[1]>args[2] ? reverse(args) : args)
    get!(g.shared,key) do
        push!(g.ops,key)
        push!(g.kinds,spec.result)
        length(g.kinds)
    end
end

struct ReadDatum
    value::Any
    phase::Symbol
    origin::String
end

function read_value_ok(t,x)
    t==:truth && return x isa Bool
    t==:number && return x isa Int
    t in (:age,:count) && return x isa Int && x>=0
    t in (:phase,:duration) && return x isa Int && x>0
    t in (:offset,:site) && return x isa Address
    t==:image && return x isa PublicImage
    t==:sites && return x isa Set{Address}
    t==:links && return x isa SiteLinks
    t==:colour && return x isa Int && 0<=x<=255
    t==:numbers && return x isa Vector{Int}
    t==:labels && return x isa Vector{Int} && all(v->0<=v<=255,x)
    t==:action && return x isa Int && 1<=x<=6
    t==:command && return x isa Command && 1<=x[1]<=6 &&
        (x[1]==6 ? min(x[2],x[3])>=0 : x[2:3]==(-1,-1))
    false
end

function join_sites(a,b,limit)
    targets=Dict{Address,Vector{Address}}()
    for (x,y) in b
        push!(get!(targets,x,Address[]),y)
    end
    result=SiteLinks()
    work=0
    for (x,y) in a
        haskey(targets,y) || continue
        work+=length(targets[y])
        work<=limit || return nothing
        for z in targets[y]
            push!(result,(x,z))
        end
    end
    result
end

function bounded_union(a,b,limit)
    left,right=length(a)>=length(b) ? (a,b) : (b,a)
    result=copy(left)
    for x in right
        length(result)>=limit && x ∉ result && return nothing
        push!(result,x)
    end
    result
end

function observed_period(items)
    # KMP prefix lengths give a possible period, corroborated only when
    # a complete second cycle has actually been observed.
    length(items)>=2 || return nothing
    prefix=zeros(Int,length(items))
    for j in 2:length(items)
        k=prefix[j-1]
        while k>0 && items[k+1]!=items[j]
            k=prefix[k]
        end
        prefix[j]=k+Int(items[k+1]==items[j])
    end
    p=length(items)-last(prefix)
    p<=length(items)÷2 ? p : nothing
end

checked_shift(p,v)=(Base.checked_add(p[1],v[1]),Base.checked_add(p[2],v[2]))
function eval_primitive(op,a,b,limit)
    startswith(String(op),"equal_") && return a==b
    startswith(String(op),"less_") && return a<b
    startswith(String(op),"measure_") && return a
    op==:not && return !a
    op==:plus && return Base.checked_add(a,b)
    op==:minus && return Base.checked_sub(a,b)
    op==:times && return Base.checked_mul(a,b)
    op==:quotient && return b>0 ? fld(a,b) : nothing
    op==:modulo && return b>0 ? mod(a,b) : nothing
    op==:gcd && return gcd(a,b)
    op==:min && return min(a,b)
    op==:max && return max(a,b)
    op==:absolute && return Base.checked_abs(a)
    op==:sign && return sign(a)
    op==:windows && return a>0 ? a : nothing
    op==:finish && return a>=b
    op==:elapsed && return a>=b ? a-b : nothing
    op==:kind && return first(a)
    op==:click && return first(a)==6 ? a[2:3] : nothing
    if op==:inside || op==:at
        valid=0<=b[1]<size(a,2) && 0<=b[2]<size(a,1)
        op==:inside && return valid
        return valid ? Int(a[b[2]+1,b[1]+1]) : nothing
    end
    op==:offset && return (Base.checked_sub(a[1],b[1]),Base.checked_sub(a[2],b[2]))
    op==:translate && return checked_shift(a,b)
    op==:step && return (a,b)
    op==:dx && return a[1]
    op==:dy && return a[2]
    op==:scale && return (Base.checked_mul(a[1],b),Base.checked_mul(a[2],b))
    if op==:sites_of
        sites=Set{Address}()
        for i in CartesianIndices(a)
            a[i]==b || continue
            length(sites)<limit || return nothing
            push!(sites,(i[2]-1,i[1]-1))
        end
        return sites
    end
    op==:single && return Set{Address}((a,))
    op in SiteAggregates && return member_centre(op,a)
    op in (:size,:span) && return length(a)
    op==:contains && return b in a
    op==:subset && return issubset(a,b)
    op==:exists && return !isempty(a)
    op==:unique && return length(a)==1
    op==:only && return length(a)==1 ? only(a) : nothing
    op in (:union,:combine) && return bounded_union(a,b,limit)
    op==:intersection && return intersect(a,b)
    op==:difference && return setdiff(a,b)
    op==:move_all && return Set{Address}(checked_shift(p,b) for p in a)
    op==:arrows && return SiteLinks((p,checked_shift(p,b)) for p in a)
    op==:replicate && return SiteLinks((a,p) for p in b)
    op==:reverse && return SiteLinks((y,x) for (x,y) in a)
    op==:join && return join_sites(a,b,limit)
    op==:sources && return Set{Address}(first(x) for x in a)
    op==:targets && return Set{Address}(last(x) for x in a)
    op==:image_of && return Set{Address}(y for (x,y) in b if x in a)
    op==:restrict && return SiteLinks((x,y) for (x,y) in b if x in a)
    op==:sequence && return Int[a]
    op==:append && return length(a)+length(b)<=limit ? vcat(a,b) : nothing
    op==:sum && return foldl(Base.checked_add,a;init=0)
    op==:prefix_sum && return accumulate(Base.checked_add,a;init=0)
    op==:previous && return 1<=b<=length(a) ? a[end-b+1] : nothing
    op==:sample && return 1<=b<=length(a) ? a[b] : nothing
    op==:frequency && return count(==(b),a)
    op==:period && return observed_period(a)
    error("no evaluator for $op")
end

function available_reads(g::ReadGraph,target::Symbol)
    haskey(ReadTypes,target) || throw(ArgumentError("unrecognised purpose"))
    available=Set(g.kinds)
    sort!([key for (key,op) in ReadCatalog if op.result==target && all(t->t in available,op.inputs)])
end

struct ReadEvaluation
    graph::ReadGraph
    values::Dict{Symbol,ReadDatum}
    purpose::Symbol
    limit::Int
    table::Dict{Int,Any}
    sources::Set{String}
    failures::Vector{Pair{Int,Symbol}}
end

function ReadEvaluation(graph,values;purpose=:predict,limit=65536)
    purpose in (:predict,:plan,:verify) && limit>0 || throw(ArgumentError("invalid evaluation purpose"))
    ReadEvaluation(graph,values,purpose,limit,Dict{Int,Any}(),Set{String}(),Pair{Int,Symbol}[])
end

function read_input(state,slot)
    port=state.graph.ports[slot]
    d=get(state.values,port.name,nothing)
    isnothing(d) && return (nothing,:unbound)
    d.phase==port.phase || throw(ArgumentError("mismatched time of reading"))
    d.phase==:after && state.purpose!=:verify && throw(ArgumentError("receipt is not visible"))
    !isempty(d.origin) || throw(ArgumentError("untraceable reading"))
    push!(state.sources,d.origin)
    isnothing(d.value) && return (nothing,:unobserved)
    d.value isa Union{AbstractSet,AbstractVector} && length(d.value)>state.limit &&
        return (nothing,:work_limit)
    read_value_ok(port.kind,d.value) || throw(ArgumentError("invalid input representation"))
    (d.value,:ok)
end

function eval_node!(state::ReadEvaluation,id::Int)
    haskey(state.table,id) && return state.table[id]
    g=state.graph
    checkbounds(Bool,g.kinds,id) || throw(ArgumentError("absent read node"))
    if id<=length(g.ports)
        value,reason=read_input(state,id)
    else
        op,args=g.ops[id-length(g.ports)]
        spec=ReadCatalog[op]
        reason=spec.guard
        a=eval_node!(state,args[1])
        if isnothing(a)
            value=nothing
            reason=:missing_operand
        elseif spec.guard==:lazy
            if op==:and
                value=a ? eval_node!(state,args[2]) : false
            elseif op==:or
                value=a ? true : eval_node!(state,args[2])
            else
                value=eval_node!(state,args[a ? 2 : 3])
            end
            reason=:missing_branch
        else
            b=length(args)>1 ? eval_node!(state,args[2]) : nothing
            if length(args)>1 && isnothing(b)
                value=nothing
                reason=:missing_operand
            else
                value=try
                    eval_primitive(op,a,b,state.limit)
                catch err
                    err isa OverflowError || rethrow()
                    reason=:overflow
                    nothing
                end
                if isnothing(value) && op in (:union,:combine,:join,:append,:sites_of)
                    reason=:work_limit
                elseif value isa Union{AbstractSet,AbstractVector} && length(value)>state.limit
                    value=nothing
                    reason=:work_limit
                end
            end
        end
    end
    isnothing(value) && push!(state.failures,id=>reason)
    state.table[id]=value
end

function evaluate_read(g::ReadGraph,id::Int,values;kw...)
    state=ReadEvaluation(g,values;kw...)
    value=eval_node!(state,id)
    (;value,known=!isnothing(value),kind=g.kinds[id],reads=sort!(collect(state.sources)),
        steps=length(state.table),failures=state.failures)
end

# Synthesize one additional primitive at a time. The goal type filters
# operators first. Previously admitted subexpressions may be shared. Limit
# exhaustion is reported, never a proof of nonexistence.
function derive_reads!(g,target;operators=available_reads(g,target),limit=1024)
    limit>=1 || throw(ArgumentError("empty read budget"))
    choices=Dict{Symbol,Vector{Int}}()
    for (i,kind) in pairs(g.kinds)
        push!(get!(choices,kind,Int[]),i)
    end
    result=Int[]
    for op in sort!(unique(collect(operators)))
        spec=ReadCatalog[op]
        spec.result==target && all(k->haskey(choices,k),spec.inputs) || continue
        for args in Iterators.product((choices[k] for k in spec.inputs)...)
            spec.symmetric && args[1]>args[2] && continue
            length(result)==limit && return (;result,complete=false)
            push!(result,compose_read!(g,op,args...))
        end
    end
    (;result,complete=true)
end

# Slice the graph backwards. Unrelated, possibly post-command ports and the
# other candidates examined during synthesis never enter a reusable definition.
function read_slice(g::ReadGraph,roots)
    used=BitSet()
    stack=collect(Int,roots)
    while !isempty(stack)
        id=pop!(stack)
        checkbounds(Bool,g.kinds,id) || throw(ArgumentError("absent read node"))
        id in used && continue
        push!(used,id)
        id<=length(g.ports) || append!(stack,g.ops[id-length(g.ports)][2])
    end
    ids=[i for i in eachindex(g.ports) if i in used]
    h=ReadGraph(g.ports[ids]...)
    index=Dict(id=>j for (j,id) in pairs(ids))
    for id in used
        id<=length(g.ports) && continue
        op,args=g.ops[id-length(g.ports)]
        index[id]=compose_read!(h,op,map(i->index[i],args)...)
    end
    (;graph=h,roots=[index[i] for i in roots])
end
