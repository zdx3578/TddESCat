using Test,TddESCat

@testset "从不同距离的点击恢复被遮挡底图，仅迁移到相容落点" begin
    T=TddESCat
    function frame(x)
        f=fill(UInt8(4),9,24)
        f[5,4:3:22].=8
        f[4:6,x:x+2].=6
        return f
    end
    function record(n,x,y;old=frame(x),new=frame(y))
        sample=(event_id="e$n",before_id="e$(n-1)",action=6,before=old,after=new)
        return (;sample,action=T.click_action((y,4)),effects=nothing)
    end
    function predict(history,x;screen=last(history).sample.after,kwargs...)
        T.freeze_response_operator(history,last(history).sample.event_id,screen,T.click_action((x,4));kwargs...)
    end
    active(p)=any(c->c.kind=="placement",p.parts)
    moves=NamedTuple[record(1,3,6),record(2,6,9),record(3,9,15)]
    @test !active(predict(moves[1:2],12))
    answer=predict(moves,18)
    @test active(answer) && answer.status=="forecast"
    @test answer.scope==["e1","e2","e3"]
    component=only(answer.parts)
    @test component.writes==T.response_edits(frame(15),frame(18))
    @test component.underlay==[4,4,4,4,8,4,4,4,4]
    @test !active(predict(moves,18;placement=false))
    @test !active(predict(moves,19))
    @test !active(predict([moves[1:2];record(3,9,12)],18))
    @test !active(predict(moves[2:end],18))
    obstacle=frame(15)
    obstacle[6,18]=0
    @test !active(predict(moves,18;screen=obstacle))
    damaged=frame(15)
    damaged[3,2]=7
    @test !active(predict([moves[1:2];record(3,9,15;new=damaged)],18))
    @test !active(predict([moves;record(4,15,12;new=frame(15))],18))
    @test !active(predict([moves;record(4,15,12;new=frame(9))],18))
    # When rectangles overlap, the common region must still be occupied.
    function overlapping(x)
        f=zeros(UInt8,9,24)
        f[5,4:2:22].=2
        f[4:6,x:x+2].=9
        return f
    end
    h=[record(i,x,y;old=overlapping(x),new=overlapping(y)) for
        (i,(x,y)) in enumerate(((3,5),(5,7),(7,11)))]
    shifted=predict(h,13)
    @test only(shifted.parts).writes==T.response_edits(overlapping(11),overlapping(13))
    @test only(shifted.parts).destination==(12,3,3,3,9)
end
