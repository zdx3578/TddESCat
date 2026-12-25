module TransitEffectTests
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
    issued=filter(t->t.kind==:transit && t.status==:issued,trace)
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


function fixture(n,k,swap;colors=(3,8,1,14,10,0))
    base,a,b,wall,mark,alarm=colors
    h,w=7n,20n*k+6n
    center(j)=(20j-10)*n
    locate(j,index)=center(j)+(-1)^(j+1)*3n*index
    function offset(j,index)
        x=locate(j,index)
        swap ? (2n,x) : (x,2n)
    end
    function scene(indices;barriers=(),marked=(),signal=0)
        board=fill(UInt8(base),h,w)
        for (j,index) in barriers
            x=locate(j,index)
            board[2n+1:4n,x+1:x+3n].=wall
        end
        for (j,index) in marked
            x=locate(j,index)
            board[2n+1,x+1]=mark
        end
        board[1,1:signal].=alarm
        for (j,index) in enumerate(indices)
            x=locate(j,index)
            board[2n+1:3n,x+1:x+3n].=a
            board[3n+1:4n,x+1:x+2n].=b
        end
        swap ? permutedims(board) : board
    end
    scene,offset
end

@testset "同形角色各自重绑位置、步幅和受阻证据" begin
    plus=(3,-1,-1)
    minus=(1,-1,-1)
    for (n,k,swap,palette) in ((1,1,false,(8,14,3,4,0,6)),
             (2,2,true,(0,1,8,15,6,9)),(3,3,false,(14,6,0,5,7,2)))
        scene,offset=fixture(n,k,swap;colors=palette)
        barriers=((1,2),)
        a=scene(zeros(Int,k);barriers)
        b=scene(ones(Int,k);barriers)
        c=scene(vcat(1,fill(2,k-1));barriers)
        mem=E.RebindMemory()
        @test isempty(readout(mem,a,plus).issued)
        observe!(mem,a,plus,b)
        @test isempty(readout(mem,b,plus).issued)
        observe!(mem,b,minus,a)
        localstep=readout(mem,a,plus)
        @test localstep.out==b
        @test length(only(localstep.issued).edits)==10n^2*k
        observe!(mem,a,plus,b)
        @test isempty(readout(mem,b,plus).issued)
        observe!(mem,b,plus,c)
        observe!(mem,c,minus,scene(vcat(0,ones(Int,k-1));barriers))
        E.rebind_break!(mem)
        @test isempty(readout(mem,b,plus).issued)
        observe!(mem,a,plus,b)
        u,v=offset(1,1)
        x,y=offset(1,0)
        predicted=readout(mem,b,plus;requested=[(x,y,palette[1],palette[2])])
        @test predicted.out==c
        entry=only(predicted.issued)
        @test (0,u,v,palette[2],palette[2]) in entry.held
        @test !isempty(entry.support)
        @test isempty(readout(mem,b,plus;clock=Dict(u*size(b,1)+v+1=>0)).issued)
        altered=copy(b)
        altered[v+1,u+1]=palette[4]
        @test isempty(readout(mem,altered,plus).issued)
        conflict=(;writes=Dict((u,v)=>UInt8(palette[1])),equalize=E.local_equalizer)
        trace=NamedTuple[]
        held=E.RebindWrite[]
        E.transit_predict!(conflict,mem,b,plus,trace,held,(),Dict{Int,Int}())
        @test only(trace).status==:conflict
        @test isempty(held) && length(conflict.writes)==1
        @test E.rebind_withdraw!(mem,"4")
        @test isempty(readout(mem,b,plus).issued)
    end
end

@testset "纹理进入与揭露、耗尽时重置、异动后局部撤证" begin
    plus=(4,-1,-1)
    minus=(5,-1,-1)
    scene,offset=fixture(2,1,false)
    marked=((1,1),)
    a=scene([0];marked,signal=4)
    b=scene([1];marked,signal=3)
    c=scene([0];marked,signal=2)
    d=scene([1];marked,signal=1)
    e=scene([2];marked)
    mem=E.RebindMemory()
    initial=scene([-1];marked,signal=5)
    observe!(mem,initial,plus,a)
    observe!(mem,a,plus,b)
    observe!(mem,b,minus,c)
    @test readout(mem,c,plus).out==scene([1];marked,signal=2)
    observe!(mem,c,plus,d)
    @test readout(mem,d,plus).out==scene([2];marked,signal=1)
    observe!(mem,d,plus,e)
    @test isempty(readout(mem,e,minus).issued)
    observe!(mem,e,minus,initial)
    observe!(mem,initial,plus,a)
    observe!(mem,a,plus,b)
    observe!(mem,b,minus,c)
    observe!(mem,c,plus,d)
    observe!(mem,d,plus,e)
    @test readout(mem,e,minus).out==scene([-1];marked)
    @test E.rebind_withdraw!(mem,"6")
    @test isempty(readout(mem,e,minus).issued)
    observe!(mem,e,minus,initial)
    observe!(mem,initial,plus,scene([1];marked,signal=4))
    row=readout(mem,scene([1];marked,signal=4),plus)
    @test isempty(row.issued)
    @test any(r->r.kind==:transit && r.status==:counterexample &&
        r.counterexamples==[last(mem.records).event],row.trace)
    @test E.rebind_withdraw!(mem,last(mem.records).event)
    @test !haskey(mem.transit.disputed,plus)
end

@testset "载体切换、局部交叠与带孔外壳另行保留" begin
    plus=(1,-1,-1)
    minus=(4,-1,-1)
    scene,offset=fixture(2,1,false)
    a=scene([0])
    b=scene([1])
    for (command,out) in (((6,1,1),b),((3,-1,-1),circshift(a,(0,1))))
        mem=E.RebindMemory()
        observe!(mem,a,plus,b)
        observe!(mem,b,minus,a)
        @test readout(mem,a,plus).out==b
        observe!(mem,a,command,out)
        outcome=readout(mem,out,plus)
        @test isempty(outcome.issued)
        @test any(t->t.kind==:transit && t.counterexamples==["3"],outcome.trace)
        @test E.rebind_withdraw!(mem,"3")
        @test isnothing(mem.transit.coupled)
    end
    shell=fill(UInt8(1),8,16)
    shell[3:6,2:5].=6
    shell[4:5,3:4].=1
    next=circshift(shell,(0,5))
    @test isnothing(E.transit_discover(E.RebindEvent("h",plus,shell,next,true)))
    # A transferred coloured interior is part of the observed form.
    shell[4:5,3:4].=0
    filled=E.transit_discover(E.RebindEvent("f",plus,shell,circshift(shell,(0,5)),true))
    @test !isnothing(filled) && length(filled.form)==16
end

@testset "相容保持按格去重，保留每组分别通过一致性检查的证据" begin
    frame=fill(UInt8(1),4,6)
    member=Dict((2,0)=>UInt8(1))
    held=E.RebindWrite[]
    trace=NamedTuple[]
    seen=Ref(0)
    function equalize(pairs)
        seen[]+=length(pairs)
        E.local_equalizer(pairs)
    end
    binding=(;writes=Dict{E.RebindPoint,UInt8}(),equalize)
    for kind in (:transit,:contact)
        E.rebind_commit!(binding,member,trace,kind,frame,E.RebindEvent[];held)
    end
    @test seen[]==1
    @test held==[(0,2,0,1,1)]
    @test length(trace)==2 && all(t->t.status==:issued && t.held==held,trace)
end
end
