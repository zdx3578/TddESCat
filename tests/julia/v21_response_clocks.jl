using Test,TddESCat

@testset "重复节律和累计量化分开核算，零步长是实测值" begin
    T=TddESCat
    @test isnothing(T.predicted_tick(Int[]))
    @test isnothing(T.predicted_tick([1,0]))
    @test T.predicted_tick([0,1,0,1])==(next=0,period=2,rate=nothing)
    @test T.predicted_tick([0,1,0,1,0])==(next=1,period=2,rate=nothing)
    @test T.predicted_tick([2,2])==(next=2,period=1,rate=nothing)
    @test isnothing(T.predicted_tick([1,4,2,0]))
    @test T.predicted_tick([1,0,1,1,0])==(next=1,period=nothing,rate=(2,3))
    checked=0
    for n in 1:8,loss in Iterators.product(ntuple(_->0:2,n)...)
        seq=collect(loss)
        answer=T.tick_rate(seq)
        totals=cumsum(seq)
        first_rate=nothing
        for d in 1:2n,a in 0:2d
            if all(i->fld(2i*a+d,2d)==totals[i],eachindex(totals))
                first_rate=(a,d)
                break
            end
        end
        @test (isnothing(answer) ? nothing : answer.rate)==first_rate
        p=findfirst(q->seq[1:end-q]==seq[1+q:end],1:n÷2)
        @test T.tick_period(seq)==p
        checked+=1
    end
    @test checked==9840
end

@testset "不同点击的共同条带与真实中间相位，首末相同仍保留动作" begin
    T=TddESCat
    scene=zeros(UInt8,5,8)
    scene[1,1:7].=2
    function sample(i,frames,id=6)
        action=id==6 ? Dict("id"=>id,"x"=>i,"y"=>3) : Dict("id"=>id)
        obs=T.PublicObservation("example","same",frames,"NOT_FINISHED",0,2,action,[1,6,7],false)
        event=Dict("event_id"=>"p$i","before_ref"=>i==0 ? nothing : "p$(i-1)","action"=>action,
            "completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(frames)),"sequence"=>i+1)
        return (;event,observation=obs)
    end
    function collect_rows!(rows,a,b)
        s=(;event_id=b.event["event_id"],before_id=a.event["event_id"],action=b.event["action"]["id"],
            before=last(a.observation.frames),after=last(b.observation.frames))
        push!(rows,(sample=s,action=b.event["action"],effects=(pattern=T.receipt_pattern(a,b),)))
    end
    function predict(rows,a,b)
        return T.measured_response_operator(rows,a.event["event_id"],last(a.observation.frames),
            b.event["action"],IdDict())
    end
    settle(p,a,b)=T.settle_response_operator(p,a,b,T.receipt_pattern(a,b))
    frames=[copy(scene) for _ in 1:4]
    for i in 1:3
        frames[i+1][1,8-i:7].=4
    end
    a,b,c,d=[sample(i-1,[f]) for (i,f) in enumerate(frames)]
    rows=NamedTuple[]
    collect_rows!(rows,a,b)
    @test predict(rows,b,c).status=="unseen"
    collect_rows!(rows,b,c)
    p=predict(rows,c,d)
    @test p.scope==["p1","p2"] && isempty(p.sources)
    @test only(p.parts).loss==[1,1] && only(p.parts).writes==[(4,0,2,4)]
    @test settle(p,c,d).status=="supported"
    @test settle(p,c,sample(3,[frames[3]])).status=="refuted"
    @test predict(rows,c,sample(3,[scene],1)).status=="unseen"
    @test isempty(predict(rows,c,sample(3,[scene],7)).parts)
    empty!(rows)
    flash=copy(scene)
    flash[3,4]=1
    a,b,c,d=[sample(i,[scene,flash,scene]) for i in 0:3]
    collect_rows!(rows,a,b)
    collect_rows!(rows,b,c)
    p=predict(rows,c,d)
    @test p.phase.scope=="distinct_contacts"
    @test [w.changes for w in p.phase.phases]==[0,1,1]
    @test settle(p,c,d).phase=="supported"
    reordered=settle(p,c,sample(3,[flash,scene,scene]))
    @test reordered.status=="supported" && reordered.phase=="refuted"
    @test isnothing(predict(rows[2:end],c,d).phase)
    @test isnothing(predict(rows,c,sample(3,[scene],1)).phase)
end
