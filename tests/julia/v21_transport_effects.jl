module TransportEffectTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

function verify(memory,frame,command)
    trace=NamedTuple[]
    held=E.RebindWrite[]
    writes=E.rebind_predict(memory,frame,command;trace,held)
    @test all(t->issubset(t.reads,[r.event for r in memory.records]),trace)
    @test all(t->issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    @test writes==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.edits]))
    @test sort(held)==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.held]))
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test isempty(intersect([e[2:3] for e in held],[e[2:3] for e in writes]))
    output=copy(frame)
    for (phase,x,y,prior,value) in writes
        @assert phase==0 && prior!=value && output[y+1,x+1]==prior
        output[y+1,x+1]=value
    end
    (;output,writes,held,trace)
end

function carried(x,y,len;vertical=true)
    frame=fill(UInt8(1),25,39)
    frame[y:y+3,x:x+3].=6
    frame[y+1:y+2,x+1:x+2].=3
    frame[y+1,x+4:x+3+len].=8
    frame[y+2,x+4:x+3+len].=2
    vertical ? frame : permutedims(frame)
end

@testset "共同位移的相连成员可独立延长及缩短" begin
    for vertical in (false,true)
        step=(2,-1,-1)
        image(x,y,n)=carried(x,y,n;vertical)
        start=image(5,3,5)
        target=image(5,7,5)
        memory=E.RebindMemory()
        @test isempty(verify(memory,start,step).writes)
        E.rebind_learn!(memory,start,step,[target];event="carry")
        for extent in (2,9)
            before=image(12,12,extent)
            after=image(12,16,extent)
            proposed=verify(memory,before,step)
            @test proposed.output==after
            @test any(t->t.kind==:transport && t.status==:issued && "carry" in t.support,proposed.trace)
        end
        frame=image(12,12,9)
        E.rebind_learn!(memory,frame,step,[frame];event="no-move")
        rejected=verify(memory,frame,step)
        @test any(t->t.kind==:transport && t.status==:counterexample &&
            "no-move" in t.counterexamples,rejected.trace)
        @test E.rebind_withdraw!(memory,"no-move")
        @test verify(memory,frame,step).output==image(12,16,9)
        @test E.rebind_withdraw!(memory,"carry")
        @test isempty(verify(memory,frame,step).writes)
    end
end

function observed(x,state)
    frame=fill(UInt8(8),13,38)
    frame[7:9,x:x+2].=7
    frame[1:2,34:35].=state
    frame
end

@testset "两个不同前态回到共同参照，命令独有成员按实证单独复用" begin
    mem=E.RebindMemory()
    advance=(4,-1,-1)
    return_to_origin=(1,-1,-1)
    first=observed(3,2)
    second=observed(9,2)
    E.rebind_learn!(mem,first,advance,[second];event="a")
    E.rebind_learn!(mem,second,return_to_origin,[observed(3,5)];event="b")
    E.rebind_learn!(mem,observed(3,5),advance,[observed(18,5)];event="c")
    weak=verify(mem,observed(18,5),return_to_origin)
    @test !any(t->t.kind==:convergence && t.status==:issued,weak.trace)
    E.rebind_learn!(mem,observed(18,5),return_to_origin,[first];event="d")
    current=observed(26,2)
    E.rebind_learn!(mem,first,advance,[current];event="e")
    answer=verify(mem,current,return_to_origin)
    @test answer.output==observed(3,5)
    @test any(t->t.kind==:convergence && t.status==:issued &&
        issubset(["b","d"],t.support),answer.trace)
    @test !isempty(answer.held)
    @test all(t->t[4]==answer.output[t[3]+1,t[2]+1],answer.held)
    E.rebind_learn!(mem,current,return_to_origin,[current];event="refute")
    E.rebind_learn!(mem,current,advance,[second];event="f")
    denied=verify(mem,second,return_to_origin)
    @test any(t->t.kind==:convergence && t.status==:counterexample &&
        "refute" in t.counterexamples,denied.trace)
    @test E.rebind_withdraw!(mem,"refute")
    retry=verify(mem,second,return_to_origin)
    @test retry.output==observed(3,5)
    @test E.rebind_withdraw!(mem,"b")
    @test !any(t->t.kind==:convergence && t.status==:issued,
        verify(mem,second,return_to_origin).trace)
end

end
