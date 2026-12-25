module ReboundEffectTests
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
    issued=filter(t->t.kind==:rigid && t.status==:issued,trace)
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


function stencil(shape,x,y,n)
    grid=zeros(UInt8,18,22)
    grid[y+1:y+size(shape,1),x+1:x+size(shape,2)].=shape
    repeat(grid;inner=(n,n))
end

@testset "断点后先验明当前形状和位移，保留算子及撤证来源" begin
    for n in (1,2,3)
        mem=E.RebindMemory()
        right,left,turn=[(i,-1,-1) for i in (3,1,4)]
        shape=UInt8[7 7 9 7;7 0 0 0]
        image=(x,y,t=0)->stencil(rotr90(shape,t),x,y,n)
        frame=observe!(mem,image(2,3),right,image(3,3))
        frame=observe!(mem,frame,left,image(2,3))
        frame=observe!(mem,frame,turn,image(2,3,1))
        pivot=last(mem.records).event
        frame=observe!(mem,frame,right,image(3,3,1))
        @test readout(mem,frame,turn).out==image(3,3,2)
        E.rebind_break!(mem)
        @test isnothing(mem.layer)
        @test length(mem.catalog)==1
        @test isempty(readout(mem,frame,turn).issued)
        @test isempty(readout(mem,image(9,6),turn).issued)
        mismatch=deepcopy(mem)
        other=replace(shape,UInt8(9)=>UInt8(6))
        result=observe!(mismatch,stencil(other,9,6,n),right,stencil(other,10,6,n))
        @test isempty(readout(mismatch,result,turn).issued)
        mismatch=deepcopy(mem)
        result=observe!(mismatch,image(9,6),right,image(11,6))
        @test isempty(readout(mismatch,result,turn).issued)
        frame=observe!(mem,image(9,6),right,image(10,6))
        rebound=readout(mem,frame,turn)
        @test rebound.out==image(10,6,1)
        @test pivot in only(rebound.issued).support
        @test readout(mem,frame,left).out==image(9,6)
        blind=deepcopy(mem)
        @test E.rebind_withdraw!(blind,pivot)
        @test isempty(readout(blind,frame,turn).issued)
        frame=observe!(mem,frame,turn,frame)
        bad=last(mem.records).event
        disputed=readout(mem,frame,turn)
        @test isempty(disputed.issued)
        @test any(t->t.kind==:rigid && bad in t.counterexamples,disputed.trace)
        @test readout(mem,frame,left).out==image(9,6)
        E.rebind_break!(mem)
        frame=observe!(mem,image(5,3),right,image(6,3))
        @test isempty(readout(mem,frame,turn).issued)
        @test E.rebind_withdraw!(mem,bad)
        @test readout(mem,frame,turn).out==image(6,3,1)
    end
end

function pair(n,x,active)
    a=UInt8(active==1 ? 11 : 12)
    b=UInt8(active==2 ? 11 : 4)
    left=UInt8[a a 9; a 8 a; a a a]
    right=UInt8[b b b 9; b 8 b b]
    max.(stencil(left,x,4,n),stencil(right,12,7,n))
end

@testset "保留的点击成员与被选角色共同决定新对象的着色" begin
    for n in (1,2,4)
        mem=E.RebindMemory()
        right=(3,-1,-1)
        left_cue=(6,5n,4n)
        right_cue=(6,15n,7n)
        unknown=(6,13n,8n)
        frame=observe!(mem,pair(n,2,1),right,pair(n,3,1))
        @test isempty(readout(mem,frame,right_cue).issued)
        frame=observe!(mem,frame,left_cue,pair(n,3,0))
        @test isempty(readout(mem,frame,unknown).issued)
        @test readout(mem,frame,right_cue).out==pair(n,3,2)
        ref=only(readout(mem,frame,right_cue).issued)
        (_,x,y,a,_)=first(ref.edits)
        forced=Dict((x,y)=>UInt8(a))
        binding=(;writes=copy(forced),equalize=E.local_equalizer)
        trace=NamedTuple[]
        holds=E.RebindWrite[]
        E.rebind_layer!(binding,mem,frame,right_cue,trace,holds,(),Dict{Int,Int}())
        @test only(trace).status==:conflict && binding.writes==forced && isempty(holds)
        trigger=last(mem.records).event
        blind=deepcopy(mem)
        @test E.rebind_withdraw!(blind,trigger)
        @test isempty(readout(blind,frame,right_cue).issued)
        frame=observe!(mem,frame,right_cue,pair(n,3,2))
        frame=observe!(mem,frame,right_cue,pair(n,3,0))
        @test readout(mem,frame,left_cue).out==pair(n,3,1)
    end
end
end
