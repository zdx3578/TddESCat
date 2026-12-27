module MeasuredIntervals
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory
function box(rng)
    x,y=rand(rng,-40:40),rand(rng,-40:40)
    (x,y,x+rand(rng,0:7),y+rand(rng,0:7))
end
@testset "对象绑定、绝对坐标、单位与有向间距分别核对" begin
    rng=MersenneTwister(68)
    rows=[(rand(rng,1:2),rand(rng,1:3),box(rng),box(rng)) for _ in 1:150]
    append!(rows,[(1,1,(1,2,3,3),(2,8,4,9)),(1,1,(6,1,8,2),(7,7,9,8)),
        (1,2,(1,2,3,3),(2,8,4,9)),(2,1,(2,1,3,3),(8,2,9,4))])
    expected=T.interval_readings(rows)
    function points()
        [(rand(rng,-8:8),rand(rng,-8:8),0x01) for _ in 1:rand(rng,1:30)]
    end
    lines=[(T.crossing_lines(points(),axis),axis,points(),(rand(rng,-3:3),rand(rng,-3:3))) for axis in rand(rng,1:2,240)]
    vals=[T.crossing_clearance(r...) for r in lines]
    role(i,t)=(;parent=string(i),port=1,template=t,reads=["read$i"])
    shape(i)=T.ColorCell[(0,0,UInt8(i))]
    vocab=Dict("slot$i"=>role(i,shape(i%4)) for i in 1:48)
    existing=Dict("old"=>role(0,shape(0)))
    owners=T.additional_numeric_roles(existing,vocab)
    N.with_backend(N.contract()) do
        actual=T.interval_readings(rows)
        for i in eachindex(expected)
            @test actual[i]==expected[i]
        end
        a,b,c,d=actual[end-3:end]
        @test a.position!=b.position && a.offset==b.offset && a.extent==b.extent
        @test a.clearance==b.clearance==d.clearance==4
        @test a.unit==1 && c.unit==2 && c.clearance==3
        @test a.extent==(3,2) && c.extent==(4,3)
        @test isempty(T.interval_readings(Tuple[]))
        @test_throws ArgumentError T.interval_readings([(0,1,a.box,a.ref)])
        @test_throws ArgumentError T.interval_readings([(1,0,a.box,a.ref)])
        for (r,gap) in zip(lines,vals)
            @test T.crossing_clearance(r...)==gap
        end
        @test isnothing(T.crossing_clearance(Dict(),1,shape(1),(1,1)))
        @test T.crossing_clearance(Dict(0=>[4]),1,shape(1),(0,4)) == -1
        @test T.crossing_clearance(Dict(0=>[4]),1,shape(1),(0,5)) == 0
        @test length(owners)==3 && T.additional_numeric_roles(existing,vocab)==owners
        @test length(T.additional_numeric_roles(existing,vocab;deduplicate=false))==length(vocab)
        @test isempty(T.additional_numeric_roles(merge(existing,owners),vocab))
        @test all(vocab[name]===r for (name,r) in owners)
    end
end
end
