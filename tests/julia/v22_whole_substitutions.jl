module WholeSubstitutionTests
using Test,TddESCat
const T=TddESCat
const R=T.RecursiveWholes
const N=T.NativeActionCategory
const D=T.GeneratedReads

function make(masks,width)
    R.build(R.Domain("source",1,collect(1:width),big.(masks),[[i] for i in eachindex(masks)]))
end

function reference(a,i;exclude=0)
    c=a.closure
    n=length(c.domain.letters)
    # Enumerate subsets independently only on tiny finite domains.
    for mask in 1:(1<<n)-1
        indices=findall(k->!iszero(mask&(1<<(k-1))),1:n)
        exclude in indices && continue
        issubset(c.paths[i],indices) && continue
        state=c.ids[R.expand(c,indices)]
        a.labels[state]==a.labels[i] && return true
    end
    false
end

@testset "逐个禁用原成员与直接子集枚举一致" begin
    checked=found=different=0
    for mask in 1:255
        c=make([i for i in 0:7 if !iszero(mask&(1<<i))],3)
        for use in R.USES
            a=R.interface(c,use)
            @test isnothing(R.substitute(a,1))
            for i in a.strict
                checked+=1
                path=R.substitute(a,i)
                @test !isnothing(path)==reference(a,i)
                isnothing(path) && continue
                found+=1
                proof=R.exchange(a,i,path)
                different+=Int(!proof.raw_equal)
                @test proof.raw_equal || use==:exists
                @test length(proof.witnesses)==length(path)>=2
                for (k,p) in pairs(path)
                    residual=filter(!=(p),path)
                    more=R.expand(c,residual)
                    key=R.bit(proof.witnesses[k])
                    @test !iszero(key&more) && iszero(key&R.expand(c,path))
                    if use==:exists
                        support=R.expand(c,proof.contexts[k])
                        @test !iszero(more&support) && iszero(R.expand(c,path)&support)
                    end
                end
            end
        end
    end
    @test checked>0
    @test found==different==0 # at most two distinct proper supersets per singleton
end

@testset "存在严格替换时，一致性仍按已声明用途判定" begin
    strict=found=lost=0
    # All four-element families of distinct nonempty generators on four
    # keys. Some admit a decomposition only on part of the current frame.
    for u in 1:12, v in u+1:13, w in v+1:14, z in w+1:15
        c=make([u,v,w,z],4)
        for use in (:exists,:identity)
            a=R.interface(c,use)
            for i in a.strict
                strict+=1
                path=R.substitute(a,i)
                @test !isnothing(path)==reference(a,i)
                isnothing(path) && continue
                found+=1
                proof=R.exchange(a,i,path)
                for k in path
                    alt=R.substitute(a,i;allowed=j->j!=k)
                    @test isnothing(alt) || k ∉ alt
                    # Check availability under an arbitrary rival restriction.
                    @test !isnothing(alt)==reference(a,i;exclude=k)
                    lost+=Int(isnothing(alt))
                end
                j=c.ids[R.expand(c,path)]
                @test all(t->R.combine(a,i,t)==R.combine(a,t,j),eachindex(c.states))
                if use==:exists
                    for (h,context) in pairs(proof.contexts)
                        more=R.expand(c,[k for (l,k) in pairs(path) if l!=h])
                        @test !iszero(more&R.expand(c,context)) && iszero(c.states[j]&R.expand(c,context))
                    end
                end
            end
        end
    end
    @test strict>found>0 && lost>0
end

@testset "替换保留存在用途，计数与成员身份单独核对" begin
    c=make([3,5,6,9,10,12,15],4)
    a=R.interface(c)
    i=first(a.strict)
    @test R.substitute(a,i)==[2,4]
    @test R.exchange(a,i,[2,4]).raw_equal
    @test_throws ArgumentError R.exchange(a,i,[1,2])
    @test_throws ArgumentError R.exchange(a,i,[2,2])
    @test_throws ArgumentError R.exchange(a,i,[4,5])
    @test_throws ArgumentError R.exchange(a,i,[0,2])
    @test_throws ArgumentError R.exchange(a,i,[2,4,7])
    @test_throws ArgumentError R.substitute(a,0)
    @test_throws ArgumentError R.exchange(a,1,[2,4])
    # A fifth key is dominated by the first. It survives one decomposition
    # but not the other. No parent using only nonemptiness detects it.
    c=make(sort([3+16,5+16,6,9,10,12]),5)
    a=R.interface(c)
    i=only(i for i in a.strict if a.boundaries[a.labels[i]]==1)
    paths=[findall(k->!iszero(c.domain.letters[k]&R.bit(t)),eachindex(c.domain.letters)) for t in (1,5)]
    b=R.interface(c,:count)
    j=c.ids[R.expand(c,paths[2])]
    k=c.ids[R.expand(c,paths[1])]
    @test a.labels[k]==a.labels[j] && b.labels[k]!=b.labels[j]
    @test !isnothing(R.substitute(a,i))
    @test_throws ArgumentError R.exchange(b,k,paths[2])
end

end
