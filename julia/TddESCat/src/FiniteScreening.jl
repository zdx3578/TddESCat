# With the cancelled slot set to zero, a single legal choice of the
# remaining parameters can prove that an edge cannot raise the radius.
# This is a witness about an inequality, never about a whole program.
@inline function corner_value(row::Form,corner)
    value=row[1]
    for i in 1:3
        term,bad=Base.mul_with_overflow(row[i+1],corner[i])
        bad && return nothing
        value,bad=Base.add_with_overflow(value,term)
        bad && return nothing
    end
    value
end

@inline function corner_test(first::Form,last::Form,slot,corner)
    a=corner_value(first,corner)
    b=corner_value(last,corner)
    (isnothing(a) || isnothing(b)) && return :expand
    x,y=first[slot+1],last[slot+1]
    (x==typemin(Int128) || y==typemin(Int128)) && return :expand
    u,v=abs(y),abs(x)
    # If the larger weight multiplies a nonnegative term and the sum
    # is nonnegative, neither a product nor a gcd is needed.
    if (a>=0 && b>=0) || (a>=0 && u>=v && b>=-a) || (b>=0 && v>=u && a>=-b)
        return :ordered
    end
    p,bad=Base.mul_with_overflow(u,a)
    bad && return :expand
    q,bad=Base.mul_with_overflow(v,b)
    bad && return :expand
    r,bad=Base.add_with_overflow(p,q)
    !bad && r>=0 ? :scalar : :expand
end

function witness_corner(slot,word,radius)
    # Raise the first surviving coordinate. All other live parameters
    # use their own legal minima. The cancelled slot contributes zero.
    first=slot==1 ? 2 : 1
    ntuple(i->Int128(i==slot || i>length(word) ? 0 :
        i==first ? radius : word[i]==1 ? 1 : 2),3)
end

function screened_bound(rule::Pairing,rows,word)
    floor=all(==(1),word) ? 1 : 2
    corner=witness_corner(rule.slot,word,floor)
    ordered=scalar=expanded=0
    n=length(rows)
    # Work backwards to test recent edges first. Every edge is visited
    # and the logical record is independent of this physical schedule.
    for j in n:-1:2
        a=rows[j][rule.left]
        b=rows[j==n ? 1 : j+1][rule.right]
        x,y=a[rule.slot+1],b[rule.slot+1]
        ((x<0<y) || (y<0<x)) || continue
        test=corner_test(a,b,rule.slot,corner)
        if test===:ordered
            ordered+=1
        elseif test===:scalar
            scalar+=1
        else
            expanded+=1
            floor=max(floor,radius_bound(eliminate(a,b,rule.slot),word))
            corner=witness_corner(rule.slot,word,floor)
        end
    end
    (;minimum=floor,examined=max(0,n-1),combined=ordered+scalar+expanded,
        ordered,scalar,expanded)
end
