module MemberFamiliesTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

# A synthetic public reading with two unrelated sets on parallel baselines.
# Lay out a reference image without invoking the generated interpreter.
function image(a,b,chosen;labels=(77,25),base=0)
    picture=fill(UInt8(base),34,47)
    for (group,(sites,y)) in enumerate(((a,7),(b,24)))
        key=labels[group]
        picture[y+1,minimum(sites)+1:maximum(sites)+1].=55
        for x in sites
            picture[y:y+2,x:x+2].=(x,y)==chosen ? 52 : 39
            picture[y+1,x+1]=key
        end
        centre=sum(sites)÷length(sites)
        picture[y-1:y+3,centre-1:centre+3].=key
        picture[y+1,centre+1]=105
    end
    picture
end

@testset "聚合坐标与离散取整" begin
    a=Set([(1,3),(7,6),(10,4),(13,9)])
    for (op,answer) in zip(A.SiteAggregates,((7,6),(7,5),(8,6),(8,6),(7,4)))
        @test A.member_centre(op,a)==answer
        @test isnothing(A.member_centre(op,empty(a)))
    end
    @test A.member_centre(:nearest_mean,Set([(2,3),(3,4)]))==(2,4)
    @test_throws OverflowError A.member_centre(:lower_mean,[(typemax(Int),0),(1,0)])
end

@testset "共同读数、重新绑定及撤证" begin
    for (labels,base) in (((77,25),0),((19,201),9))
        f(x,y,chosen)=image((x,12,33),(4,13,y),chosen;labels,base)
        p=f(3,39,(3,7))
        q=f(6,39,(6,7))
        r=f(6,39,(39,24))
        s=f(6,36,(36,24))
        mem=A.RebindMemory()
        c1,c2,c3=(6,6,7),(6,39,24),(6,36,24)
        A.rebind_learn!(mem,p,c1,[q];event="move")
        @test !isnothing(mem.family)
        @test mem.family.support==["move"]
        @test isnothing(A.family_prediction(mem,q,c2,Dict()))
        A.rebind_learn!(mem,q,c2,[r];event="select")
        model=mem.family
        @test (model.moved,model.changed)==(1,1)
        @test length(model.choice)==1
        frozen=copy(r)
        current=A.family_prediction(mem,r,c3,Dict())
        @test current.pred.mode==:move
        @test r==frozen
        trace=NamedTuple[]
        edits,overlap,claim=A.family_commit(r,current,A.Edit[],Dict(),trace,A.local_equalizer,mem.records)
        @test sort(edits)==sort(A.edits(r,s))
        @test claim.family.programs==["lower_mean"]
        @test claim.family.result==(17,24)
        @test length(claim.family.links)==25
        @test overlap.overlap==0
        @test only(trace).support==["move","select"]
        same=A.family_prediction(mem,r,c2,Dict())
        @test same.pred.mode==:hold
        @test isnothing(same.pred.overlay)
        @test A.family_prediction(mem,r,c1,Dict()).pred.mode==:switch
        @test isnothing(A.family_prediction(mem,r,(1,-1,-1),Dict()))
        rebound=A.family_prediction(mem,p,c1,Dict())
        @test rebound.model!==mem.family && rebound.model.pose.locations!=mem.family.pose.locations
        @test rebound.pred.mode==:move
        @test isnothing(A.family_prediction(mem,vcat(p,p[end:end,:]),c1,Dict()))
        A.rebind_break!(mem)
        @test !mem.family.attached
        @test A.rebind_withdraw!(mem,"select")
        @test mem.family.support==["move"]
        @test isnothing(A.family_prediction(mem,r,c3,Dict()))
        @test !A.rebind_withdraw!(mem,"select")
    end
end

@testset "短暂显示、局部替换和复原" begin
    before=zeros(UInt8,11,13)
    shown=copy(before)
    shown[5,5:6].=2
    alt=copy(shown)
    alt[5,6]=3
    shape=A.FamilyShape([(0,1)],[(1,0)],0,3,4,5,false)
    case=A.FamilyTransition("prior",:hold,Set(),(4,4),2)
    label=case.event
    parts=[A.edits(before,shown),A.edits(shown,alt),A.Edit[],A.edits(alt,before)]
    row=(;prior=before,windows=parts)
    expected=[:display,:substitution,:substitution,:start]
    @test A.family_schedule(row,case,Set(),shape,true)==(;steps=expected,source=label)
    @test isnothing(A.family_schedule(row,case,Set(),shape,false))
    push!(parts[3],(8,4,0,9))
    @test isnothing(A.family_schedule(row,case,Set(),shape,true))
    @test A.family_schedule(row,case,Set([(8,4)]),shape,true).steps==expected
end
end
