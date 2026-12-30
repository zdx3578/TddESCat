using TddESCat, Test
include("v22_guard_clauses.jl")
include("v21_live_guard_inputs.jl")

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
