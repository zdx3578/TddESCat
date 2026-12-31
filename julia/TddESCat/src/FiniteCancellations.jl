# A projection of two adjacent observations, derived from a pair of
# earlier repairs. The new parent supplies every coefficient afresh.
const Pairing=NamedTuple{(:slot,:left,:right),Tuple{Int,Int,Int}}
mutable struct Coupling
    rule::Pairing
    screened::Bool
    minimum::Int
    examined::Int
    combined::Int
    layers::Int
    faces::Int
end

function coupling(program;screened=false)
    hasproperty(program,:eliminate) || return nothing
    r=program.eliminate
    r isa Pairing && 1<=r.slot<=length(program.word) && r.left in 1:2 && r.right in 1:2 ||
        error("Invalid cancellation operands")
    Coupling(r,screened,0,0,0,0,0)
end

# Positive multiples of two valid inequalities preserve all solutions.
# Cancel only a slot with strictly opposite signs at the two occurrences.
function eliminate(a::Form,b::Form,slot)
    x,y=a[slot+1],b[slot+1]
    ((x<0<y) || (y<0<x)) || return nothing
    g=gcd(x,y)
    u,v=abs(y)÷g,abs(x)÷g
    result=ntuple(i->Base.checked_add(Base.checked_mul(u,a[i]),Base.checked_mul(v,b[i])),4)
    iszero(result[slot+1]) || error("Lossy slot elimination")
    result
end

function radius_bound(row::Form,word)
    intercept=row[1]
    slope=Int128(0)
    for i in eachindex(word)
        a=row[i+1]
        if a<0
            intercept=Base.checked_add(intercept,Base.checked_mul(a,Int128(word[i]==1 ? 1 : 2)))
        else
            slope=Base.checked_add(slope,a)
        end
    end
    intercept>=0 && return 0
    slope==0 && return typemax(Int)
    quotient=fld(intercept,slope)
    quotient < -typemax(Int) ? typemax(Int) : Int(-quotient)
end

# Rows are held in verifier order (last, first, second, ...). Use
# chronological adjacent edges, never a product of all occurrences.
function derived_bound(rule::Pairing,rows,word)
    floor=all(==(1),word) ? 1 : 2
    combined=0
    n=length(rows)
    for j in 2:n
        first=rows[j][rule.left]
        last=rows[j==n ? 1 : j+1][rule.right]
        row=eliminate(first,last,rule.slot)
        isnothing(row) && continue
        combined+=1
        floor=max(floor,radius_bound(row,word))
    end
    (;minimum=floor,examined=max(0,n-1),combined)
end

include("FiniteScreening.jl")

function face_count(word,radius)
    # A face fixes the first occurrence of the largest legal parameter.
    count(p->all(i->radius-Int(i<p)>=(word[i]==1 ? 1 : 2),eachindex(word)),eachindex(word))
end

function skip_layer!(engine,word,radius,work)
    plan=engine.coupling
    isnothing(plan) && return false
    radius==1 && !all(==(1),word) && return false
    if iszero(plan.minimum)
        report=plan.screened ? screened_bound(plan.rule,engine.rows,word) :
            derived_bound(plan.rule,engine.rows,word)
        plan.minimum=report.minimum
        plan.examined=report.examined
        plan.combined=report.combined
    end
    radius>=plan.minimum && return false
    charge!(work)
    engine.calls+=1
    engine.rejected+=1
    plan.layers+=1
    plan.faces+=face_count(word,radius)
    true
end

function projected_usage(engine,usage)
    isnothing(engine.coupling) && return usage
    c=engine.coupling
    (;usage...,projection=(;c.minimum,c.examined,c.combined,c.layers,c.faces))
end
