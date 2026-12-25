module RigidEffectTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

function observe(mem,frame,command;requested=(),clock=Dict{Int,Int}())
    trace=NamedTuple[]
    held=E.RebindWrite[]
    edits=E.rebind_predict(mem,frame,command;trace,held,requested,clock)
    @test edits==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.edits]))
    @test sort(held)==sort!(unique!(E.RebindWrite[e for t in trace if t.status==:issued for e in t.held]))
    @test all(t->issubset(t.reads,[r.event for r in mem.records]) &&
        issubset(t.support,t.reads) && issubset(t.counterexamples,t.reads),trace)
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test isempty(intersect([e[2:3] for e in held],[e[2:3] for e in edits]))
    output=copy(frame)
    for (phase,x,y,a,b) in edits
        @assert phase==0 && a!=b && output[y+1,x+1]==a
        output[y+1,x+1]=b
    end
    rigid=filter(t->t.kind==:rigid && t.status==:issued,trace)
    (;output,trace,rigid,held)
end

function receipt!(mem,frame,command,after;label=nothing)
    E.rebind_learn!(mem,frame,command,(after,);event=label)
    after
end

function display_at!(frame,shape,x,y)
    for i in CartesianIndices(shape)
        u,v=x+i[2],y+i[1]
        if !iszero(shape[i]) && checkbounds(Bool,frame,v,u)
            frame[v,u]=shape[i]
        end
    end
    frame
end

@testset "转动后裁切，继续转动恢复曾经可见的成员" begin
    rotate=(2,-1,-1)
    down=(4,-1,-1)
    for n in (1,2,4)
        mem=E.RebindMemory()
        shape=repeat(UInt8[3 3 9 3;3 0 0 0];inner=(n,n))
        x,y=n,2n
        image()=display_at!(zeros(UInt8,9n,12n),shape,x,y)
        frame=image()
        @test isempty(observe(mem,frame,rotate).rigid)
        for i in 1:2
            shape=rotr90(shape)
            i>1 && @test observe(mem,frame,rotate).output==image()
            frame=receipt!(mem,frame,rotate,image())
        end
        for i in 1:5
            y+=n
            if i>1
                result=observe(mem,frame,down)
                @test result.output==image()
                @test !isempty(only(result.rigid).held)
            end
            frame=receipt!(mem,frame,down,image())
        end
        original=copy(frame)
        for i in 1:4
            shape=rotr90(shape)
            forecast=observe(mem,frame,rotate)
            @test length(forecast.rigid)==1 && forecast.output==image()
            frame=receipt!(mem,frame,rotate,image())
        end
        @test frame==original
        # The caller can submit alternative writes to the complement.
        # Only a previously observed hold is a valid competing reading.
        p=(8n,3n)
        q=(p[1],p[2],0,2)
        requested=[q]
        @test (0,p...,0,0) in observe(mem,frame,rotate;requested).held
        clock=Dict(p[1]*size(frame,1)+p[2]+1=>2)
        @test !((0,p...,0,0) in observe(mem,frame,rotate;requested,clock).held)
        checks=Ref(0)
        eq(pairs)=(checks[]+=1;E.local_equalizer(pairs))
        binding=(writes=Dict(p=>UInt8(4)),equalize=eq)
        trace=NamedTuple[]
        held=E.RebindWrite[]
        E.rebind_layer!(binding,mem,frame,rotate,trace,held,requested,Dict{Int,Int}())
        @test checks[]==1 && only(trace).status==:conflict
        @test binding.writes==Dict(p=>UInt8(4)) && isempty(held)
        E.rebind_break!(mem)
        @test isempty(observe(mem,frame,rotate).rigid)
    end
end

@testset "预期位移未发生时仅暂停有反证的命令" begin
    mem=E.RebindMemory()
    shape=UInt8[3 1 1;3 0 0]
    rotate=(3,-1,-1)
    move=(2,-1,-1)
    board(x)=display_at!(zeros(UInt8,12,17),shape,x,2)
    frame=board(3)
    shape=rotr90(shape)
    frame=receipt!(mem,frame,rotate,board(3);label="turn")
    frame=receipt!(mem,frame,move,board(4);label="advance")
    @test observe(mem,frame,move).output==board(5)
    receipt!(mem,frame,move,frame;label="unexpected-rest")
    refused=observe(mem,frame,move)
    @test isempty(refused.rigid)
    @test any(t->t.kind==:rigid && t.status==:counterexample &&
        "unexpected-rest" in t.counterexamples,refused.trace)
    shape=rotr90(shape)
    @test observe(mem,frame,rotate).output==board(4)
    @test E.rebind_withdraw!(mem,"unexpected-rest")
    @test !E.rebind_withdraw!(mem,"unexpected-rest")
    # Crossing a withdrawn event has no continuity witness.
    @test isnothing(mem.layer)
    @test isempty(observe(mem,frame,rotate).rigid)
end


function palette_scene(a,b,active,n)
    canvas=zeros(UInt8,12n,32n)
    left=fill(UInt8(4),3n,5n)
    right=fill(UInt8(5),3n,3n)
    active==1 && (left[n+1,2n+1]=7)
    active==2 && (right[n+1,n+1]=7)
    display_at!(canvas,left,a,4n)
    display_at!(canvas,right,b,4n)
end

@testset "先切换再迁移，覆盖和再揭露保持完整形状" begin
    swap=(3,-1,-1)
    east=(1,-1,-1)
    for n in (1,2)
        mem=E.RebindMemory()
        a,b=16n,2n
        scene(active)=palette_scene(a,b,active,n)
        frame=receipt!(mem,scene(1),swap,scene(2))
        @test isempty(observe(mem,frame,east).rigid)
        b+=2n
        frame=receipt!(mem,frame,east,scene(2))
        frame=receipt!(mem,frame,swap,scene(1))
        a+=2n
        left=observe(mem,frame,east)
        @test length(left.rigid)==1 && left.output==scene(1)
        frame=receipt!(mem,frame,east,scene(1))
        @test observe(mem,frame,swap).output==scene(2)
        frame=receipt!(mem,frame,swap,scene(2))
        while b<26n
            b+=2n
            attempt=observe(mem,frame,east)
            @test length(attempt.rigid)==1
            if b==a-2n
                # No prior overpaint order. Neither an edit nor a hold is
                # certified on first contact with this surface.
                claimed=only(attempt.rigid)
                @test all(q->!(a<=q[2]<b+3n),vcat(claimed.edits,claimed.held))
                @test any(q->q[2]>=b+3n,claimed.held)
            else
                @test attempt.output==scene(2)
            end
            frame=receipt!(mem,frame,east,scene(2))
        end
        @test observe(mem,frame,swap).output==scene(1)
    end
end

@testset "位移伴随朝向变化不直接取得自由转动资格" begin
    command=(1,-1,-1)
    frame=zeros(UInt8,12,15)
    glyph=UInt8[4 4 6;4 4 4;4 4 4]
    display_at!(frame,glyph,2,4)
    shifted=display_at!(zero(frame),rotr90(glyph),5,4)
    mem=E.RebindMemory()
    receipt!(mem,frame,command,shifted)
    @test isempty(observe(mem,shifted,command).rigid)
end

end
