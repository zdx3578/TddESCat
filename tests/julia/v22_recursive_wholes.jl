module RecursiveWholeTests
using TddESCat, Test, Random
const T=TddESCat
const R=T.RecursiveWholes
const N=T.NativeActionCategory
const D=T.GeneratedReads
function fixture(masks,width)
    sites=[[i] for i in eachindex(masks)]
    R.Domain("e",1,collect(1:width),BigInt.(masks),sites)
end
function edits_moving(masks,phases)
    before=zeros(UInt8,1,length(masks))
    frames=Matrix{UInt8}[]
    frame=copy(before)
    for k in 1:phases
        for i in eachindex(masks)
            iszero(masks[i]&R.bit(k)) || (frame[i]=k)
        end
        push!(frames,copy(frame))
    end
    d=D.begin!(D.History(),"a",before)
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e","a",(2,-1,-1),before,frames))
end
@testset "逐槽续接与重新打开计数、时序用途" begin
    d=edits_moving([0,3,5,6,6],3)
    f=R.domain(d,only(d.samples),1)
    @test f.letters==[0,3,5,6] && f.sites==[[1],[2],[3],[4,5]]
    c=R.Closure(f)
    @test R.advance!(c,2)==:pending && c.work==2
    @test_throws ArgumentError R.interface(c)
    while R.advance!(c,3)==:pending end
    @test c.paths==R.build(f).paths
    a=R.interface(c)
    @test length(a.strict)==3 && length(R.distinguish(a,c.ids[3],c.ids[5]).word)==2
    @test R.refinement(a)==[2,5,8]
    @test R.expand(c,[2,3,4])==0
    @test R.distinguish(a,1,1).status=="stable"
    b=R.build(fixture([0,1,3,6,12],4))
    x=R.interface(b)
    @test x.labels[b.ids[4]]==x.labels[b.ids[12]] && length(x.strict)==1
    for use in (:count,:identity)
        y=R.interface(b,use)
        @test y.labels[b.ids[4]]!=y.labels[b.ids[12]]
        @test last(R.refinement(y))==length(b.states)
    end
    @test_throws ArgumentError R.interface(b,:unknown)
    high=R.bit(132)
    @test last(R.refinement(R.interface(R.build(fixture([0,3,1|high,2|high],132)))))==8
    @test R.domain(d,only(d.samples),3).letters==f.letters
    blank=edits_moving([0,0],2)
    for col in 1:3
        z=R.interface(R.build(R.domain(blank,only(blank.samples),col)))
        @test isempty(z.strict) && last(R.refinement(z))==length(z.representatives)
    end
end

@testset "拒绝域、未知与空解分立，反传只恢复失去的槽" begin
    a=R.interface(R.build(fixture([0,3,5,6],3)))
    i,j,k=a.strict
    rows=[(i,i),(i,j),(k,i)]
    good=(status=:defined,output=0,protected=true)
    wait=(status=:unknown,output=nothing,protected=true)
    bad=(status=:rejected,output=nothing,protected=true)
    columns=[[1,1],[1,1]]
    @test R.joint(columns,[good,good]).status==:pending
    @test R.joint(columns,[good,wait];complete=true).gaps==[2]
    @test_throws ArgumentError R.joint(columns,[good,merge(wait,(;output=1))];complete=true)
    function run()
        certificate=R.certify(a)
        one=R.repair(a,rows[1:2])
        two=R.repair(a,rows)
        @test certificate.classes==8 && certificate.slots==2
        @test one.failure.removed==[2] && one.covers==[2] && two.covers==[3]
        @test R.joint(columns,[good,good];complete=true).status==:defined
        @test R.joint(columns,[good,bad];complete=true).conflict==(1,2)
        @test R.joint(columns,[good,merge(good,(;protected=false))];complete=true).status==:conflict
        (;certificate,one,two)
    end
    local_result=run()
    N.with_backend(N.contract()) do
        @test run()==local_result
    end
end

@testset "按完整展开与独立逐槽细化核对全部可达输入" begin
    rng=MersenneTwister(587)
    for n in 1:7, trial in 1:9
        masks=sort!(unique!(rand(rng,0:(1<<n)-1,rand(rng,1:12))))
        c=R.build(fixture(masks,n))
        for use in R.USES
            a=R.interface(c,use)
            @test last(R.refinement(a))==length(a.boundaries)
            counts=0
            for i in eachindex(c.states),j in eachindex(c.states)
                raw=R.expand(c,[c.paths[i];c.paths[j]])
                label=R.combine(a,i,j)
                counts+=Int(R.observe(use,raw)==R.observe(use,a.boundaries[label]))
            end
            @test counts==length(c.states)^2
        end
    end
end
end
