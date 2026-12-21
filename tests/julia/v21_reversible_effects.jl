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

@testset "同一改写命令随独立标记重新绑定，只撤销该处最近的反向作用" begin
    T=TddESCat
    function panel(right,a=1,b=1;duplicate=false)
        f=zeros(UInt8,9,18)
        for start in (duplicate ? (3,12) : (right ? 12 : 3,)), y in (2,8)
            f[y,start:start+4].=4
        end
        for (x,ink) in ((5,a),(14,b))
            f[5,x]=f[6,x]=f[6,x+1]=ink
        end
        return f
    end
    frames=[panel(false),panel(false,2),panel(false),panel(true),panel(true,1,3),
        panel(false,1,3),panel(false,3,3),panel(false,1,3),panel(true,1,3),panel(true)]
    trial(i,id,a,b)=(;sample=(;event_id=string(i),before_id=string(i-1),action=id,before=a,after=b),
        action=Dict("id"=>id),effects=nothing)
    trials=[trial(i,id,frames[i],frames[i+1]) for (i,id) in enumerate([1,2,3,2,4,2,1,3,1])]
    function bind(rows,id;live=last(rows).sample.after,kw...)
        plan=T.freeze_response_operator(rows,last(rows).sample.event_id,live,Dict("id"=>id);kw...)
        return filter(p->hasproperty(p,:binding),plan.parts)
    end
    for (n,id,writer,target) in ((6,1,"6",panel(false,1,3)),(8,1,"4",panel(true)),(9,2,"9",panel(true,1,3)))
        part=only(bind(trials[1:n],id))
        @test part.kind=="reversible" && part.binding.writer==writer
        @test (part.binding.outbound,part.binding.back)==("3","5")
        @test part.writes==T.response_edits(frames[n+1],target)
        @test isempty(bind(trials[1:n],id;reversible=false))
    end
    @test isempty(bind(trials[3:6],1))
    @test isempty(bind(trials[1:6],1;live=panel(false,3,3;duplicate=true)))
    @test isempty(bind(trials[1:6],1;live=panel(false,2,3)))
    @test isempty(bind(trials[1:6],2))
    @test isempty(bind([trials[1:6];trial(7,2,frames[7],panel(false,1,3))],1))
    @test isempty(bind([trials[1:6];trial(7,1,frames[7],panel(false,9,3))],2))
    @test isempty(bind([trials[1:6];trial(7,5,frames[7],panel(false,2,3))],1))
    @test isempty(bind([trials[1:6];trial(7,7,frames[7],frames[7])],1))
end
