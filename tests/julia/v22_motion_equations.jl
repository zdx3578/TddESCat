module MotionEquationTests
using Test,TddESCat
const T=TddESCat
const M=T.MotionRevisions
const N=T.NativeActionCategory

# Direct pixel oracle. Enumerate every nonempty subset independently,
# normalize by the first point, then remove nonminimal supports.
function oracle(before,after)
    values=sort!(union(vec(before),vec(after)))
    actual=Tuple{M.Point,Vector{Int}}[]
    for mask in 1:2^length(values)-1
        colors=Int[v for (i,v) in enumerate(values) if !iszero(mask & (1<<(i-1)))]
        source=findall(in(colors),before)
        target=findall(in(colors),after)
        (isempty(source) || length(source)!=length(target)) && continue
        step=first(target)-first(source)
        !iszero(step) && all(i->source[i]+step==target[i],eachindex(source)) || continue
        push!(actual,((step[2],step[1]),colors))
    end
    Set((d,c) for (d,c) in actual if
        !any(p->p[1]==d && length(p[2])<length(c) && issubset(p[2],c),actual))
end

@testset "全取色与原始发生逐格比较，跨域外、空证据和颜色缺失" begin
    cache=Dict{String,N.MemberProof}()
    for input in Iterators.product(ntuple(_->UInt8(0):UInt8(2),6)...)
        before=reshape(collect(input[1:3]),1,3)
        after=reshape(collect(input[4:6]),1,3)
        eq=M.member_equations(before,after;cache)
        @test Set((r.step,c) for r in eq.records for c in r.classes)==oracle(before,after)
    end
    @test_throws DimensionMismatch M.member_equations(zeros(UInt8,2,2),zeros(UInt8,1,4))
    @test isempty(M.member_equations(zeros(UInt8,1,3),zeros(UInt8,1,3)).records)
end

@testset "来源签发区分单元锚点、可独选并与必要联合" begin
    a=UInt8[1 2 3 4 0 0 0 0 0]
    function alignment_for(t)
        b=permutedims(UInt8[0,0,0,0,t...,0])
        only(filter(r->r.step==(4,0),M.member_equations(a,b;event="aligned").records))
    end
    atom=alignment_for([2,3,4,1])
    free=alignment_for([1,2,3,4])
    mixed=alignment_for([2,1,3,4])
    # Removing any one colour from these two independent pairs fails.
    # The entire union is still not an atom.
    twins=alignment_for([2,1,4,3])
    for (record,accepted) in ((atom,"minimal"),(free,"parallel"),(mixed,""),(twins,""))
        for m in ("anchor","parallel","minimal","other")
            if accepted==m
                @test M.member_origin(record,m,[4,2,3,1]).method==m
            else
                @test_throws ErrorException M.member_origin(record,m,[1,2,3,4])
            end
        end
    end
    @test M.member_origin(twins,"minimal",[4,3]).method=="minimal"
    @test M.member_origin(mixed,"parallel",[4,3]).method=="parallel"
    @test M.member_origin(mixed,"anchor",[3]).method=="anchor"
    for bad in ([],[1,1,3,4],[1,2,3],[0,1,2,3],[1,2,3,5],Any[true,2,3,4])
        @test_throws ErrorException M.member_origin(atom,"minimal",bad)
    end
    @test_throws ErrorException M.member_origin(mixed,"minimal",[3])
    @test_throws ErrorException M.member_origin(free,"anchor",[0])
    @test_throws ErrorException M.member_origin(atom,"minimal",[1,2,3,4,0])
    altered=deepcopy(atom)
    pop!(altered.proof.forest)
    @test_throws ErrorException M.member_origin(altered,"minimal",[1,2,3,4])
    altered=deepcopy(atom)
    active=first(first(M.member_origin(atom,"minimal",[1,2,3,4]).tree))
    altered.occurrences[active]=(0,1,1)
    @test_throws ErrorException M.member_origin(altered,"minimal",[1,2,3,4])
end

function native()
    a=UInt8[1 2 3 0 0 0 0]
    b=UInt8[0 0 0 2 3 1 0]
    cache=Dict{String,N.MemberProof}()
    eq=M.member_equations(a,b;event="a",cache)
    r=only(filter(t->t.step==(3,0),eq.records))
    @test r.classes==[[1,2,3]]
    @test sum(last,r.occurrences)==10
    @test length(M.member_origin(r,"minimal",[1,2,3]).tree)==2
    retry=M.member_equations(a,b;event="b",cache)
    @test retry.stats.submitted==0 && retry.stats.hits==eq.stats.examined
    @test all(x.ref!=y.ref && x.classes==y.classes for (x,y) in zip(eq.records,retry.records))
    pop!(first(values(cache)).projection)
    @test_throws ErrorException M.member_equations(a,b;cache)
    missing=M.discover(UInt8[1 0 0],UInt8[0 2 0])
    @test any(t->t.kind=="union" && t.colors==[1,2],missing)
    # Rotate the axes without presupposing a horizontal command.
    swapped=M.member_equations(permutedims(a),permutedims(b))
    @test any(t->t.step==(0,3) && t.classes==[[1,2,3]],swapped.records)
end

@testset "三元必要合并、平移旋转、重复证据重绑与缓存篡改" begin
    native()
    N.with_backend(native,N.contract())
end
end
