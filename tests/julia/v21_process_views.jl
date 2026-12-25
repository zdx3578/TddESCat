module ProcessViewsTest
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const start=UInt8[2 1 3;4 5 6]
const a=(0,0,2,8)
const b=(0,0,8,2)
const p=A.phase_claim
const stop=A.end_claim
const net=A.full_phase
process(rows...)=A.process_views(copy(start),rows)

@testset "各窗口的参照、结束与首帧恢复" begin
    q=process(net(1,:adjacent,[a]),p(2,:adjacent,:hold),net(3,:adjacent,[b]),stop(4))
    @test q.duration==3 && q.endpoint.reference==:endpoint && isempty(q.endpoint.changes)
    @test length(q.cumulative)==3 && q.cumulative[2].changes==[a]
    @test isempty(q.adjacent[2].changes) && q.adjacent[3].changes==[b]
    @test all(t->t.retained+length(t.changes)==6,q.adjacent)
    @test process(net(1,:adjacent,[a])).duration===nothing
    @test process(net(1,:adjacent,[a])).endpoint===nothing
    @test all(q.images[1].pixels.==UInt8[8 1 3;4 5 6])
    @test q.images[1].pixels==q.images[2].pixels
    frames=map(s->s.pixels,q.images)
    pattern=A.action_frame_diff("after","before",(3,-1,-1),start,frames)
    @test A.verify_public_views(pattern,frames).adjacent==q.adjacent
    @test isnothing(A.verify_public_views(A.action_frame_diff("e",nothing,(0,-1,-1),nothing,frames),frames))
    @test_throws ErrorException A.verify_public_views(pattern,frames[2:3])
end

@testset "未声明域和冲突不得隐式变成保持" begin
    partial=p(1,:adjacent,:partial;changes=[a],retained=[(2,1)],conflicts=[(1,1)])
    q=process(partial,p(2,:adjacent,:hold),p(3,:adjacent,:unknown),
              p(4,:cumulative,:hold),stop(5))
    @test count(q.images[1].known)==2
    @test q.images[1].conflict[2,2] && !q.images[1].known[2,2]
    @test q.adjacent[1].retained==1 && q.adjacent[2].retained==2
    @test q.images[2].conflict==q.images[1].conflict
    @test count(q.images[3].known)==0
    @test count(q.adjacent[4].known)==0
    @test all(q.endpoint.known) && q.endpoint.retained==6
    @test_throws ErrorException process(partial,net(2,:adjacent,[(1,0,1,0)]))
    @test_throws ErrorException process(p(1,:adjacent,:partial;changes=[a],retained=[(0,0)]))
    @test_throws ErrorException process(p(1,:adjacent,:partial;conflicts=[(2,0),(2,0)]))
    @test_throws ErrorException process(net(1,:adjacent,[a,a]))
    @test_throws ErrorException process(net(1,:adjacent,[b]))
    @test_throws ErrorException process(net(1,:adjacent,[(3,0,1,0)]))
    @test_throws ErrorException process(net(1,:adjacent,[(1,0,1,256)]))
    @test_throws ErrorException process(p(1,:adjacent,:complete))
    @test_throws ErrorException process(p(1,:adjacent,:unknown;changes=[a]))
    @test_throws ErrorException process(net(2,:adjacent,[a]))
    @test_throws ErrorException process(net(1,:endpoint,[a]))
    @test_throws ErrorException process(stop(1))
    @test_throws ErrorException process(net(1,:adjacent,[a]),stop(2),stop(3))
    @test start==UInt8[2 1 3;4 5 6]
end
end
