# Compiler for one word actually discovered by independent parents. The
# source language and the order in which words are visited do not change.
# A node is usable when either its value or its inverse interval is affine
# in still-unbound, positive integer parameters. No word is registered here.
const Form=NTuple{4,Int128}   # constant, then the three possible slots
const Region=Tuple{Form,Form}

function recipes(word)
    1<=length(word)<=3 || return nothing
    direct=String[]
    for op in word
        if op=="plus"
            push!(direct,"add")
        elseif op=="times" && isempty(direct)
            push!(direct,"scale")
        else
            break
        end
    end
    inverse=String[]
    for op in reverse(word[length(direct)+1:end])
        if op=="plus"
            push!(inverse,"subtract")
        elseif op=="quotient" && isempty(inverse)
            push!(inverse,"preimage")
        else
            return nothing
        end
    end
    (;direct,inverse)
end

constant(x)::Form=(x,0,0,0)
slot(x,i)::Form=ntuple(j->j==i+1 ? x : 0,4)
function region(code,x,y)::Region
    direct=constant(x)
    for (i,instruction) in pairs(code.direct)
        if instruction=="add"
            direct=direct.+slot(1,i)
        elseif instruction=="scale"
            direct=slot(x,i)
        else
            error("Invalid source instruction")
        end
    end
    lower=upper=constant(y)
    for (j,instruction) in pairs(code.inverse)
        i=length(code.direct)+length(code.inverse)+1-j
        if instruction=="subtract"
            lower=lower.-slot(1,i)
            upper=upper.-slot(1,i)
        elseif instruction=="preimage"
            lower=slot(y,i)
            upper=slot(Int128(y)+1,i).-constant(1)
        else
            error("Invalid target instruction")
        end
    end
    (direct.-lower,upper.-direct)
end

# For c + sum(a_j*t_j) >= 0 the positive maximum possible contribution
# of all other slots is a necessary bound. Shrinking a box can never
# turn that necessary condition into permission to emit a solution.
function restrict!(lo,hi,row::Form)
    largest=row[1]
    for i in eachindex(lo)
        a=row[i+1]
        largest+=a*(a>=0 ? hi[i] : lo[i])
    end
    largest<0 && return false
    for i in eachindex(lo)
        a=row[i+1]
        if a>0
            lo[i]=Int(max(lo[i],Int128(hi[i])-div(largest,a)))
        elseif a<0
            hi[i]=Int(min(hi[i],Int128(lo[i])+div(largest,-a)))
        end
    end
    true
end

include("FiniteCancellations.jl")

mutable struct Accelerator
    role::String
    goal::Int
    port::Int
    word::Vector{Int}
    code::NamedTuple
    passes::Int
    rows::Vector{Region}
    calls::Int
    rejected::Int
    contracted::Int
    inequalities::Int
    tested::Int
    coupling::Union{Nothing,Coupling}
end

function bounds!(accelerator,values,orders)
    isnothing(accelerator) && return nothing
    signature(orders)==accelerator.role || return nothing
    sums=[0;cumsum(values)]
    source=accelerator.port==1 ? collect(1:length(values)) : sums[1:end-1]
    target=accelerator.goal==1 ? values : sums[2:end]
    # The order is a pure permutation and only changes the work needed.
    for i in [length(values);1:length(values)-1]
        push!(accelerator.rows,region(accelerator.code,source[i],target[i]))
    end
    accelerator
end

function contract!(emit,b,work,word,original_lo,original_hi,source,target)
    charge!(work)
    b.calls+=1
    lo,hi=copy(original_lo),copy(original_hi)
    for _ in 1:b.passes
        for region in b.rows, inequality in region
            b.inequalities+=1
            if !restrict!(lo,hi,inequality)
                b.rejected+=1
                return
            end
        end
    end
    (lo!=original_lo || hi!=original_hi) && (b.contracted+=1)
    if lo==hi
        b.tested+=1
        all(i->fit!(work,application(source[i],word,lo),target[i]),eachindex(target)) && emit(lo)
        return
    end
    # Subdivide the *original* box. Removing disjoint branches leaves
    # the complete ordered answer list unchanged, including tied terms.
    i=argmax(original_hi.-original_lo)
    a,c=original_lo[i],original_hi[i]
    midpoint=(a+c)÷2
    if lo[i]<=midpoint
        original_hi[i]=midpoint
        contract!(emit,b,work,word,original_lo,original_hi,source,target)
        original_hi[i]=c
    end
    if hi[i]>midpoint
        original_lo[i]=midpoint+1
        contract!(emit,b,work,word,original_lo,original_hi,source,target)
        original_lo[i]=a
    end
end
