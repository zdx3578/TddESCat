module AlignmentEffectTests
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
    issued=filter(t->t.kind==:alignment && t.status==:issued,trace)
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

# Two different interaction spans, shapes and role counts. The intervening
# members are deliberately unchanged on the initial selection.
function fixture(n,count,palette)
    empty,solid,stroke,mark=UInt8.(palette)
    pitch=n+5
    left,top=4,6
    h,w=2top+n+2,left*2+(count-1)*pitch+n+2
    main=(left+1,top+1)
    other=(left+1+(count-1)*pitch,top+1)
    function render(kind;swap=false,mirror=false,dx=0)
        grid=fill(empty,h,w+dx)
        for k in 1:count, x in 0:n-1, y in 0:n-1
            point=left+1+dx+(k-1)*pitch+x
            value=kind==:shifted ? (k==count ? solid : empty) :
                k<count ? solid : kind==:active && (x in (0,n-1) || y in (0,n-1)) ? mark : empty
            grid[top+2+y,point+1]=value
        end
        if kind==:active
            for x in -1:n, y in -1:n
                x in (-1,n) || y in (-1,n) || continue
                grid[top+2+y,left+2+dx+x]=stroke
            end
        end
        mirror && (grid=reverse(grid;dims=2))
        swap && (grid=permutedims(grid))
        location(p)=let x=mirror ? w-1-p[1] : p[1]+dx, y=p[2]
            swap ? (6,y,x) : (6,x,y)
        end
        (;grid,source=location(main),destination=location(other))
    end
    render
end

@testset "从分离作用及不变上下文学习点击范围和变换" begin
    for (n,m,palette) in ((3,3,(10,2,1,7)),(4,4,(11,5,3,9)))
        render=fixture(n,m,palette)
        memory=E.RebindMemory()
        a,b,c=render(:base),render(:active),render(:shifted)
        @test isempty(readout(memory,a.grid,a.source).issued)
        observe!(memory,a.grid,a.source,b.grid)
        observe!(memory,b.grid,b.source,b.grid)
        observe!(memory,b.grid,b.destination,c.grid)
        # The former terminal control changed pigment. It cannot inherit
        # an earlier idle click by coincidence of location alone.
        @test length(memory.alignments)==2
        accidental=Ref(false)
        E.alignment_matches(last(memory.alignments),c.grid,c.destination,true) do patch,dx,dy
            accidental[]=true
        end
        @test !accidental[]
        calls=Ref(0)
        function equalize(pairs)
            calls[]+=length(pairs)
            E.local_equalizer(pairs)
        end
        index=findfirst(a.grid .!= b.grid)
        conflict=(index[2]-1,index[1]-1)
        taken=(;writes=Dict(conflict=>a.grid[index]),equalize)
        trace=NamedTuple[]
        held=E.RebindWrite[]
        E.alignment_predict!(taken,memory,a.grid,a.source,trace,held,(),Dict{Int,Int}())
        @test calls[]==1 && only(trace).status==:conflict && isempty(held)
        @test taken.writes==Dict(conflict=>a.grid[index])
        for mirror in (false,true), swap in (false,true)
            first=render(:base;mirror,swap,dx=2)
            second=render(:active;mirror,swap,dx=2)
            third=render(:shifted;mirror,swap,dx=2)
            E.rebind_break!(memory)
            hit=readout(memory,first.grid,first.source)
            @test length(hit.issued)==1 && hit.out==second.grid
            @test "1" in only(hit.issued).support
            @test readout(memory,second.grid,second.destination).out==third.grid
            x,y=second.source[2:3]
            idle=readout(memory,second.grid,second.source;requested=[(x,y,Int(second.grid[y+1,x+1]),0)])
            @test only(only(idle.issued).held)==(0,x,y,palette[2],palette[2])
            @test "2" in only(idle.issued).support
            partial=copy(first.grid)
            x,y=first.destination[2:3]
            partial[y+1,x+1]=palette[2]
            @test isempty(readout(memory,partial,first.source).issued)
            key=x*size(first.grid,1)+y+1
            @test isempty(readout(memory,first.grid,first.source;clock=Dict(key=>0)).issued)
        end
        observe!(memory,a.grid,a.source,a.grid)
        rejected=readout(memory,a.grid,a.source)
        @test isempty(rejected.issued)
        @test any(t->t.kind==:alignment && "4" in t.counterexamples,rejected.trace)
        @test E.rebind_withdraw!(memory,"4")
        @test readout(memory,a.grid,a.source).out==b.grid
        @test E.rebind_withdraw!(memory,"1")
        @test isempty(readout(memory,a.grid,a.source).issued)
    end
end
end
