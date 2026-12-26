module GoalFibersTests
using Test,TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects

function check(access,answers,n)
    d=N.goal_fiber(access,answers;block=n)
    @test d.native==!isnothing(N.CHANNEL[])
    @test d.selected==[i for i in eachindex(answers) if access[i] && all(==(1),answers[i])]
    @test length(d.pieces)==cld(length(answers),n)
    for (i,b) in pairs(d.pieces)
        rows=answers[(i-1)*n+1:min(length(answers),i*n)]
        @test allunique(b.columns)
        @test all(k->[v[k]-2 for v in b.columns[b.binding]]==rows[k],eachindex(rows))
        @test issorted(b.counts;rev=true)
        @test maximum(b.classes)==length(unique(zip(b.allowed,rows)))
        @test d.native ? b.sent>0 && b.received>0 : b.sent==b.received==0
    end
    @test length(unique(d.classes))==length(unique(zip(access,answers)))
    d
end

@testset "逐维交目标的命令前像与用途商" begin
    @test_throws ArgumentError N.goal_fiber(Bool[],Vector{Int}[])
    @test_throws ArgumentError N.goal_fiber([true],[[2]])
    @test_throws ArgumentError N.goal_fiber([true],[[true]])
    @test_throws ArgumentError N.goal_fiber([true,false],[[1],[1,0]])
    @test_throws ArgumentError N.goal_fiber([true,false],[[1],[1]];block=33)
    for width in (true,false,2.0,0,-1,nothing,missing,1//1)
        @test_throws ArgumentError N.goal_fiber([true],[[1]];block=width)
    end
    @test N.goal_fiber([true],[[1]];block=UInt8(3)).block===3
    @test_throws ArgumentError N.goal_fiber([true,false],[Int[],Int[]])
    @test_throws ArgumentError N.goal_fiber([0],[[1]])
    rows=[Int8[1,0,1,1],Int8[1,-1,1,1],Int8[1,1,1,1],Int8[1,1,1,1],Int8[1,0,1,1]]
    access=Bool[1,1,0,1,1]
    q=check(access,rows,32)
    @test only(q.pieces).binding==[2,1,2,2]
    @test q.selected==[4] && q.classes==[1,2,3,4,1]
    samples=[Int8[x,y,z,x,z] for (x,y,z) in Iterators.product(-1:1,-1:1,-1:1)]
    full=vcat(vec(samples),[ones(Int8,5)],vec(samples))
    choices=trues(length(full))
    choices[27]=false
    N.with_backend(N.contract()) do
        check([true],[[0]],7)
        check([false],[[1]],1)
        check([false,true],[[-1,1],[1,-1]],3)
        check(access,rows,2)
        @test check(choices,full,32).selected==[28,55]
        @test check(choices,full,8).selected==[28,55]
        commands=A.Command[(6,u,1) for u in 0:3]
        target=A.Edit[(0,0,0,2),(5,3,4,2)]
        readings=A.ControlReading[A.ControlReading(cmd,ed,A.Edit[],false,["w"])
            for (cmd,ed) in zip(commands,([target[1]],A.Edit[],target,target))]
        ordinary=A.compare_controls(target,readings,commands[1],commands[4])
        result=A.compare_controls(target,readings,commands[1],commands[4];
            equalize=N.equalize,project=N.goal_fiber)
        @test ordinary==Base.structdiff(result,(projection=nothing,))
        @test result.selected==commands[3] && result.strict==:refuted
        @test result.projection.selected==[3]
        @test_throws ErrorException A.compare_controls(target,readings,commands[1],commands[4];
            project=(xs,ys)->(;selected=[4]))
        @test A.compare_controls(target,reverse(readings),commands[1],commands[4];
            equalize=N.equalize,project=N.goal_fiber).selected==result.selected
        if haskey(ENV,"TDDE_GOAL_FIBER")
            T.atomic_json(ENV["TDDE_GOAL_FIBER"],(;answers=full,access=choices,certificate=check(choices,full,13)))
        end
    end
end
end
