module SeamSupportTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

function fixture(w,h,x,y,colors,edges;corner=false)
    ground,core,mark,target=colors
    f=fill(UInt8(ground),h+15,w+18)
    for i in 0:w-1, j in 0:h-1
        f[y+j+1,x+i+1]=(i in (0,w-1) && j in (0,h-1)) ? mark : core
    end
    :up in edges && (f[y-1,x+1:x+w].=target)
    :right in edges && (f[y+1:y+h,x+w+2].=target)
    if :up in edges && :right in edges
        f[y-1,x+w+2]=target
        if corner
            f[y-1,x+w+1]=target
            f[y,x+w+2]=target
        end
    end
    after=copy(f)
    after[y+1:y+h,x+1:x+w].=target
    :up in edges && (after[y,x+1:x+w].=target)
    :right in edges && (after[y+1:y+h,x+w+1].=target)
    corner && (after[y,x+w+1]=target)
    command=(6,x+1,y+1)
    (;f,command,after)
end

function forecast(mem,t)
    trace=NamedTuple[]
    held=A.RebindWrite[]
    writes=A.rebind_predict(mem,t.f,t.command;trace,held)
    @test all(r->issubset(r.support,r.reads) && issubset(r.counterexamples,r.reads),trace)
    result=copy(t.f)
    for (_,x,y,a,b) in writes
        @test result[y+1,x+1]==a
        result[y+1,x+1]=b
    end
    (;trace,result,held)
end

@testset "共同填色的内部成员和外缘响应分别维护" begin
    for (w,h) in ((5,4),(4,7)), colors in ((3,4,8,1),(5,9,0,15))
        mem=A.RebindMemory()
        left=fixture(w,h,3,5,colors,())
        plain=fixture(w,h,8,7,colors,())
        top=fixture(w,h,8,7,colors,(:up,))
        right=fixture(w,h,6,8,colors,(:right,))
        near=fixture(w,h,6,8,colors,(:right,:up))
        far=fixture(w,h,6,8,colors,(:right,:up);corner=true)
        A.rebind_learn!(mem,left.f,left.command,(left.after,);event="interior")
        @test length(mem.widget.seams)==1
        @test forecast(mem,plain).result==plain.after
        @test forecast(mem,top).result!=top.after
        A.rebind_learn!(mem,top.f,top.command,(top.after,);event="edge")
        for t in (right,near,far)
            @test forecast(mem,t).result==t.after
        end
        # A conflicting edge does not erase evidence about the interior.
        opposed=copy(right.after)
        opposed[9,6+w+1]=colors[1]
        A.rebind_learn!(mem,right.f,right.command,(opposed,);event="partial")
        @test forecast(mem,right).result!=right.after
        @test forecast(mem,plain).result==plain.after
        @test A.rebind_withdraw!(mem,"partial")
        @test forecast(mem,right).result==right.after
        A.rebind_learn!(mem,plain.f,plain.command,(plain.f,);event="refute")
        @test any(t->t.kind==:widget && t.status==:counterexample &&
            t.counterexamples==["refute"],forecast(mem,right).trace)
        @test A.rebind_withdraw!(mem,"refute")
        @test forecast(mem,near).result==near.after
        @test A.rebind_withdraw!(mem,"edge")
        @test forecast(mem,right).result!=right.after
    end
end
end
