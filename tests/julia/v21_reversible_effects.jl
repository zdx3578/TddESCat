using Test,TddESCat

@testset "不规则往返改写与独立条带，逐命令检查适用前态" begin
    T=TddESCat
    function board(color;extra=0,n=0)
        local f=zeros(UInt8,9,14)
        f[3,4]=f[4,4]=f[4,5]=color
        f[1,1]=extra
        n>0 && (f[end,1:n].=5)
        return f
    end
    function trial(i,id,a,b)
        sample=(;event_id="e$i",before_id="e$(i-1)",action=id,before=a,after=b)
        return (;sample,action=Dict("id"=>id),effects=nothing)
    end
    a=board(3)
    b=board(7)
    f=board(3;extra=1)
    history=[trial(1,3,a,b),trial(2,4,b,a),trial(3,1,a,f)]
    predict(rows=history,cmd=3;kw...)=T.freeze_response_operator(rows,last(rows).sample.event_id,
        last(rows).sample.after,Dict("id"=>cmd);kw...)
    plan=predict()
    @test plan.status=="forecast" && plan.scope==["e1","e2"]
    part=only(plan.parts)
    @test part.kind=="reversible" && part.writes==T.response_edits(a,b)
    @test part.opposite==(4,-1,-1) && part.source=="e1" && part.undo=="e2"
    @test predict(;reversible=false).status=="unbound"
    @test predict(history[2:end]).status=="unseen"
    reverse_plan=predict([history;trial(4,3,f,board(7;extra=1))],4)
    @test only(reverse_plan.parts).writes==T.response_edits(b,a)
    @test reverse_plan.scope==["e1","e2","e4"]
    inactive(rows)=!any(p->p.kind=="reversible",predict(rows).parts)
    @test inactive([history;trial(4,3,f,f)])
    @test inactive([history[1:2];trial(3,4,a,f)])
    @test inactive([history;trial(4,3,f,board(9;extra=1));trial(5,2,board(9;extra=1),a)])
    @test inactive([history;trial(4,1,f,board(8))])
    @test inactive([history[1],trial(2,3,b,a)])
    @test inactive([history[1],trial(2,4,b,f)])
    @test inactive([history;trial(4,7,f,f)])
    frames=[board(i==2 ? 7 : 3;n=14-i) for i in 1:3]
    tick=[trial(1,3,frames[1],frames[2]),trial(2,4,frames[2],frames[3])]
    rows=T.response_timeline(tick,1:2,IdDict())
    apply(parts)=T.reversible_response!(parts,rows,last(frames),(3,-1,-1))
    @test isnothing(apply(NamedTuple[]))
    @test isnothing(apply(NamedTuple[(;kind="translation")]))
    @test isnothing(apply(NamedTuple[(;kind="clock",box=(0,8,11,1,5),edge=1)]))
    parts=NamedTuple[(;kind="clock",box=(0,8,11,1,5),edge=2)]
    @test apply(parts)==["e1","e2"] && last(parts).writes==part.writes
end
