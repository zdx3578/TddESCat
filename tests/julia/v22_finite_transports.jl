module TransportTests
using TddESCat, Test
const F=TddESCat.FiniteTransports
const cmd=(2,-1,-1)
const cache=Dict{Int,F.Normalizer}()

function row(x,y,w;tag="x",h=1)
    F.Trial(tag,cmd,(h,w),5,F.Point[(p,0) for p in x],F.Point[(p,0) for p in y])
end

# Enumerate every origin, period and step. No projections, anchors or
# difference constraints from the optimized solver are used in this check.
function reference(rows)
    options=Set{NTuple{4,Int}}()
    for axis in (1,2)
        w=rows[1].shape[3-axis]
        for m in 2:w, t in 0:w-m
            all(r->all(p->t<=p[axis]<t+m,r.source) &&
                   all(p->t<=p[axis]<t+m,r.target),rows) || continue
            for d in 1:m-1
                shift(p)=Base.setindex(p,t+mod(p[axis]-t+d,m),axis)
                all(r->sort(shift.(r.source))==r.target,rows) && push!(options,(axis,m,d,t))
            end
        end
    end
    options
end

function check(rows)
    f=F.fit(rows)
    if all(r->isempty(r.source) && isempty(r.target),rows)
        # Every permitted map vacuously fits. Observations constrain none
        # of them, including identity. There is no productive proposal.
        return f.status==:empty && isempty(f.carriers) && isnothing(f.plain) &&
            F.cycle(f,cmd,5,[(0,0)]).status==:empty &&
            length(reference(rows))==sum(sum((w-m+1)*(m-1) for m in 2:w;init=0) for w in rows[1].shape)
    end
    f.status==:plain && return all(r->sort([p.+f.plain for p in r.source])==r.target,rows)
    cs=Set((c.axis,c.size,c.step,b) for c in f.carriers for b in c.first:c.last)
    cs==reference(rows) || return false
    isempty(cs) && return f.status!=:finite
    f.status==:finite || return false
    for r in rows
        status,answer=F.advance(f,r.source,cache)
        status==:defined && answer==r.target || return false
    end
    true
end

@testset "每个物理宽度的算术程序均由目录派生并完整验证" begin
    for n in 2:64
        p=get!(()->F.synthesize(n),cache,n)
        @test p.table==[mod(k,n) for k in 0:2n-2]
        @test !isempty(p.programs) && p.attempted>length(p.programs)
        @test all(k->sort(p.table[k:k+n-1])==collect(0:n-1),1:n)
    end
    @test_throws ArgumentError F.synthesize(1)
    @test_throws ArgumentError F.synthesize(65)
end

@testset "有限地址的反向约束与全枚举一致" begin
    for w in 1:6
        sets=[[j for j in 0:w-1 if (s>>j)&1==1] for s in 0:(1<<w)-1]
        for x in sets, y in sets
            @test check([row(x,y,w)])
        end
        for a in 0:w-1,b in 0:w-1,c in 0:w-1,d in 0:w-1
            @test check([row([a],[b],w),row([c],[d],w;tag="y")])
        end
    end
    grid=F.Point[(x,y) for y in 0:2 for x in 0:1]
    supports=[F.Point[g for (j,g) in pairs(grid) if (mask>>(j-1))&1==1] for mask in 0:63]
    for s in supports,t in supports
        @test check([F.Trial("s",cmd,(3,2),5,s,t)])
    end
end

@testset "未知载体边界、撤证、混合命令和第 64 位" begin
    rows=[row([63],[62],64),row([0],[63],64;tag="y")]
    f=F.fit(rows)
    @test f.carriers==[F.Carrier(1,64,63,0,0)]
    @test length(F.cycle(f,cmd,5,[(63,0)];programs=cache).steps)==64
    @test F.cycle(f,cmd,5,[(63,0)];invalid=["y"]).status==:withdrawn
    @test_throws ArgumentError F.cycle(f,(3,-1,-1),5,[(63,0)])
    @test_throws ArgumentError F.cycle(f,cmd,6,[(63,0)])
    @test_throws ArgumentError F.fit([rows[1],rows[1]])
    @test_throws ArgumentError row([0,0],[0,1],2)
    g=F.fit([row([4],[2],8),row([2],[6],8;tag="y")])
    @test only(g.carriers)==F.Carrier(1,6,4,1,2)
    @test F.cycle(g,cmd,5,[(6,0)];programs=cache).steps==[[(4,0)],[(2,0)],[(6,0)]]
    @test F.cycle(g,cmd,5,[(1,0)];programs=cache).status==:outside
    @test F.cycle(g,cmd,5,[(3,0)];programs=cache).status==:ambiguous
end
end
