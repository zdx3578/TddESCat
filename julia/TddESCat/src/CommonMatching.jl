# A block denotes *all* bijections between two equal signature classes.
# A preferred member never changes the cardinality of the evidence.
struct MatchBlock
    sources::Vector{Int}
    targets::Vector{Int}
end

struct PositionMap
    blocks::Vector{MatchBlock}
    alternatives::BigInt
    move::Vector{Int}
    cycles::Vector{Vector{Int}}
    cost::Union{Nothing,Int}
    preference::Symbol
end

function directed_cycles(move)
    isperm(move) || throw(ArgumentError("not a finite bijection"))
    seen=falses(length(move))
    cycles=Vector{Int}[]
    for i in eachindex(move)
        seen[i] && continue
        cycle=Int[]
        while !seen[i]
            push!(cycle,i)
            seen[i]=true
            i=move[i]
        end
        push!(cycles,cycle)
    end
    cycles
end

function phase_map(cycles,n::Integer)
    move=Vector{Int}(undef,sum(length,cycles;init=0))
    for cycle in cycles
        shift=Int(mod(n,length(cycle)))
        for (i,source) in pairs(cycle)
            move[source]=cycle[mod1(i+shift,length(cycle))]
        end
    end
    move
end

function common_stride(order,move)
    length(order)==length(move) && !isempty(order) && isperm(order) ||
        throw(ArgumentError("invalid cycle order"))
    phase=invperm(order)
    shift=mod(phase[move[first(order)]]-1,length(order))
    all(i->order[mod1(i+shift,length(order))]==move[order[i]],eachindex(order)) ? shift : nothing
end

# Shortest augmenting paths (Hungarian method), with a dual certificate.
# A second optimum exists iff the tight non-matching edges contain an
# alternating cycle. This tests *all* edge deletions without n new solves.
squared_distance(a,b)=(a[1]-b[1])^2+(a[2]-b[2])^2
function least_motion(sources,targets)
    n=length(sources)
    n==length(targets)>0 || throw(DimensionMismatch("unequal classes"))
    cost(i,j)=squared_distance(sources[i],targets[j])
    dummy=n+1
    u=zeros(Int,n)
    v=zeros(Int,dummy)
    owner=zeros(Int,dummy)
    prev=zeros(Int,n)
    for i in 1:n
        owner[dummy]=i
        j=dummy
        slack=fill(typemax(Int),n)
        marked=falses(dummy)
        while owner[j]!=0
            marked[j]=true
            row=owner[j]
            delta=typemax(Int)
            next=0
            for col in 1:n
                marked[col] && continue
                reduced=cost(row,col)-u[row]-v[col]
                if reduced<slack[col]
                    slack[col]=reduced
                    prev[col]=j
                end
                if slack[col]<delta
                    delta,next=slack[col],col
                end
            end
            for col in 1:dummy
                if marked[col]
                    u[owner[col]]+=delta
                    v[col]-=delta
                else
                    slack[col]-=delta
                end
            end
            j=next
        end
        while j!=dummy
            owner[j]=owner[prev[j]]
            j=prev[j]
        end
    end
    assignment=invperm(owner[1:n])
    indegree=zeros(Int,n)
    for i in 1:n, j in 1:n
        i==owner[j] && continue
        cost(i,j)==u[i]+v[j] && (indegree[owner[j]]+=1)
    end
    queue=findall(iszero,indegree)
    for i in queue, j in 1:n
        i==owner[j] && continue
        cost(i,j)==u[i]+v[j] || continue
        indegree[owner[j]]-=1
        indegree[owner[j]]==0 && push!(queue,owner[j])
    end
    (;assignment,cost=-v[dummy],unique=length(queue)==n)
end

# Incremental joint partition refinement. A class number has the same
# meaning on both sides. Never renumber the two palettes independently.
function refine_signatures!(input,output,prior,later)
    categories=Dict{Tuple{Int,Int},Int}()
    for (labels,values) in ((input,prior),(output,later))
        for i in eachindex(labels)
            labels[i]=get!(categories,(labels[i],values[i]),length(categories)+1)
        end
    end
end

function signature_blocks(input,output)
    length(input)==length(output) || throw(DimensionMismatch("signature support"))
    classes=Dict{Int,MatchBlock}()
    for i in eachindex(input)
        push!(get!(() -> MatchBlock(Int[],Int[]),classes,input[i]).sources,i)
        push!(get!(() -> MatchBlock(Int[],Int[]),classes,output[i]).targets,i)
    end
    blocks=collect(values(classes))
    all(b->length(b.sources)==length(b.targets),blocks) || return nothing
    sort!(blocks;by=b->first(b.sources))
end

function position_map(sites,blocks;matching_work=2_000_000)
    alternatives=prod(b->factorial(big(length(b.sources))),blocks;init=big(1))
    move=zeros(Int,length(sites))
    price=0
    status=:unique
    for block in blocks
        (;sources,targets)=block
        n=length(sources)
        if n==1
            move[only(sources)]=only(targets)
            price+=squared_distance(sites[only(sources)],sites[only(targets)])
        elseif n^3>matching_work
            # A lower-priority preference can be deferred. All exact
            # single-cell and partial matching queries remain available.
            status=:deferred
        else
            matching_work-=n^3
            preference=least_motion(sites[sources],sites[targets])
            move[sources]=targets[preference.assignment]
            price+=preference.cost
            status==:deferred || (status=preference.unique && status!=:tie ? :minimum : :tie)
        end
    end
    chosen=status in (:unique,:minimum)
    PositionMap(blocks,alternatives,chosen ? move : Int[],chosen ? directed_cycles(move) : Vector{Int}[],
                status==:deferred ? nothing : price,status)
end

# Consensus is relative to a question. All possible sources can have one
# value even when the correspondence or the cheapest matching is ambiguous.
function consensus(map::PositionMap,readings)
    result=Vector{Union{Nothing,Int}}(nothing,length(readings))
    for (;sources,targets) in map.blocks
        value=readings[first(sources)]
        all(i->readings[i]==value,sources) && (result[targets].=value)
    end
    result
end

# Lazily bind only queried source edges. Blocks are complete bipartite
# graphs, so unused edges always admit a completion, counted analytically.
# Keys are per command, shared by every occurrence and every tracked site.
function canonical_roles(occupied,sizes)
    isnothing(sizes) && return sort(occupied)
    result=copy(occupied)
    first=1
    for width in sizes
        width>0 || throw(ArgumentError("empty role class"))
        sort!(view(result,first:first+width-1))
        first+=width
    end
    first==length(result)+1 || throw(ArgumentError("unassigned marked positions"))
    result
end

function path_answers(maps::Vector{PositionMap},path,start,targets;limit=65536,sizes=nothing,expected=nothing)
    isnothing(expected) || length(expected)==length(path) || throw(ArgumentError("short prediction"))
    length(start)==length(targets) && allunique(start) && allunique(targets) ||
        throw(ArgumentError("invalid occupancy"))
    goal=canonical_roles(targets,sizes)
    domains=[Dict(i=>block.targets for block in map.blocks for i in block.sources) for map in maps]
    chosen=[Dict{Int,Int}() for _ in maps]
    used=[BitSet() for _ in maps]
    total=prod(m->m.alternatives,maps;init=big(1))
    yes=no=big(0)
    work=0
    function visit(t,k,occupied,next,count)
        work>=limit && return
        work+=1
        if t>length(path)
            if canonical_roles(occupied,sizes)==goal
                yes+=count
            else
                no+=count
            end
            return
        end
        if k>length(occupied)
            if !isnothing(expected) && canonical_roles(next,sizes)!=expected[t]
                no+=count
                return
            end
            visit(t+1,1,next,similar(next),count)
            return
        end
        j=path[t]
        i=occupied[k]
        if haskey(chosen[j],i) || !haskey(domains[j],i)
            next[k]=get(chosen[j],i,i)
            visit(t,k+1,occupied,next,count)
            return
        end
        available=filter(v->v ∉ used[j],domains[j][i])
        for v in available
            work>=limit && break
            chosen[j][i]=v
            push!(used[j],v)
            next[k]=v
            visit(t,k+1,occupied,next,div(count,length(available)))
            delete!(used[j],v)
            delete!(chosen[j],i)
        end
    end
    visit(1,1,start,similar(start),total)
    remaining=total-yes-no
    status=yes>0 && no>0 ? :conflict : remaining>0 ? :pending : yes>0 ? :yes : :no
    (;status,yes,no,remaining,work)
end
