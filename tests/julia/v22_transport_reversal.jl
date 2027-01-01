module ReversalTests
using TddESCat, Test
const F=TddESCat.FiniteTransports
const V=TddESCat.TransportReversal
const a=(6,2,3)
const b=(6,3,2)
const c=(1,-1,-1)

function steps(m,d,n,offset,axis)
    pos(x)=F.Point[axis==1 ? (offset+x,0) : (0,offset+x)]
    shape=axis==1 ? (1,m+2offset) : (m+2offset,1)
    row(i,cmd,x,y)=F.Trial(string(i),cmd,shape,7,pos(x),pos(y))
    past=[row(0,b,d,0)]
    for j in 1:n
        push!(past,row(j,a,mod((j-1)*d,m),mod(j*d,m)))
    end
    past
end

@testset "完整命令的逆序试验与撤证" begin
    programs=Dict{Int,F.Normalizer}()
    choices(past,menu=[6];kwargs...)=V.ask(past,a,menu,last(past).target;programs,kwargs...)
    for m in 3:12, d in 1:m-1, axis in 1:2, offset in (0,2)
        gcd(m,d)==1 || continue
        chain=steps(m,d,2m-1,offset,axis)
        for n in m:2m-1
            rows=chain[1:n+1]
            result=choices(rows)
            @test result.status==:defined
            q=only(result.questions)
            @test q.command==b && q.teachers==["0"]
            @test q.witness.reverse==last(rows).source
            @test q.witness.restored==q.witness.returned==last(rows).target
            @test q.forward==(n==2m-1 ? chain[1].target : chain[n+2].target)
            if n==m && offset==0
                @test isnothing(q.direct)
            end
        end
        @test choices(chain;invalid=Set(["0"])).status==:withdrawn
        @test choices(chain;invalid=Set(["1"])).status==:withdrawn
        @test choices(chain,[1]).status==:unavailable
    end
    rows=steps(5,2,5,2,1)
    @test choices(rows[1:1]).status==:unknown
    @test choices(rows[1:2]).status==:inapplicable
    @test isempty(choices(rows[2:end]).questions)
    @test_throws ArgumentError choices(vcat(rows,rows))
    @test_throws ArgumentError choices(rows[[1,3,4]])
    @test_throws ArgumentError V.ask(rows,a,[6],first(rows).source)
    empty=F.Trial("e",a,(1,1),7,F.Point[],F.Point[])
    @test choices([empty]).status==:empty
    r=last(rows)
    stay=F.Trial("c",c,r.shape,r.mark,r.target,r.target)
    both=vcat(rows,stay)
    @test length(choices(both).questions)==1
    other=choices(both,[1,6]).questions
    @test [q.command for q in other]==[c,b]
    @test isnothing(other[1].witness) && other[1].direct==r.target
    @test !isnothing(other[2].witness)
    later=F.Trial("b",b,r.shape,r.mark,r.target,r.target)
    @test isempty(choices(vcat(rows,later)).questions)
end
end
