module ForegroundEffectTests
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
    issued=filter(t->t.kind==:foreground && t.status==:issued,trace)
    out=copy(frame)
    for row in issued, (_,x,y,a,b) in row.edits
        @assert out[y+1,x+1]==a && a!=b
        out[y+1,x+1]=b
    end
    (;issued,out,trace,writes)
end

function observe!(mem,before,command,after)
    E.rebind_learn!(mem,before,command,(after,))
    after
end

const move=(2,-1,-1)
const turn=(4,-1,-1)

function fixture(n,swapped,palette;equal=false,detached=false)
    back,a,b,c=UInt8.(palette)
    patch=UInt8[a a b; a a a; a a a]
    scaled(grid)=repeat(swapped ? permutedims(grid) : grid;inner=(n,n))
    function picture(s,r=0;above=false)
        grid=fill(back,15,22)
        grid[5,9]=equal ? b : c
        detached && (grid[11,16]=c)
        grid[5:7,4+s:6+s].=rotr90(patch,r)
        above && (grid[5,9]=c)
        scaled(grid)
    end
    function separate(s)
        grid=fill(back,15,22)
        grid[11,8+s]=c
        grid[11,7]=s==0 ? a : b
        scaled(grid)
    end
    (;picture,separate,scaled)
end

function learn!(mem,p)
    frame=observe!(mem,p(0,-1),move,p(1,-1))
    frame=observe!(mem,frame,turn,p(1))
    observe!(mem,frame,move,p(2))
end

@testset "独立转向和平移允许对不同底色的首次叠盖提出可撤销假设" begin
    for (n,swapped,palette) in ((1,false,(15,2,9,4)),(3,true,(6,5,14,3)))
        (;picture)=fixture(n,swapped,palette)
        mem=E.RebindMemory()
        frame=learn!(mem,picture)
        proposal=readout(mem,frame,move)
        @test length(proposal.issued)==1
        @test length(only(proposal.issued).edits)==n^2
        @test all(only(proposal.issued).edits) do (_,x,y,a,b)
            a==palette[4] && b==picture(3)[y+1,x+1]==palette[3]
        end
        @test "2" in only(proposal.issued).support
        mask=Dict(x*size(frame,1)+y+1=>a for (_,x,y,a,_) in only(proposal.issued).edits)
        @test isempty(readout(mem,frame,move;clock=mask).issued)
        _,x,y,a,b=first(only(proposal.issued).edits)
        binding=(;writes=Dict((x,y)=>UInt8(a)),equalize=E.local_equalizer)
        audit=NamedTuple[]
        E.rebind_layer!(binding,mem,frame,move,audit,E.RebindWrite[],(),Dict{Int,Int}())
        @test any(t->t.kind==:foreground && t.status==:conflict,audit)
        @test all(e->get(binding.writes,e[2:3],e[4])==e[4],only(proposal.issued).edits)
        # An opposite priority observed on contact changes the known
        # surface. The first-contact hypothesis must then stay silent.
        opposite=deepcopy(mem)
        prior=observe!(opposite,frame,move,picture(3;above=true))
        @test get(opposite.layer.preferred,(0,1),nothing)==0
        @test isempty(readout(opposite,prior,move).issued)
        dormant=deepcopy(mem)
        E.rebind_break!(dormant)
        @test isempty(readout(dormant,frame,move).issued)
        @test E.rebind_withdraw!(mem,"2")
        @test isempty(readout(mem,frame,move).issued)
        p=fixture(n,swapped,palette;equal=true).picture
        other=E.RebindMemory()
        frame=learn!(other,p)
        @test isempty(readout(other,frame,move).issued)
    end
end

@testset "重复观察与主体分离的同形区域，否决冲突的整组位移" begin
    for (n,swapped,palette) in ((1,false,(15,2,9,4)),(2,true,(6,5,14,3)))
        (;picture,separate)=fixture(n,swapped,palette;detached=true)
        mem=E.RebindMemory()
        for _ in 1:2
            observe!(mem,separate(0),move,separate(1))
            E.rebind_break!(mem)
        end
        frame=learn!(mem,picture)
        frame=observe!(mem,frame,move,picture(3))
        result=readout(mem,frame,move)
        @test length(result.issued)==1
        group=only(result.issued)
        @test isempty(group.edits) && length(group.held)==2n^2
        @test "1" in group.support && "2" in group.support
        @test all(group.held) do (_,x,y,a,b)
            frame[y+1,x+1]==a==b==picture(4)[y+1,x+1]
        end
        @test any(t->t.status==:conflict && t.kind==:motion && t.members==group.members,
            result.trace)
        ignore=Dict(x*size(frame,1)+y+1=>a for (_,x,y,a,_) in group.held)
        @test isempty(readout(mem,frame,move;clock=ignore).issued)
        @test E.rebind_withdraw!(mem,"1")
        @test E.rebind_withdraw!(mem,"2")
        @test isempty(readout(mem,frame,move).issued)
    end
end
end
