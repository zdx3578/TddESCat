using Test,TddESCat

@testset "移动、遮挡、负例、未见命令和回执边界" begin
    T=TddESCat
    function sample(i,f,id=1;level=0)
        action=Dict("id"=>id)
        obs=T.PublicObservation("example","same",[f],"NOT_FINISHED",level,2,action,[1,2,6,7],false)
        event=Dict("event_id"=>"x$i","before_ref"=>i==0 ? nothing : "x$(i-1)","action"=>action,
            "completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(f)),"sequence"=>i+1)
        return (;event,observation=obs)
    end
    scene=zeros(UInt8,7,13)
    scene[3,6]=5
    frame(x)=begin
        f=copy(scene)
        f[3:4,x:x+1].=8
        f
    end
    rows=NamedTuple[]
    function feed!(a,b)
        s=(;event_id=b.event["event_id"],before_id=a.event["event_id"],action=b.event["action"]["id"],
            before=last(a.observation.frames),after=last(b.observation.frames))
        push!(rows,(sample=s,action=b.event["action"],effects=(pattern=T.receipt_pattern(a,b),)))
    end
    index=IdDict()
    predict(a,id=1)=T.freeze_response_operator(rows,a.event["event_id"],last(a.observation.frames),Dict("id"=>id);index)
    settle(p,a,b)=T.settle_response_operator(p,a,b,T.receipt_pattern(a,b))
    a,b,c,d=sample.(0:3,frame.([2,4,6,8]))
    @test predict(a).status=="unseen"
    feed!(a,b)
    p=predict(b)
    @test p.status=="forecast" && p.sources==["x1"]
    @test only(p.parts).kind=="translation"
    @test settle(p,b,c).score==(predicted=8,correct=8,extra=0,missed=0)
    @test settle(p,b,sample(2,frame(6);level=1)).status=="boundary"
    @test_throws ErrorException settle(p,b,sample(2,frame(6),2))
    @test_throws ErrorException settle(p,c,d)
    @test predict(b,2).status=="unseen"
    @test predict(b,7).status=="isolated"
    feed!(b,c)
    forecast=predict(c)
    @test only(forecast.parts).underlay=="x2"
    @test (5,2,8,5) in only(forecast.parts).writes
    @test settle(forecast,c,d).status=="supported"
    @test settle(forecast,c,sample(3,frame(6))).status=="refuted"
    wrong=frame(8)
    wrong[1,1]=9
    bad=settle(forecast,c,sample(3,wrong))
    @test bad.status=="refuted" && bad.score.missed==1 && only(bad.parts).status=="supported"
    # Repeated evidence never changes an equal prior into a unique mover.
    blocked=sample(3,frame(6))
    feed!(c,blocked)
    @test predict(blocked).status=="partial"
    @test only(predict(blocked).parts).stopped==["x3"]
    @test isempty(predict(sample(4,frame(6))).sources)
    feed!(blocked,sample(4,frame(6),7))
    @test isempty(predict(sample(4,frame(6))).sources)
    empty!(rows)
    feed!(a,sample(1,frame(2)))
    @test only(predict(sample(1,frame(2))).parts).kind=="same_image"
    @test settle(predict(sample(1,frame(2))),sample(1,frame(2)),sample(2,frame(2))).status=="supported"
    empty!(rows)
    feed!(a,sample(1,frame(4);level=1))
    @test isempty(predict(sample(1,frame(4);level=1)).sources)
    @test length(index)<10
end

@testset "环形槽的两种顺序分别冻结，外推分歧不能平均" begin
    T=TddESCat
    ring=[(0,0),(0,2),(2,2),(2,0)]
    function board(colors)
        frame=zeros(UInt8,3,3)
        for ((x,y),c) in zip(ring,colors)
            frame[y+1,x+1]=c
        end
        return frame
    end
    f=board(1:4)
    g=board([2,1,4,3])
    row=(;before=f,after=g,event_id="u1")
    m=T.fit_slot_direction([row],ring,1,g)
    @test m.status=="order_conflict" && m.result.result!=m.paired.result.result
    @test T.fit_slot_direction([row],ring,1,f).status=="fitted"
    @test only(T.response_cycles(T.response_rectangles(f),T.response_rectangles(g))).ring==ring
    @test T.read_slot_dictionary(Dict((1,nothing)=>4),[1],i->error("unpaid"))==(result=[4],secondary=Int[])
    @test isnothing(T.slot_dictionary(T.observe_reads([1,1],[2,3],i->4)))
    @test isnothing(T.read_slot_dictionary(Dict((1,2)=>4),[1],i->3))
end

@testset "相交平移只重写出入的像素，整块目标必须保留" begin
    T=TddESCat
    role=(5,3,8)
    box=(3,2,role...)
    @test T.response_vacated(box,(1,0))==(3,2,1,3)
    @test T.response_vacated(box,(-2,0))==(6,2,2,3)
    @test T.response_vacated(box,(0,2))==(3,2,5,2)
    @test T.response_vacated(box,(0,-1))==(3,4,5,1)
    @test isnothing(T.response_vacated(box,(0,0)))
    @test isnothing(T.response_vacated(box,(1,-1)))
    @test T.response_vacated(box,(5,1))==box[1:4]
    action=Dict("id"=>3)
    function entry(i,x,y)
        f=zeros(UInt8,13,17)
        f[y+1:y+3,x+1:x+5].=8
        observation=T.PublicObservation("eg","t",[f],"NOT_FINISHED",0,2,action,[3,4],false)
        event=Dict("event_id"=>"s$i","before_ref"=>i==0 ? nothing : "s$(i-1)","action"=>action,
            "completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(f)),"sequence"=>i+1)
        return (;event,observation)
    end
    for (dx,dy) in ((1,0),(-2,0),(0,-1),(0,2))
        a,b,c=[entry(i,6+i*dx,5+i*dy) for i in 0:2]
        before,after=only(a.observation.frames),only(b.observation.frames)
        sample=(;event_id="s1",before_id="s0",action=3,before,after)
        rows=[(;sample,action,effects=(pattern=T.receipt_pattern(a,b),))]
        p=T.freeze_response_operator(rows,"s1",after,action)
        m=only(p.parts)
        @test p.status=="forecast" && m.kind=="translation" && m.shift==(dx,dy)
        @test length(m.writes)==2*(3*abs(dx)+5*abs(dy))
        @test Set(m.writes)==Set(T.response_edits(after,only(c.observation.frames)))
        @test T.settle_response_operator(p,b,c,T.receipt_pattern(b,c)).status=="supported"
        # Damage an overlap pixel which the motion did not explicitly write.
        only(c.observation.frames)[6+max(dy,2dy),7+max(dx,2dx)]=1
        wrong=T.settle_response_operator(p,b,c,T.receipt_pattern(b,c))
        @test wrong.status=="refuted" && wrong.score.missed==1
        @test only(wrong.parts).status=="refuted"
    end
end

@testset "十槽读序能改变试算顺序，不能扩大原来的可作答域" begin
    T=TddESCat
    ring=[(0,0),(2,0),(4,0),(6,0),(6,2),(6,4),(4,4),(2,4),(0,4),(0,2)]
    function board(colors)
        frame=zeros(UInt8,5,7)
        for ((x,y),c) in zip(ring,colors)
            frame[y+1,x+1]=c
        end
        frame
    end
    before=board([1,1,1,2,2,3,3,3,4,4])
    after=board([1,1,2,2,1,1,1,2,2,1])
    current=board([1,1,1,3,2,3,3,3,4,4])
    rows=[(;before,after,event_id="e$i") for i in 1:2]
    old=T.fit_slot_direction(rows,ring,1,current;protect_order=false)
    original=T.fit_slot_direction(rows,ring,1,current;route=false)
    proposed=T.fit_slot_direction(rows,ring,1,current)
    @test old.swap && old.status=="fitted"
    @test proposed.swap && proposed.status==original.status=="new_input"
    @test proposed.order_check.kind=="alternative_only"
    @test proposed.result===nothing && proposed.reads==original.reads
    @test proposed.paired==original.paired && proposed.paired.result.result==old.result.result
    @test proposed.paid==original.paired_paid==Int[]
    @test proposed.paired_paid==original.paid==collect(1:10)
    @test proposed.order_check.primary_lookup==(;first=20,second=0)
    @test proposed.order_check.paired_lookup==(;first=3,second=3)
    @test T.fit_slot_direction(rows,ring,1,before).order_check.kind=="same"
    rows[end]=merge(last(rows),(;after=board([1,1,1,2,2,1,1,1,2,2])))
    cost=T.fit_slot_direction(rows,ring,1,before)
    @test cost.swap && length(cost.paid)==10 && isempty(cost.paired_paid)
    @test cost.status=="history_conflict" && cost.order_check.kind=="neither"
end
