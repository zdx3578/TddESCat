module TransitPanelTests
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
    issued=filter(t->t.kind==:transit_panel && t.status==:issued,trace)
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


function fixture(unit,turn,swap;palette=(3,11,6,4,2,13),copies=1)
    ground,pigment,label,substrate,mark,alarm=palette
    mask=Bool[1 1 1 1; 1 0 0 0; 1 1 0 0; 1 0 0 1]
    panel=repeat(ifelse.(mask,UInt8(pigment),UInt8(substrate));inner=(unit,unit))
    center=9unit
    xpanel=2unit
    ypanel=8unit
    function scene(pos,phase;timer=0)
        frame=fill(UInt8(ground),15unit,24unit)
        frame[1,1:timer].=alarm
        x=center+pos*4unit
        y=3unit
        frame[y+1,center-4unit+1]=mark
        frame[y+1:y+unit,x+1:x+3unit].=pigment
        frame[y+unit+1:y+2unit,x+1:x+3unit].=label
        for i in 1:copies
            start=xpanel+6unit*(i-1)
            frame[ypanel+1:ypanel+4unit,start+1:start+4unit]=rotl90(panel,turn*phase)
        end
        swap ? permutedims(frame) : frame
    end
    scene,swap ? (ypanel,xpanel) : (xpanel,ypanel)
end

@testset "同色远端作用跟随实测接触，方向、尺寸和颜色均重读" begin
    plus=(4,-1,-1)
    minus=(1,-1,-1)
    for (u,turn,swap,palette) in ((1,1,false,(2,4,0,13,9,14)),
            (2,3,true,(3,7,4,15,8,0)),(3,2,true,(6,11,8,2,5,1)))
        scene,(x,y)=fixture(u,turn,swap;palette)
        mem=E.RebindMemory()
        a,b,c,d=scene(0,0),scene(1,0),scene(-1,1),scene(0,1)
        observe!(mem,a,plus,b)
        observe!(mem,b,minus,a)
        @test isempty(readout(mem,a,minus).issued)
        observe!(mem,a,minus,c)
        point=(x,y,Int(c[y+1,x+1]),palette[1])
        idle=readout(mem,c,plus;requested=[point])
        @test idle.out==d && !isempty(only(idle.issued).held)
        observe!(mem,c,plus,d)
        forecast=readout(mem,d,minus)
        @test forecast.out==scene(-1,2)
        @test length(forecast.issued)==1
        @test only(forecast.issued).support==["1","2","3","4"]
        @test isempty(readout(mem,d,minus;clock=Dict(x*size(d,1)+y+1=>0)).issued)
        seen=Ref(0)
        function equalize(pairs)
            seen[]+=length(pairs)
            E.local_equalizer(pairs)
        end
        conflict=(;writes=Dict((x,y)=>UInt8(palette[1])),equalize)
        trace=NamedTuple[]
        held=E.RebindWrite[]
        E.transit_predict!(conflict,mem,d,minus,trace,held,(),Dict{Int,Int}())
        @test only(trace).status==:conflict && seen[]==1
        @test isempty(held) && length(conflict.writes)==1
        observe!(mem,d,minus,c)
        rejected=readout(mem,c,plus)
        @test isempty(rejected.issued)
        @test any(t->t.kind==:transit_panel && t.counterexamples==["5"],rejected.trace)
        @test any(t->t.kind==:transit && t.status==:issued,rejected.trace)
        @test E.rebind_withdraw!(mem,"5")
        @test isnothing(mem.transit.panels.pattern.conflict)
        @test isempty(readout(mem,d,minus).issued)
        observe!(mem,d,plus,scene(1,1))
        observe!(mem,scene(1,1),minus,d)
        @test readout(mem,d,minus).out==scene(-1,2)
    end
end

@testset "重置由中断以外的真实补充记录支持，歧义不签发" begin
    plus=(5,-1,-1)
    minus=(2,-1,-1)
    scene,_=fixture(1,1,false)
    a,b,c,d=scene(0,0;timer=3),scene(1,0;timer=2),scene(0,0;timer=1),scene(-1,1)
    mem=E.RebindMemory()
    observe!(mem,a,plus,b)
    observe!(mem,b,minus,c)
    observe!(mem,c,minus,d)
    @test isempty(readout(mem,d,plus).issued)
    observe!(mem,d,plus,a)
    observe!(mem,a,plus,b)
    observe!(mem,b,minus,c)
    observe!(mem,c,minus,d)
    @test readout(mem,d,plus).out==scene(0,0)
    @test E.rebind_withdraw!(mem,"4")
    @test isempty(readout(mem,d,plus).issued)
    duplicate,_=fixture(1,1,false;copies=2)
    mem=E.RebindMemory()
    for (p,q,t,r,command) in ((0,1,0,0,plus),(1,0,0,0,minus),
            (0,-1,0,1,minus),(-1,0,1,1,plus))
        observe!(mem,duplicate(p,t),command,duplicate(q,r))
    end
    @test isnothing(mem.transit.panels.pattern)
    @test isempty(readout(mem,duplicate(0,1),minus).issued)
end
end
