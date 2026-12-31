"""Induce a pure test on temporal equality diagrams and refine only refuted fibres.

No screen address, historical role name, palette constant or observed caller
name enters an induced term. The implementation only inspects the equality
of public colours at one site, then at two sites when the lower rank cannot
separate a paid pair. Publication and authority are managed separately.
"""
module FibreInvention
const Frame=Vector{UInt8}
const Word=NTuple{4,UInt8}

function pattern(word)
    values=Vector{UInt8}(undef,length(word))
    next=UInt8('0')
    for i in 1:length(word)
        j=1
        while j<i && word[j]!=word[i]
            j+=1
        end
        if j==i
            values[i]=next
            next+=UInt8(1)
        else
            values[i]=values[j]
        end
    end
    String(values)
end
pattern(word::String)=pattern(codeunits(word))
joint(a,b)=min(pattern((a...,b...)),pattern((b...,a...)))

mutable struct Graph
    frames::NTuple{4,Frame}
    words::Vector{Word}
    sites::Vector{Int}
    colours::Vector{String}
    bins::Dict{String,Vector{Int}}
    binary::Union{Nothing,Set{String}}
    answers::Dict{String,Vector{Int}}
    combinations::Int
    inspected::Int
end

function Graph(frames)
    length(frames)==4 && !isempty(first(frames)) && allequal(length.(frames)) ||
        throw(ArgumentError("Incompatible frames"))
    words=Word[]
    sites=Int[]
    known=Set{Word}()
    for k in eachindex(first(frames))
        v=ntuple(i->frames[i][k],4)
        v in known && continue
        push!(words,v)
        push!(sites,k)
        push!(known,v)
    end
    codes=pattern.(words)
    bins=Dict{String,Vector{Int}}()
    for (i,key) in enumerate(codes)
        push!(get!(Vector{Int},bins,key),i)
    end
    Graph(Tuple(frames),words,sites,codes,bins,nothing,Dict{String,Vector{Int}}(),0,0)
end

function scope(graph)
    Tuple(sort!(unique(k[1:3] for k in keys(graph.bins))))
end
scope(problem::Tuple)=minimum(scope(x[1]) for x in problem)

# Restricted growth strings of length three, in normal form. The five
# equality partitions are exhaustive, independently of the colour alphabet.
const THREE_FRAME_SHAPES=("000","001","010","011","012")
function profile(frames)
    length(frames)==3 && !isempty(first(frames)) && allequal(length.(frames)) ||
        throw(ArgumentError("Missing historical state"))
    mask=0
    for (a,b,c) in zip(frames...)
        mask |= a==b ? (a==c ? 1 : 2) : (a==c ? 4 : b==c ? 8 : 16)
        mask==31 && return THREE_FRAME_SHAPES
    end
    Tuple(s for (i,s) in enumerate(THREE_FRAME_SHAPES) if !iszero(mask & (1<<(i-1))))
end

function shapes(g,rank)
    rank==1 && return Set(keys(g.bins))
    rank==2 || throw(ArgumentError("Outside finite frontier"))
    if isnothing(g.binary)
        result=Set{String}()
        for (i,u) in enumerate(g.words)
            allequal(u) && continue
            for j in i+1:length(g.words)
                v=g.words[j]
                allequal(v) && continue
                push!(result,joint(u,v))
                g.combinations+=1
            end
        end
        g.binary=result
    end
    g.binary::Set{String}
end

function witness(g,rank,code)
    get!(g.answers,code) do
        if rank==1
            return haskey(g.bins,code) ? [g.sites[first(g.bins[code])]] : Int[]
        end
        # At execution only inspect pairs with compatible one-site types.
        left,right=code[1:4],pattern(code[5:8])
        for (i,u) in enumerate(g.words)
            colour=g.colours[i]
            other=colour==left ? right : colour==right ? left : continue
            haskey(g.bins,other) && !allequal(u) || continue
            for j in g.bins[other]
                v=g.words[j]
                i<j && !allequal(v) || continue
                g.inspected+=1
                joint(u,v)==code && return [g.sites[i],g.sites[j]]
            end
        end
        Int[]
    end
end

struct Clause
    arity::Int
    code::String
    miss::Union{Clause,Bool,Nothing}
    hit::Union{Clause,Bool,Nothing}
    function Clause(arity,code,miss,hit)
        arity in (1,2) && ncodeunits(code)==4arity && isascii(code) && pattern(code)==code ||
            throw(ArgumentError("Invalid equality type"))
        new(arity,code,miss,hit)
    end
end
syntax(n::Clause)=Any[n.arity,n.code,syntax(n.miss),syntax(n.hit)]
syntax(n::Union{Bool,Nothing})=n
restore(n::Union{Bool,Nothing})=n
function restore(n)
    n isa AbstractVector && length(n)==4 || throw(ArgumentError("Invalid graph"))
    Clause(n[1],n[2],restore(n[3]),restore(n[4]))
end

# A learned graph is a generator. Binding it to the old three-frame
# interface can remove impossible subprograms without a new observation.
lower(n::Union{Bool,Nothing},history)=n
function lower(n::Clause,history)
    a=lower(n.miss,history)
    for j in 0:n.arity-1
        prefix=pattern(n.code[4j+1:4j+3])
        prefix in history || return a
    end
    b=lower(n.hit,history)
    a===b ? a : Clause(n.arity,n.code,a,b)
end
function interpret(tree,g)
    checks=Any[]
    while tree isa Clause
        proof=witness(g,tree.arity,tree.code)
        push!(checks,Any[tree.arity,tree.code,proof])
        tree=isempty(proof) ? tree.miss : tree.hit
    end
    (;value=tree,checks)
end

function solve(observations,model=nothing;limit=2)
    !isempty(observations) && limit in (1,2) || throw(ArgumentError("Empty or unbounded learning request"))
    seen=Set{Tuple{NTuple{4,Frame},Bool}}()
    sample=Tuple{Graph,Bool}[]
    for (g,y) in observations
        y isa Bool || throw(ArgumentError("Unpaid role"))
        (g.frames,y) in seen && continue
        push!(seen,(g.frames,y))
        push!(sample,(g,y))
    end
    function split(ids,prior)
        positive=count(i->sample[i][2],ids)
        negative=length(ids)-positive
        iszero(positive) && return false
        iszero(negative) && return true
        rank=0
        selected=""
        if prior isa Clause
            prior.arity<=limit || throw(ArgumentError("Incompatible ancestor"))
            rank=prior.arity
            selected=prior.code
        else
            for k in 1:limit
                counts=Dict{String,Tuple{Int,Int}}()
                for i in ids
                    g,sign=sample[i]
                    for code in shapes(g,k)
                        a,b=get(counts,code,(0,0))
                        counts[code]=sign ? (a+1,b) : (a,b+1)
                    end
                end
                score=0
                for (code,(a,b)) in counts
                    separated=a*(negative-b)+b*(positive-a)
                    if separated>score || separated==score>0 && code<selected
                        score=separated
                        selected=code
                        rank=k
                    end
                end
                score>0 && break
            end
            iszero(rank) && return nothing
        end
        absent=Int[]
        present=Int[]
        for i in ids
            push!(selected in shapes(sample[i][1],rank) ? present : absent,i)
        end
        !isempty(absent) && !isempty(present) || throw(ArgumentError("Unsupported branch"))
        Clause(rank,selected,split(absent,prior isa Clause ? prior.miss : nothing),
               split(present,prior isa Clause ? prior.hit : nothing))
    end
    split(collect(eachindex(sample)),model)
end

function target(rows,y,old,events,raw,visible)
    indices,other=markings(rows,y,old,events)
    length(raw)==3 || throw(ArgumentError("Incomplete source screens"))
    map(indices) do i
        j=i==3 ? first(indices) : 3
        (Graph((raw[i],raw[other],raw[j],visible)),y[i])
    end
end
function markings(rows,y,old,events)
    length(rows)==length(y)==length(events)==3 && allunique(events) &&
        length(old)==1 && allequal(length.(rows)) && all(r->!isempty(r),rows) && allequal(first.(rows)) &&
        1<=only(old)<length(first(rows)) || throw(ArgumentError("Not a single previous conflict"))
    p=only(old)+1
    all(r->r[p]!=-1,rows) && rows[1][p]!=rows[2][p] || throw(ArgumentError("Not a first failure"))
    hits=[i for i in 1:2 if rows[i][p]==rows[3][p] && y[i]!=y[3]]
    length(hits)==1 || throw(ArgumentError("No unique earlier endpoint"))
    a=only(hits)
    ((a,3),3-a)
end

function invoke(program,problem)
    a,b=map(p->interpret(program,p[1]),problem)
    value=a.value===true && b.value===false ? problem[1][2] :
          a.value===false && b.value===true ? problem[2][2] : nothing
    (;value,checks=[a.checks,b.checks])
end
function facts(problem,actual)
    !isnothing(actual) && any(p->p[2]==actual,problem) || throw(ArgumentError("Uncertified role choice"))
    [(g,v==actual) for (g,v) in problem]
end
function induce(teachers)
    length(teachers)==2 && teachers[1].role!=teachers[2].role &&
        all(t->!isempty(t.roots),teachers) && isdisjoint(teachers[1].roots,teachers[2].roots) ||
        throw(ArgumentError("Dependent instructional evidence"))
    sample=vcat((facts(t.probe,t.actual) for t in teachers)...)
    root=solve(sample)
    all(t->invoke(root,t.probe).value==t.actual,teachers) || throw(ArgumentError("Unrecovered teaching query"))
    (;root,sample)
end
end
