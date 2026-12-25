module RouteEffectTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

function readout(mem,frame,command;requested=(),clock=Dict{Int,Int}())
    trace=NamedTuple[]
    held=E.RebindWrite[]
    writes=E.rebind_predict(mem,frame,command;trace,held,requested,clock)
    @test all(t->issubset(t.reads,[r.event for r in mem.records]) &&
        issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    @test sort(held)==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.held]))
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test writes==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.edits]))
    issued=filter(t->t.kind==:route && t.status==:issued,trace)
    out=copy(frame)
    for row in issued, (_,x,y,a,b) in row.edits
        @assert out[y+1,x+1]==a && a!=b
        out[y+1,x+1]=b
    end
    (;issued,out,trace)
end

function observe!(mem,before,command,after)
    E.rebind_learn!(mem,before,command,(after,))
    after
end

function fixture(n,vertical,palette;interrupted=false)
    field,path,a,b=UInt8.(palette)
    side=n+1
    center=div(side,2)
    top=4
    origin=4*n
    point(x,y)=vertical ? (y,x) : (x,y)
    function image(offset)
        scene=fill(field,2*top+side,8*n)
        scene[top+center+1,origin-n+1:origin+n+side].=path
        scene[1:top+center+1,origin+n+center+1].=path
        if interrupted
            scene[top+center+1,origin+n+center+1]=field
        end
        for x in 0:n, y in 0:n
            scene[top+y+1,origin+offset*n+x+1]=x<center ? a : b
        end
        vertical ? permutedims(scene) : scene
    end
    anchor(offset)=point(origin+offset*n+center,top+center)
    (;image,anchor)
end

@testset "从往返位移提取引导条件和遮挡恢复" begin
    for (n,vertical,palette) in ((4,false,(6,5,9,13)),(5,true,(11,13,3,1)))
        forward=(2,-1,-1)
        reverse=(1,-1,-1)
        quiet=(4,-1,-1)
        (;image,anchor)=fixture(n,vertical,palette)
        mem=E.RebindMemory()
        observe!(mem,image(0),quiet,image(0))
        observe!(mem,image(0),quiet,image(0))
        observe!(mem,image(0),reverse,image(-1))
        @test isempty(readout(mem,image(-1),forward).issued)
        observe!(mem,image(-1),forward,image(0))
        @test mem.route.shape.stride==n
        @test readout(mem,image(0),forward).out==image(1)
        overlap=last(mem.route.visits).start+n
        @test E.route_under(mem.route,overlap,0)==palette[1]
        @test E.route_under(mem.route,overlap,div(n+1,2))==palette[2]
        x,y=anchor(0)
        old=Int(image(0)[y+1,x+1])
        held=readout(mem,image(0),quiet;requested=[(x,y,old,0)])
        @test only(only(held.issued).held)==(0,x,y,old,old)
        @test isempty(readout(mem,image(1),forward).issued)
        observe!(mem,image(0),forward,image(1))
        x,y=anchor(1)
        keep=readout(mem,image(1),forward;requested=[(x,y,old,0)])
        @test only(only(keep.issued).held)==(0,x,y,old,old)
        @test readout(mem,image(1),reverse).out==image(0)
        observe!(mem,image(1),reverse,image(1))
        refused=readout(mem,image(1),reverse)
        @test isempty(refused.issued)
        @test any(t->t.kind==:route && "6" in t.counterexamples,refused.trace)
        @test E.rebind_withdraw!(mem,"6")
        observe!(mem,image(1),quiet,image(1))
        @test readout(mem,image(1),reverse).out==image(0)
        @test E.rebind_withdraw!(mem,"4")
        @test isempty(readout(mem,image(1),reverse).issued)
        gap=fixture(n,vertical,palette;interrupted=true)
        stopped=E.RebindMemory()
        observe!(stopped,gap.image(0),quiet,gap.image(0))
        observe!(stopped,gap.image(0),reverse,gap.image(-1))
        observe!(stopped,gap.image(-1),forward,gap.image(0))
        x,y=anchor(0)
        result=readout(stopped,gap.image(0),forward;requested=[(x,y,old,0)])
        @test isempty(only(result.issued).edits) && only(only(result.issued).held)==(0,x,y,old,old)
        E.rebind_break!(stopped)
        @test isempty(readout(stopped,gap.image(0),forward;requested=[(x,y,old,0)]).issued)
    end
end

@testset "遮挡补位要求相对端点一致" begin
    visible=fill(-1,5,5)
    visible[1,3]=visible[5,3]=7
    @test E.route_bridge(visible,3,3)==7
    visible[3,1]=visible[3,5]=2
    @test E.route_bridge(visible,3,3)==-1
    visible[5,3]=visible[3,1]=-1
    @test E.route_bridge(visible,3,3)==-1
end
end
