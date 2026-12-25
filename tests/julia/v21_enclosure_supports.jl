module EnclosureSupportTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

function scene(width,height,x,y,palette,marked;notch=false)
    ground,signal,fillcolor=palette
    f=fill(UInt8(ground),height+15,width+21)
    domain=Set((i,j) for i in x:x+width-1 for j in y:y+height-1)
    if notch
        delete!(domain,(x,y))
        delete!(domain,(x+1,y))
        delete!(domain,(x,y+1))
    end
    rim=Set((i,j) for (i,j) in domain if any(p->p ∉ domain,((i-1,j),(i+1,j),(i,j-1),(i,j+1))))
    # Keep the changed support connected around an irregular chamber.
    if notch
        push!(rim,(x+2,y+1),(x+1,y+1),(x+1,y+2))
    end
    for (i,j) in domain
        f[j+1,i+1]=(i,j) in rim ? (marked ? signal : ground) : fillcolor
    end
    f
end

function inspect(mem,frame,c;clock=Dict{Int,Int}())
    trace=NamedTuple[]
    held=A.RebindWrite[]
    A.rebind_predict(mem,frame,c;trace,held,clock)
    filter(r->r.kind==:widget,trace)
end

@testset "由闭合变化支持约束内部不变量和外部读取" begin
    for (w,h) in ((5,7),(8,6)), notch in (true,false), (ground,signal,color) in ((2,5,8),(9,0,1))
        mem=A.RebindMemory()
        cmd=(6,6,6)
        pictured=(x,y,c,mark)->scene(w,h,x,y,(ground,signal,c),mark;notch)
        a,b=pictured(3,3,color,false),pictured(3,3,color,true)
        A.rebind_learn!(mem,a,cmd,(b,);event="left")
        @test length(mem.widget.enclosures)==1
        moved=(6,13,11)
        reverse=(6,10,11)
        cc,dd=pictured(10,8,6,false),pictured(10,8,6,true)
        @test isempty(inspect(mem,dd,moved))
        for c in (moved,reverse)
            issued=only(inspect(mem,cc,c))
            @test issued.status==:issued && issued.support==["left"]
            @test Set(issued.edits)==Set((0,e...) for e in A.edits(cc,dd))
            @test !isempty(issued.held)
            _,x,y,_,_=first(issued.edits)
            @test isempty(inspect(mem,cc,c;clock=Dict(x*size(cc,1)+y+1=>signal)))
        end
        altered=copy(cc)
        altered[12,10]=10
        @test isempty(inspect(mem,altered,moved))
        altered=copy(cc)
        altered[12,14]=10
        @test isempty(inspect(mem,altered,moved))
        A.rebind_learn!(mem,b,cmd,(a,);event="reverse")
        @test Set(only(inspect(mem,dd,reverse)).edits)==Set((0,e...) for e in A.edits(dd,cc))
        A.rebind_learn!(mem,cc,moved,(cc,);event="exception")
        refusal=only(inspect(mem,cc,moved))
        @test refusal.status==:counterexample && refusal.counterexamples==["exception"]
        @test only(inspect(mem,cc,reverse)).status==:issued
        @test only(inspect(mem,a,cmd)).status==:issued
        @test A.rebind_withdraw!(mem,"exception")
        @test only(inspect(mem,cc,moved)).status==:issued
        @test A.rebind_withdraw!(mem,"left")
        @test isempty(inspect(mem,cc,moved))
        @test only(inspect(mem,dd,moved)).status==:issued
    end
end
end
