using Test,TddESCat

@testset "先看本关的实发边，缺项才回读上一关公开过渡帧" begin
    T=TddESCat
    function grid(a,b;strip=true)
        m=zeros(UInt8,10,16)
        m[3:4,3:4].=a
        m[3:4,7:8].=b
        m[3:4,11:12].=1
        strip && (m[1:3,15]=UInt8[4,1,3])
        return m
    end
    left=(game_id="test",guid="one",levels_completed=1,frames=[grid(3,3)])
    right=(;left...,levels_completed=2,frames=[grid(4,3),grid(1,1)])
    event=Dict("action"=>T.click_action((2,2)),"event_id"=>"a","before_ref"=>"p")
    edge=(;kind="recolor",box=(2,2,2,2,3),color=4,sources=["l","r"])
    contract=(status="forecast",command=(6,2,2),before="p",parts=[edge])
    old=T.advancing_repaint(event,left,right,contract)
    @test old.advance=="a" && old.color==4 && old.sources==["l","r"]
    @test old==T.advancing_repaint(event,left,right,T.parse_json(T.JSON.json(contract)))
    @test isnothing(T.advancing_repaint(event,left,(;right...,guid="two"),contract))
    @test isnothing(T.advancing_repaint(event,left,(;right...,frames=[grid(4,4),grid(1,1)]),contract))
    @test isnothing(T.advancing_repaint(event,left,right,(;contract...,parts=[(;edge...,precedent=old)])))
    @test isnothing(T.advancing_repaint(event,left,right,(;contract...,parts=[(;edge...,sources=["l","l"])])))
    function record(n,x,a,b)
        sample=(before_id=n==1 ? "a" : "h$(n-1)",event_id="h$n",action=6,before=a,after=b)
        return (;sample,action=T.click_action((x,2)),effects=nothing)
    end
    h=[record(1,2,grid(1,1),grid(3,1)),record(2,6,grid(3,1),grid(3,3))]
    read=String[]
    fetch_old=id->(push!(read,id); old)
    predict(rows,x;previous_repaint=fetch_old)=T.freeze_response_operator(rows,last(rows).sample.event_id,
        last(rows).sample.after,T.click_action((x,2));previous_repaint)
    @test only(predict(h,10).parts).color==3 && isempty(read)
    @test all(p->p.kind!="recolor",predict(h,2;previous_repaint=nothing).parts)
    p=predict(h,2)
    @test read==["a"] && p.status=="forecast"
    @test only(p.parts).precedent.strip==[(14,0,1,1,4),(14,1,1,1,1),(14,2,1,1,3)]
    @test only(p.parts).writes==T.response_edits(grid(3,3),grid(4,3))
    @test only(p.parts).sources==["a"] && p.scope==["h1","h2"]
    unseen=predict(h,2;previous_repaint=_ -> (;old...,color=6))
    @test all(q->q.kind!="recolor",unseen.parts)
    contrary=[h;record(3,6,grid(3,3),grid(3,7))]
    empty!(read)
    @test only(predict(contrary,2).parts).color==7 && isempty(read)
end
