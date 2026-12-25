module WidgetEffectTests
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
    issued=filter(t->t.kind==:widget && t.status==:issued,trace)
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


function fixture(n,swapped,palette)
    a,b,u,v=palette
    first,second=4,7+n
    top=5
    middle=n÷2
    function click(x,y)
        swapped ? (6,y,x) : (6,x,y)
    end
    ctrl=(left,x,y)->click((left ? first : second)+x,top+y)
    function picture(state,tick)
        f=fill(UInt8(0),n+18,3n+20)
        f[1,2:end].=7
        f[1,2:1+tick].=13
        for (start,active) in ((first,state!=2),(second,state==2))
            color=active ? a : b
            for i in 0:n-1, j in 0:n-1
                if i==0 || i==n-1 || j==0 || j==n-1 || (j==1 && abs(i-middle)<=1)
                    j==0 && i==middle && continue
                    f[top+j+1,start+i+1]=color
                end
            end
            f[top+3,start+3]=11
        end
        for k in 0:2
            for (x,y) in ((0,0),(0,1),(1,1),(2,1))
                f[n+10+y,3+6k+(k==0 ? 2-x : x)]=k==state ? u : v
            end
        end
        for x in 1:4:15
            f[n+14:n+15,x+2].=state==2 ? 10 : 1
        end
        swapped ? permutedims(f) : f
    end
    (;picture,ctrl,click,middle)
end

@testset "从交换成员识别点击域、分离独立位移、恢复联动响应" begin
    for n in (7,10), swapped in (false,true)
        palette=swapped ? (4,8,6,15) : (12,5,9,2)
        (;picture,ctrl,click,middle)=fixture(n,swapped,palette)
        mem=E.RebindMemory()
        frame=picture(0,0)
        outside=click(2,2)
        frame=observe!(mem,frame,outside,picture(0,1))
        frame=observe!(mem,frame,outside,picture(0,2))
        frame=observe!(mem,frame,ctrl(true,middle,middle),picture(1,3))
        @test isempty(readout(mem,frame,ctrl(false,2,3)).issued)
        frame=observe!(mem,frame,ctrl(false,3,3),picture(2,4))
        reverse=ctrl(true,2,2)
        @test readout(mem,frame,reverse).out==picture(1,4)
        @test readout(mem,frame,ctrl(true,0,0)).out==picture(1,4)
        @test isempty(readout(mem,frame,ctrl(true,middle,0)).issued)
        @test isempty(readout(mem,frame,ctrl(false,0,0)).issued)
        @test isempty(readout(mem,frame,outside).issued)
        @test readout(mem,picture(1,7),ctrl(false,1,1)).out==picture(2,7)
        @test readout(mem,picture(0,7),ctrl(true,3,3)).out==picture(1,7)
        modified=copy(frame)
        _,x,y=ctrl(false,2,2)
        modified[y+1,x+1]=3
        @test isempty(readout(mem,modified,reverse).issued)
        (_,u,v,a,_)=first(only(readout(mem,frame,reverse).issued).edits)
        key=u*size(frame,1)+v+1
        @test isempty(readout(mem,frame,reverse;clock=Dict(key=>a)).issued)
        forced=Dict((u,v)=>UInt8(a))
        binding=(;writes=copy(forced),equalize=E.local_equalizer)
        trace=NamedTuple[]
        E.widget_predict!(binding,mem,frame,reverse,trace,nothing,Dict{Int,Int}())
        @test only(trace).status==:conflict && binding.writes==forced
        E.rebind_break!(mem)
        @test readout(mem,frame,reverse).out==picture(1,4)
        frame=observe!(mem,frame,reverse,frame)
        disputed=readout(mem,frame,reverse)
        @test isempty(disputed.issued)
        @test any(t->t.kind==:widget && last(mem.records).event in t.counterexamples,disputed.trace)
        @test readout(mem,picture(1,9),ctrl(false,4,4)).out==picture(2,9)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test readout(mem,frame,reverse).out==picture(1,4)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test isempty(readout(mem,frame,reverse).issued)
        # A fresh exchange with an unexplained extra component cannot
        # support reversing every observed change.
        mem=E.RebindMemory()
        frame=observe!(mem,picture(1,2),ctrl(false,3,3),picture(2,3))
        @test isempty(readout(mem,frame,reverse).issued)
    end
end

@testset "孤立成员的双向证据沿同形支撑重绑" begin
    for n in (2,5)
        draw=function (u,v)
            local frame=fill(UInt8(6),21,31)
            frame[4,4:n+3].=u
            frame[7:n+6,15].=v
            frame
        end
        mem=E.RebindMemory()
        a,b=4,11
        left=(6,3,3)
        other=(6,14,n+5)
        frame=observe!(mem,draw(a,a),left,draw(b,a))
        @test isempty(readout(mem,frame,other).issued)
        frame=observe!(mem,frame,left,draw(a,a))
        @test readout(mem,frame,other).out==draw(a,b)
        @test readout(mem,draw(b,b),other).out==draw(b,a)
        @test isempty(readout(mem,draw(a,b),left).issued)
        broken=copy(frame)
        broken[6,15]=13
        @test isempty(readout(mem,broken,other).issued)
        frame=observe!(mem,frame,other,frame)
        disputed=readout(mem,frame,other)
        @test isempty(disputed.issued)
        @test any(t->t.kind==:widget && last(mem.records).event in t.counterexamples,disputed.trace)
        @test readout(mem,draw(a,b),other).out==draw(a,a)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test readout(mem,frame,other).out==draw(a,b)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test isempty(readout(mem,frame,other).issued)
        @test isempty(readout(E.RebindMemory(),frame,other).issued)
        mem=E.RebindMemory()
        active=observe!(mem,draw(a,a),left,draw(b,a))
        observe!(mem,active,left,draw(a,a))
        passive=replace(draw(a,a),UInt8(6)=>UInt8(0))
        @test isempty(readout(mem,passive,other).issued)
        observe!(mem,passive,left,passive)
        held=only(readout(mem,passive,other).issued)
        @test length(held.held)==n && isempty(held.edits)
        @test all(q->q[4]==q[5]==a,held.held)
        _,x,y,_,_=first(held.held)
        key=x*size(frame,1)+y+1
        @test isempty(readout(mem,passive,other;clock=Dict(key=>b)).issued)
        forced=Dict((x,y)=>UInt8(b))
        binding=(;writes=copy(forced),equalize=E.local_equalizer)
        trace=NamedTuple[]
        holds=E.RebindWrite[]
        E.widget_predict!(binding,mem,passive,other,trace,holds,Dict{Int,Int}())
        @test only(trace).status==:conflict && binding.writes==forced && isempty(holds)
        changed=replace(draw(a,b),UInt8(6)=>UInt8(0))
        observe!(mem,passive,other,changed)
        @test isempty(readout(mem,passive,other).issued)
        @test readout(mem,draw(a,a),other).out==draw(a,b)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test length(only(readout(mem,passive,other).issued).held)==n
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test isempty(readout(mem,passive,other).issued)
    end
end
end
