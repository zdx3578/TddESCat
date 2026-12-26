module EffectFactorTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const T=TddESCat

function cycle_example(name,inks,stride,w,cmd)
    prior=fill(UInt8(20),4,stride*length(inks)+1)
    result=copy(prior)
    for (i,c) in pairs(inks)
        r=1+(i-1)*stride:(i-1)*stride+w
        prior[1:2,r].=c
        result[1:2,r].=inks[mod1(i-1,length(inks))]
    end
    result[end,end]=23
    change=A.action_frame_diff(name,"init",(cmd,-1,-1),prior,[result])
    row=A.factor_window(change,prior)
    selection=only(A.closed_factors(row.diagram))
    @test length(selection)==length(inks)
    @test row.residual==[(size(prior,2)-1,3,20,23)]
    @test sort([row.common;row.residual])==change.endpoint
    (;before=prior,change,row.diagram,selection)
end

@testset "历史交换与多端回路均由相同的先读后写图产生" begin
    for n in 2:5
        l=cycle_example("A",collect(1:n),3,2,1)
        r=cycle_example("B",collect(11:10+n),5,3,4)
        shared=T.shared_effect(l,r)
        @test !isnothing(shared)
        @test length(shared.right.common)==n*6 && length(shared.left.common)==n*4
        @test length(shared.right.residual)==1
        @test shared.left.instance.purpose==:reconstruction
        @test shared.left.command!=shared.right.command
    end
    x=cycle_example("first",[1,4],2,1,1)
    m=A.effect_program(x.diagram,x.selection)
    current=UInt8[6 3 1;9 8 2]
    rebound=A.rebind_effect(m.program,[([(1,0),(1,1)],(-1,0)),([(0,0),(0,1)],(1,0))],"measured")
    @test A.effect_expansion(rebound,current)==A.edits(current,current[:,[2,1,3]])
    @test_throws ArgumentError A.rebind_effect(m.program,Any[],"")
    @test_throws ArgumentError A.rebind_effect(m.program,[([(1,1)],(1,0))],"bound")
    @test_throws ErrorException A.effect_expansion(rebound,current[:,1:1])
end

@testset "成员部分重合、扇出和剩余变化分开保存" begin
    x=UInt8[4 4 4 7 7 0 0]
    z=UInt8[1 1 1 4 4 4 4]
    c=A.action_frame_diff("a","r",(3,-1,-1),x,[z,x])
    p=A.factor_window(c,x,1)
    @test isempty(c.endpoint) && isempty(A.factor_window(c,x).diagram.ports)
    @test length(p.common)==4 && length(p.residual)==3
    @test length(p.diagram.arrows)==4
    @test isempty(A.closed_factors(p.diagram))
    @test A.effect_expansion(A.effect_program(p.diagram),x)==p.common
    recovered=A.factor_window(c,x,2)
    @test length(recovered.common)==3 && sort([recovered.common;recovered.residual])==A.edits(z,x)
    @test_throws ArgumentError A.factor_window(c,x,3)
    @test_throws ArgumentError A.factor_window(A.action_frame_diff("a","r",(7,-1,-1),x,[z]),x,1)
    limited=A.factor_window(c,x,1;work=0)
    @test length(limited.diagram.deferred)==2 && isempty(limited.common)
    @test limited.residual==A.edits(x,z)
    @test_throws ErrorException A.factor_edits(p.diagram,z,A.edits(x,z))
    @test_throws ArgumentError A.effect_diagram([(0,1,1,2),(0,1,1,2)])
    h=A.CommonHistory()
    push!(h.events,A.EvidenceRow(A.concrete("a","r",(3,-1,-1),x,[z]),x,[3]))
    @test A.member_diagram(h,1)===A.member_diagram(h,1)
    @test A.member_diagram(h,1;work=0)!==A.member_diagram(h,1)
end
end
