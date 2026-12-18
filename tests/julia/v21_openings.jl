using Test,TddESCat

@testset "从剩余冲突派生全支撑可放置偏移并保持截面相关性" begin
    T=TddESCat
    # A two-cell vertical subject has three overlapping transverse
    # placements. Both sections have an opening, but no common offset.
    f=zeros(UInt8,10,16)
    f[5:6,4].=3
    f[5,5]=7
    f[6,6]=7
    cells=Set([(3,4),(3,5)])
    cross=T.opening_counts(f,cells,(1,0),2)
    @test cross.landing[8]==1 && cross.corridor[8]==0
    @test T.opening_counts(f,cells,(1,0),1).landing[8]==1
    @test isnothing(T.opening_counts(f,cells,(-1,0),4))
    @test isnothing(T.opening_counts(f,Set([(3,0),(3,1)]),(1,0),2))
    @test T.opening_counts(permutedims(f),Set(reverse.(collect(cells))),(0,1),2)==cross
    @test_throws ArgumentError T.ContrastGuard(:corridor_offsets,(1,1),2,7,1,true)
    @test_throws ArgumentError T.ContrastGuard(:landing_offsets,(2,0),2,7,1,true)
    function trial(id,pass;at=4)
        g=zeros(UInt8,14,20)
        g[5:6,at].=3
        g[5,at+1]=7
        g[pass ? 5 : 6,at+2]=7
        out=copy(g)
        if pass
            out[5:6,at].=0
            out[5:6,at+4].=3
        end
        T.PublicTrial(T.MotionExample(id,"pre"*id,1,g,out,[2]),Dict("id"=>1))
    end
    p=trial("yes",true)
    n=trial("no",false)
    role=T.point_component(T.public_components(p.sample.before),(3,4))
    effect=T.EffectModel(:translation,T.shape_template(role),nothing,[4,0],T.MotionShape(),false)
    rule=T.JointMechanism("passage",1,[effect],[],"yes",[T.anchor(role)],[(0,0)],UInt8[0],nothing,nothing)
    model=T.fit_joint_condition(rule,[p,n],(;allow_full_frame=false,context_radii=(),history_lengths=()))
    atoms=[a for p in model.condition.atoms for a in T.guard_leaves(p)]
    @test any(a->a isa T.ContrastGuard && a.op==:corridor_offsets && a.member==7,atoms)
    @test model.condition.complete && model.condition.feasible
    for pass in (true,false)
        later=trial("next",pass;at=10)
        frame=later.sample.before
        groups=T.public_components(frame)
        answer=T.candidate_evaluation(model,frame,groups,T.enclosure_pairs(groups),later.action,[2];relative_transfer=true)
        @test answer.truth==(pass ? T.proven : T.disproven)
    end
end
