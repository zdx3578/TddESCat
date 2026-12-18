using Test, TddESCat

@testset "按角色全支撑和相对参照逐相位验算" begin
    T=TddESCat
    role=T.ColorCell[(0,0,0x02),(1,0,0x02)]
    q=(;role,orientations=T.MotionShape[],binding=(point=(1,4),orientation=1))
    function frame(point;shift=0)
        pixels=zeros(UInt8,8,12)
        pixels[4:6,6+shift].=3
        if !isnothing(point)
            x,y=point
            pixels[y+1,x+1:x+2].=2
        end
        return pixels
    end
    origin=frame(q.binding.point)
    function answer(path;shift=0,boundary=:continuous)
        frames=[frame(p;shift) for p in path]
        phases=[(;binding=isnothing(p) ? nothing : (point=p,orientation=1)) for p in path]
        return T.occupation_program(q,origin,frames,phases,boundary)
    end
    end_only=only(answer([(8,4)]).references)
    @test end_only.side_change==:observed && end_only.window==:unsampled
    @test end_only.sides==[1] && isempty(end_only.across)
    sample=only(answer([(4,1),(8,4)]).references)
    @test sample.across==[0] && sample.entry == -1 && sample.sides==[0,1]
    @test sample.window==:sampled && sample.clearance==[1,nothing]
    changed=only(answer([(4,1),(8,4)];shift=1).references)
    @test changed.window==:changing_reference && changed.side_change==:unknown
    gap=only(answer([nothing,(8,4)]).references)
    @test gap.window==:missing_binding && gap.side_change==:observed
    @test isempty(answer([(8,4)];boundary=:new_level).references)
    @test answer([nothing]).status==:unbound
    @test answer([(2,4)]).status==:no_interval
end
