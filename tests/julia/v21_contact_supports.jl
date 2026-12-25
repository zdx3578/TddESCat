module ContactEffectTests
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
    issued=filter(t->t.kind==:contact && t.status==:issued,trace)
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


function sample(n,active,passives;transposed=false,extra=false)
    frame=fill(UInt8(10),9n,14n)
    frame[3n+1:4n,4n+2].=13
    frame[3n+1:4n,1:2n].=1
    function draw(x,y,value)
        frame[y+1:y+n,x+1:x+n].=6
        t=isodd(n) ? 2 : 1
        frame[y+t+1:y+n-t,x+t+1:x+n-t].=value
        if isodd(n)
            for i in (x+1,x+n), j in (y+1,y+n)
                frame[j,i]=10
            end
        end
    end
    draw(active*n,3n,7)
    for (slot,shade) in passives
        draw(slot*n,3n,shade)
        abs(slot-active)==1 || continue
        x=slot>active ? active*n+n : active*n+1
        frame[3n+2:4n-1,x].=7
    end
    extra && draw(9n,6n,4)
    transposed ? permutedims(frame) : frame
end

@testset "带内部标记的同形支持在移动、交换、接触与分离时共同重绑" begin
    for n in (4,7), transposed in (true,false), extra in (true,false)
        mem=E.RebindMemory()
        image(a,b=7,v=12)=sample(n,a,[b=>v];transposed,extra)
        forward=(3,-1,-1)
        back=(1,-1,-1)
        click(place)=transposed ? (6,3n+1,place*n+1) : (6,place*n+1,3n+1)
        frame=image(2)
        @test isempty(readout(mem,frame,forward).issued)
        frame=observe!(mem,frame,forward,image(3))
        @test !isnothing(mem.contacts)
        @test mem.contacts.shape.copies==(extra ? 3 : 2)
        @test isempty(readout(mem,frame,forward).issued)
        frame=observe!(mem,frame,forward,image(4))
        @test readout(mem,frame,forward).out==image(5)
        frame=observe!(mem,frame,forward,image(5))
        @test isempty(readout(mem,frame,forward).issued)
        frame=observe!(mem,frame,forward,image(6))
        @test isempty(readout(mem,frame,click(7)).issued)
        frame=observe!(mem,frame,click(7),image(7,6,8))
        @test readout(mem,frame,click(6)).out==image(6,7,8)
        frame=observe!(mem,frame,click(6),image(6,7,8))
        @test readout(mem,frame,click(7)).out==image(7,6,8)
        frame=observe!(mem,frame,back,image(5,7,8))
        @test readout(mem,frame,forward).out==image(6,7,8)
        for slot in 4:-1:2
            @test readout(mem,frame,back).out==image(slot,7,8)
            frame=observe!(mem,frame,back,image(slot,7,8))
        end
        @test isempty(readout(mem,frame,back).issued)
        frame=observe!(mem,frame,back,frame)
        stayed=readout(mem,frame,back)
        @test !isempty(stayed.issued)
        @test stayed.out==frame
        @test !isempty(only(stayed.issued).held)
        @test readout(mem,frame,forward).out==image(3,7,8)
        frame=observe!(mem,frame,forward,image(4,7,8))
        bad=readout(mem,frame,forward)
        @test isempty(bad.issued)
        @test any(t->t.kind==:contact && t.counterexamples==[last(mem.records).event],bad.trace)
        @test readout(mem,frame,back).out==image(3,7,8)
        @test E.rebind_withdraw!(mem,last(mem.records).event)
        @test !haskey(mem.contacts.law.disputed,forward)
        @test isempty(readout(mem,image(2,7,8),forward).issued)
        frame=observe!(mem,image(2),forward,image(3))
        @test readout(mem,frame,forward).out==image(4)
        E.rebind_break!(mem)
        @test isempty(readout(mem,frame,forward).issued)
    end
end

@testset "接触传递由先例决定停止条件，原子冲突与撤证" begin
    for n in (4,7)
        mem=E.RebindMemory()
        function image(active,other,value)
            field=sample(n,active,[other=>value])
            field[3n+1:4n,10n+1:11n].=1
            field
        end
        forward=(2,-1,-1)
        back=(4,-1,-1)
        frame=image(2,5,12)
        frame=observe!(mem,frame,forward,image(3,5,12))
        frame=observe!(mem,frame,forward,image(4,5,12))
        @test isempty(readout(mem,frame,forward).issued)
        frame=observe!(mem,frame,forward,image(4,9,12))
        launch=last(mem.records).event
        frame=observe!(mem,frame,(6,9n+1,3n+1),image(9,4,8))
        for i in 8:-1:5
            frame=observe!(mem,frame,back,image(i,4,8))
        end
        @test readout(mem,frame,back).out==image(5,2,8)
        p=(3n+1,3n+1)
        requested=[(p...,10,12)]
        clock=Dict(p[1]*size(frame,1)+p[2]+1=>12)
        r=readout(mem,frame,back;requested)
        @test any(e->e[2:3]==p,only(r.issued).held)
        r=readout(mem,frame,back;requested,clock)
        @test all(e->e[2:3]!=p,only(r.issued).held)
        overlap=(2n+1,3n+1)
        forced=Dict(overlap=>UInt8(0))
        binding=(;writes=copy(forced),equalize=E.local_equalizer)
        trace=NamedTuple[]
        held=E.RebindWrite[]
        E.contact_predict!(binding,mem,frame,back,trace,held,(),Dict{Int,Int}())
        @test only(trace).status==:conflict
        @test isempty(held) && binding.writes==forced
        @test E.rebind_withdraw!(mem,launch)
        @test isempty(readout(mem,frame,back).issued)
        @test all(r->r.event!=launch,mem.records)
    end
end

@testset "新反例只撤回被遮挡位置的静态恢复" begin
    n=4
    mem=E.RebindMemory()
    image(a)=sample(n,a,[8=>5])
    forward=(2,-1,-1)
    back=(1,-1,-1)
    frame=observe!(mem,image(2),forward,image(3))
    frame=observe!(mem,frame,forward,image(4))
    frame=observe!(mem,frame,forward,image(5))
    @test readout(mem,frame,forward).out==image(6)
    changed=image(6)
    changed[3n+2,5n+2]=13
    frame=observe!(mem,frame,forward,changed)
    @test (5n+1,3n+1) in mem.contacts.law.unstable
    frame=observe!(mem,frame,back,image(5))
    @test isempty(readout(mem,frame,back).issued)
    frame=observe!(mem,frame,back,image(4))
    @test readout(mem,frame,back).out==image(3)
end
end
