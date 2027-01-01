"""Infer a finite interval of a common transport from whole observed supports.

Coordinates are public zero-based positions. A carrier has to contain the
complete supports on both sides. Interval origins remain a range, never a
chosen screen boundary. No pigment, direction or period is built in.
"""
module FiniteTransports
import ..TddESCat as T
const E=T.AdjacentEffects
const D=T.GeneratedReads
const Point=NTuple{2,Int}
const Command=NTuple{3,Int}

struct Trial
    id::String
    command::Command
    shape::Point # height, width
    mark::Int
    source::Vector{Point}
    target::Vector{Point}
    function Trial(id::String,command::Command,shape::Point,mark::Int,source::Vector{Point},target::Vector{Point})
        !isempty(id) && D.legal(command) && 0<=mark<=255 && all(k->1<=k<=64,shape) ||
            throw(ArgumentError("Invalid trial scope"))
        for ps in (source,target)
            allunique(ps) && all(p->0<=p[1]<shape[2] && 0<=p[2]<shape[1],ps) ||
                throw(ArgumentError("Invalid support"))
        end
        new(id,command,shape,mark,sort(source),sort(target))
    end
end

struct Carrier
    axis::Int
    size::Int
    step::Int
    first::Int
    last::Int
end
struct Family
    shape::Point
    command::Command
    mark::Int
    sources::Vector{String}
    status::Symbol
    plain::Union{Nothing,Point}
    carriers::Vector{Carrier}
    anchors::Int
    constraints::Int
end

function displacement(s::Trial)
    length(s.source)==length(s.target) && !isempty(s.source) || return nothing
    d=first(s.target).-first(s.source)
    all(p.+d==q for (p,q) in zip(s.source,s.target)) ? d : nothing
end

# Each origin x must land in the observed target on its transverse line.
# An exact row mass match and injectivity make these inclusions equalities.
function lines(lessons,axis)
    rules=Set{Tuple{Int,UInt64}}()
    lo,hi=typemax(Int),-1
    for row in lessons
        groups=zeros(UInt64,row.shape[axis])
        loads=zeros(Int,length(groups))
        for p in row.target
            u=p[axis]
            lo,hi=min(lo,u),max(hi,u)
            v=p[3-axis]+1
            groups[v] |= UInt64(1)<<u
            loads[v]+=1
        end
        for p in row.source
            u=p[axis]
            lo,hi=min(lo,u),max(hi,u)
            v=p[3-axis]+1
            loads[v]-=1
            loads[v]>=0 || return nothing
            push!(rules,(u,groups[v]))
        end
    end
    (;lo,hi,rules=sort!(collect(rules);by=r->(count_ones(r[2]),r)))
end

function offsets((x,bits))
    choices=Int[]
    while !iszero(bits)
        push!(choices,trailing_zeros(bits)-x)
        bits &= bits-one(bits)
    end
    choices
end

# Pick the least ambiguous required image. All displacements lie strictly
# between -m and m, for every admissible length m. For an anchor d,
# either a line allows d itself or the absolute difference is exactly m.
# Hence no carrier length needs to be guessed or searched beyond evidence.
function candidates(line,width,axis)
    lower=line.hi-line.lo+1
    roots=offsets(first(line.rules))
    found=Set{Carrier}()
    checks=0
    for d in roots
        possible=nothing
        for (x,bits) in line.rules
            checks+=1
            0<=x+d<width && !iszero(bits & (UInt64(1)<<(x+d))) && continue
            allowed=zero(UInt64)
            while !iszero(bits)
                m=abs(trailing_zeros(bits)-x-d)
                lower<=m<=width && (allowed |= UInt64(1)<<(m-1))
                bits &= bits-one(bits)
            end
            possible=isnothing(possible) ? allowed : possible & allowed
            iszero(possible) && break
        end
        isnothing(possible) && error("An ordinary translation was not excluded")
        while !iszero(possible)
            m=trailing_zeros(possible)+1
            push!(found,Carrier(axis,m,d<0 ? d+m : d,max(0,line.hi-m+1),min(line.lo,width-m)))
            possible &= possible-one(possible)
        end
    end
    found,length(roots),checks
end

function fit(lessons::Vector{Trial})
    isempty(lessons) && throw(ArgumentError("Missing observation"))
    ref=first(lessons)
    ids=[r.id for r in lessons]
    allunique(ids) && all(r->r.command==ref.command && r.mark==ref.mark && r.shape==ref.shape,lessons) ||
        throw(ArgumentError("Mixed support sources"))
    found=Carrier[]
    anchors=checks=0
    report(status,plain=nothing)=Family(ref.shape,ref.command,ref.mark,ids,status,plain,found,anchors,checks)
    any(r->length(r.source)!=length(r.target),lessons) && return report(:mass)
    nonempty=filter(r->!isempty(r.source),lessons)
    isempty(nonempty) && return report(:empty)
    ordinary=displacement(first(nonempty))
    if !isnothing(ordinary) && all(r->displacement(r)==ordinary,nonempty)
        return report(:plain,ordinary)
    end
    for axis in 1:2
        line=lines(nonempty,axis)
        isnothing(line) && continue
        cs,n,k=candidates(line,ref.shape[3-axis],axis)
        append!(found,cs)
        anchors+=n
        checks+=k
    end
    sort!(found;by=c->(c.axis,c.size,c.step))
    report(isempty(found) ? :inconsistent : :finite)
end

# Solve the address operation from the same typed read catalogue as the
# other action effects. It must fix represented positions and every window
# of m consecutive addresses must be a permutation. Two adjacent windows
# differ in just one element, so this forces the entire lookup table.
struct Normalizer
    size::Int
    table::Vector{Int}
    programs::Vector{Tuple{Symbol,Tuple{Int,Int}}}
    attempted::Int
end

function synthesize(m::Int)
    2<=m<=64 || throw(ArgumentError("Invalid finite extent"))
    g=E.ReadGraph(E.ReadPort(:address,:number),E.ReadPort(:extent,:number))
    operators=[name for (name,op) in E.ReadCatalog if op.family==:arithmetic &&
               op.result==:number && op.inputs==(:number,:number)]
    result=E.derive_reads!(g,:number;operators,limit=4*length(operators)+1)
    result.complete || error("Incomplete normalization search")
    programs=Tuple{Symbol,Tuple{Int,Int}}[]
    reference=Int[]
    attempts=0
    for n in result.result
        op,args=g.ops[n-2]
        args[1]!=args[2] || continue
        attempts+=1
        values=Int[]
        for x in 0:2m-2
            args0=Dict(:address=>E.ReadDatum(x,:before,"address"),
                       :extent=>E.ReadDatum(m,:before,"carrier"))
            v=E.evaluate_read(g,n,args0).value
            v isa Int && 0<=v<m && (x>=m || x==v) || break
            x>=m && v!=values[x-m+1] && break
            push!(values,v)
        end
        length(values)==2m-1 || continue
        isempty(reference) || reference==values || error("Nonunique transport semantics")
        reference=values
        push!(programs,(op,args))
    end
    Normalizer(m,reference,programs,attempts)
end

function move(c::Carrier,program::Normalizer,ps::Vector{Point},origin::Int)
    c.size==program.size && !isempty(program.programs) && c.first<=origin<=c.last ||
        throw(ArgumentError("Invalid carrier program"))
    result=Point[]
    for p in ps
        localpos=p[c.axis]-origin
        0<=localpos<c.size || return nothing
        v=program.table[1+localpos+c.step]+origin
        push!(result,Base.setindex(p,v,c.axis))
    end
    sort!(result)
end

# For fixed x the new coordinate jumps up by m at most once as the origin
# increases. The sorted set is constant iff both extremes agree. If even
# one admissible carrier does not contain the source, leave it unresolved.
function advance(f::Family,ps::Vector{Point},programs)
    answer=nothing
    for c in f.carriers
        program=get!(()->synthesize(c.size),programs,c.size)
        isempty(program.programs) && return (:no_program,nothing)
        first=move(c,program,ps,c.first)
        last=c.first==c.last ? first : move(c,program,ps,c.last)
        (isnothing(first) || isnothing(last)) && return (:outside,nothing)
        first==last && (isnothing(answer) || answer==first) || return (:ambiguous,nothing)
        answer=first
    end
    (:defined,answer)
end

"""Freeze at most the first full support cycle, with no intervening evidence."""
function cycle(f::Family,cmd::Command,mark::Int,source::Vector{Point};
               invalid=Set{String}(),programs=Dict{Int,Normalizer}())
    cmd==f.command && mark==f.mark && allunique(source) &&
        all(p->0<=p[1]<f.shape[2] && 0<=p[2]<f.shape[1],source) ||
        throw(ArgumentError("Changed transport input"))
    result=Vector{Point}[]
    report(status)=(;status,steps=result)
    isdisjoint(f.sources,invalid) || return report(:withdrawn)
    f.status==:finite || return report(f.status)
    isempty(source) && return report(:empty)
    current=sort(source)
    start=current
    # The common answer must respect even the shortest candidate cycle.
    limit=minimum(div(c.size,gcd(c.size,c.step)) for c in f.carriers)
    for _ in 1:limit
        status,next=advance(f,current,programs)
        status==:defined || return report(status)
        push!(result,next)
        next==start && return report(:cycle)
        current=next
    end
    error("Accepted cycle did not close")
end
end
