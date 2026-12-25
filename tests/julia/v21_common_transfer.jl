module CommonTransferTests
using Test, TddESCat
const E=TddESCat.AdjacentEffects

function fixture(scale,swapped,palette;irregular=true)
    n=length(palette)
    step=scale+2
    left=6
    right=left+(n-1)*step+scale-1
    levels=(4,7+scale)
    height=last(levels)+scale+5
    width=right+7
    bind(x,y)=swapped ? (y,x) : (x,y)
    trigger=[(0,1),(1,0),(1,1),(1,2)]
    function key(row,reverse=false;hole=false)
        x,y=bind(reverse ? right+4 : left-4,levels[row]+(hole ? 0 : 1))
        (6,x,y)
    end
    site(i,j)=bind(left+(j-1)*step,levels[i])
    function image(a,b=0;count=0)
        board=fill(UInt8(0),height,width)
        for (i,y) in pairs(levels)
            for (dx,dy) in trigger
                board[y+dy+1,left-4+dx+1]=12
                board[y+dy+1,right+4-dx+1]=13
            end
            for j in 1:n, dx in 0:scale-1, dy in 0:scale-1
                irregular && dx+dy==2scale-2 && continue
                row=i==1 ? a : b
                board[y+dy+1,left+(j-1)*step+dx+1]=palette[mod1(j-row,n)]
            end
        end
        board[1,1:count].=14
        swapped ? permutedims(board) : board
    end
    (;key,image,site)
end

function observe!(history,before,command,after)
    n=length(history.events)
    event=E.concrete(string(n+1),string(n),command,before,(after,))
    E.index_change!(history,event,before;menu=[6])
    after
end

function check(history,frame,command,expected;mode,body=E.Edit[])
    calls=Ref(0)
    function equalize(pairs)
        calls[]+=length(pairs)
        E.local_equalizer(pairs)
    end
    next,proof=E.common_transfer(history,frame,command,body;equalize)
    @test next==E.edits(frame,expected)
    @test proof.mode==mode && proof.command==command
    @test issubset(proof.sources,proof.reads) && !isempty(proof.sources)
    @test issubset(proof.witnesses,proof.reads) && length(proof.witnesses)==length(proof.held)
    @test proof.prior==body && length(proof.anchors)==length(proof.held)
    for (label,p,(_,x,y,v,_)) in zip(proof.witnesses,proof.anchors,proof.held)
        e=history.events[parse(Int,label)]
        @test E.pixel(e.frame,p)==v && all(r->r[1:2]!=p,e.change.endpoint)
    end
    @test Set(proof.reads)==Set(e.change.event for e in history.events)
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],proof.held)
    @test Set(proof.reconciliation.opposed)==setdiff(Set(body),Set(next))
    @test calls[]==proof.reconciliation.overlap
    @test Set(r.edit for r in proof.removals)==Set(proof.reconciliation.opposed)
    @test !isempty(proof.groups) ? isperm(proof.move) : mode==:inactive
    proof
end

@testset "几何支撑和多次公开干预共同补齐未显色的同形成员" begin
    for (s,swapped,palette) in ((2,false,[6,6,6,6,5,2,9]),(3,true,[2,2,2,2,9,4,3,5]))
        (;key,image,site)=fixture(s,swapped,palette)
        history=E.CommonHistory()
        start=image(0)
        second=observe!(history,start,key(1;hole=true),image(1;count=1))
        @test isnothing(last(E.common_transfer(history,second,key(1),E.Edit[])))
        current=observe!(history,second,key(1),image(2;count=2))
        target=image(3;count=3)
        x,y=site(1,5)
        incoming=E.Edit[(x,y,Int(current[y+1,x+1]),8)]
        proof=check(history,current,key(1),target;mode=:direct,body=incoming)
        @test length(proof.rule.members)<length(proof.groups)==length(palette)
        @test only(proof.removals).reason==:different_source
        @test proof.side==:advance
        @test length(proof.held)==1 && proof.series.counts==[1,1]
        state=E.GeneratedEffects()
        resolved,programs=E.generated_endpoint(state,current,key(1),incoming;history)
        @test resolved==E.edits(current,target)
        @test programs.transfer.sources==proof.sources
        @test isnothing(last(E.common_transfer(history,target,key(1),incoming)))
        @test isnothing(last(E.common_transfer(history,current,(6,-1,-1),incoming)))
        memory=E.Memory()
        memory.history=history
        E.boundary!(memory)
        @test isempty(memory.history.events)
    end
end

@testset "位置重绑和逆作用必须有各自的见证" begin
    for swapped in (false,true)
        (;key,image,site)=fixture(2,swapped,[5,6,2,4,1];irregular=false)
        history=E.CommonHistory()
        current=image(0)
        for i in 1:3
            current=observe!(history,current,key(1),image(i))
        end
        check(history,current,key(2),image(3,1);mode=:translated)
        @test isnothing(last(E.common_transfer(history,current,key(1,true),E.Edit[])))
        for i in 1:3
            current=observe!(history,current,key(2),image(3,i))
        end
        current=observe!(history,current,key(1,true),image(2,3))
        check(history,current,key(1,true),image(1,3);mode=:reverse)
        paired=check(history,current,key(2,true),image(2,2);mode=:paired_reverse)
        @test "7" in paired.sources
        x,y=site(1,2)
        idle=(6,x,y)
        observe!(history,current,idle,current)
        prior=E.Edit[(x,y,Int(current[y+1,x+1]),7)]
        check(history,current,idle,current;mode=:inactive,body=prior)
        observe!(history,current,key(1),current)
        @test isnothing(last(E.common_transfer(history,current,key(1),E.Edit[])))
        retained=E.CommonHistory()
        for row in history.events[1:6]
            E.index_change!(retained,row.change,row.frame;menu=row.menu)
        end
        @test isnothing(last(E.common_transfer(retained,image(3,3),key(2,true),E.Edit[])))
    end
end
end
