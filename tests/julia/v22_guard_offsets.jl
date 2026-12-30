using TddESCat, Test
include("v22_guard_clauses.jl")
include("v21_live_guard_inputs.jl")
include("v22_guard_join_settlement.jl")

@testset "关系观测跳过联想排序的标签和坐标，保留全部角色、接触和成员" begin
    T=TddESCat
    frame=zeros(UInt8,9,11)
    frame[2,2:4].=3
    frame[3,5:7].=3
    frame[6,2:6].=4
    members=filter(g->first(g)[3]==3,T.public_components(frame))
    whole=sort!(reduce(vcat,members))
    focus(shape)=T.MotionBinding(shape,T.anchor(shape))
    sample=first(members)
    subjects=Any[focus(sample),focus(sample[1:2]),focus(whole),
        T.member_binding(frame,[sample[1:2],sample[2:end]],"observation"),
        T.CountRelationBinding("stable",members,whole),
        T.CountRelationBinding("duplicate",[sample,sample],sort([sample;sample])),
        T.CountRelationBinding("empty",T.MotionShape[],T.ColorCell[])]
    retained(x)=Base.structdiff(x,(;x.hints,x.locations))
    for binding in subjects, connectivity in (4,8)
        prior=T.support_features(frame,binding;connectivity)
        direct=T.support_features(frame,binding;connectivity,orders=false)
        @test isnothing(direct.hints) && isnothing(direct.locations)
        @test retained(prior)==retained(direct)
        @test T.support_features(frame,binding;connectivity)==prior
        @test prior.locations isa Dict && !isempty(prior.locations)
    end
end

@testset "组件颜色守卫逐项比较原顺序和偏移，不把未知误当反例" begin
    T=TddESCat
    frame=zeros(UInt8,12,13)
    frame[3:5,3:4].=0x02
    frame[2,8:9].=0x04
    frame[3,7:9].=0x04
    parts=T.color_components(frame)
    function original(at,offsets,pigment)
        x,y=at
        checkbounds(Bool,frame,y+1,x+1) || return T.unknown_truth
        s=parts.groups[parts.owner[y+1,x+1]]
        T.anchor(s)==at && T.position_offsets(s)==offsets || return T.unknown_truth
        frame[y+1,x+1]==pigment ? T.proven : T.disproven
    end
    for s in parts.groups
        point=T.anchor(s)
        offsets=T.position_offsets(s)
        for at in (point,point .+ (1,1),(-1,0),(13,12)), color in (0x00,0x02,0x04),
                expected in (offsets,reverse(offsets),offsets[1:end-1],vcat(offsets,T.Pixel[(5,5)]))
            value=original(at,expected,color)
            @test T.component_color_at(frame,parts,at,expected,color)==value
            absolute=T.ComponentColor(at,expected,color)
            @test T.evaluate_predicate(absolute,frame,nothing,nothing,[],parts)==value
            relative=T.RelativeComponentColor(at .- point,expected,color)
            @test T.evaluate_predicate(relative,frame,(;anchor=point),nothing,[],parts)==value
            @test T.evaluate_predicate(relative,frame,nothing,nothing,[],parts)==T.unknown_truth
        end
    end
end
