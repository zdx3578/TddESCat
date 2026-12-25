module OcclusionEffectTests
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
    issued=filter(t->t.kind==:occlusion && t.status==:issued,trace)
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


function fixture(n,thickness,swapped)
    foreground,band,substrate=swapped ? (2,5,1) : (12,7,0)
    function render(x,y,side;damaged=false)
        frame=fill(UInt8(substrate),8n,11n)
        for site in (6,8)
            patch=@view frame[5n+1:6n,site*n+1:site*n+n]
            patch.=9
            patch[:,site==6 ? 1 : n].=8
        end
        damaged && (frame[5n+1,8n+1]=10)
        body=@view frame[y*n+1:y*n+n,x*n+1:x*n+n]
        body.=foreground
        side==:up && (body[1,:].=band)
        side==:right && (body[:,end].=band)
        side==:down && (body[end,:].=band)
        side==:left && (body[:,1].=band)
        frame[end-thickness+1:end,:].=4
        swapped ? permutedims(frame) : frame
    end
    (;render,foreground,substrate)
end

@testset "逐成员推导遮挡和边界，离开后验证保留的基底" begin
    for (n,width) in ((3,1),(5,2)), swapped in (false,true)
        (;render,foreground,substrate)=fixture(n,width,swapped)
        right,left,up,down=[(i,-1,-1) for i in (1,3,4,2)]
        mem=E.RebindMemory()
        frame=render(3,5,:down)
        frame=observe!(mem,frame,right,render(4,5,:right))
        frame=observe!(mem,frame,left,render(3,5,:left))
        frame=observe!(mem,frame,up,render(3,4,:up))
        frame=observe!(mem,frame,down,render(3,5,:down))
        frame=observe!(mem,frame,down,render(3,6,:down))
        @test isempty(readout(mem,frame,down).issued)
        frame=observe!(mem,frame,down,render(3,7,:down))
        overlay=mem.facing.overlay
        @test length(overlay.opaque)==11n*width
        visible=findall(==(foreground),frame)
        proposals=[(p[2]-1,p[1]-1,foreground,substrate) for p in visible]
        @test isempty(readout(mem,frame,down;requested=proposals).issued)
        frame=observe!(mem,frame,down,frame)
        blocked=only(readout(mem,frame,down;requested=proposals).issued)
        @test isempty(blocked.edits) && length(blocked.held)==length(visible)
        focus=LinearIndices(frame)[first(visible)]
        guarded=only(readout(mem,frame,down;requested=proposals,clock=Dict(focus=>substrate)).issued)
        @test length(guarded.held)+1==length(visible)
        @test readout(mem,frame,right).out==render(4,7,:right)
        @test isempty(readout(mem,frame,right;clock=Dict(focus=>substrate)).issued)
        pos=first(proposals)[1:2]
        forced=Dict(pos=>UInt8(foreground))
        binding=(;writes=copy(forced),equalize=E.local_equalizer)
        trace=NamedTuple[]
        holds=E.RebindWrite[]
        E.occlusion_predict!(binding,mem.facing,frame,right,trace,holds,(),Dict{Int,Int}())
        @test only(trace).status==:conflict && binding.writes==forced && isempty(holds)
        @test length(only(readout(mem,frame,right).issued).edits)==2n*(n-width)
        frame=observe!(mem,frame,right,render(4,7,:right))
        @test readout(mem,frame,up).out==render(4,6,:up)
        frame=observe!(mem,frame,up,render(4,6,:up))
        @test readout(mem,frame,down).out==render(4,7,:down)
        frame=observe!(mem,frame,up,render(4,5,:up))
        frame=observe!(mem,frame,right,render(5,5,:right))
        @test isempty(readout(mem,frame,right).issued)
        frame=observe!(mem,frame,right,render(6,5,:right))
        @test !isnothing(overlay.active) && isnothing(only(overlay.panels).restored)
        @test readout(mem,frame,right).out==render(7,5,:right)
        frame=observe!(mem,frame,right,render(7,5,:right))
        @test isnothing(overlay.active) && !isnothing(only(overlay.panels).restored)
        @test readout(mem,frame,right).out==render(8,5,:right)
        frame=observe!(mem,frame,right,render(8,5,:right))
        @test readout(mem,frame,right).out==render(9,5,:right)
        @test length(overlay.panels)==1
        frame=observe!(mem,frame,right,render(9,5,:right;damaged=true))
        bad=last(mem.records).event
        frame=observe!(mem,frame,(6,0,0),render(9,5,:right))
        blocked=readout(mem,frame,left)
        @test isempty(blocked.issued)
        @test any(t->t.kind==:occlusion && bad in t.counterexamples,blocked.trace)
        @test E.rebind_withdraw!(mem,bad)
        @test readout(mem,frame,left).out==render(8,5,:left)
        frame=observe!(mem,frame,left,render(8,5,:left))
        @test !isnothing(mem.facing.overlay.active)
        E.rebind_break!(mem)
        @test isnothing(mem.facing.overlay.active)
        @test isempty(readout(mem,frame,left).issued)
        @test isempty(readout(E.RebindMemory(),frame,left).issued)
    end
end
end
