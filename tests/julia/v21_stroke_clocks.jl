using TddESCat, Test

@testset "完整条带按活跃次数求整数时长区间，保留多解" begin
    T=TddESCat
    for width in 2:9,n in 1:6,seq in Iterators.product(ntuple(_->0:2,n)...)
        loss=collect(seq)
        sum(loss)>=width && continue
        ticks=cumsum(loss)
        bounds=T.stroke_interval(loss,width)
        if sum(loss)==0
            @test isnothing(bounds)
            continue
        end
        feasible=filter(d->all(i->fld(2i*width+d,2d)==ticks[i],1:n),1:2n*width)
        if isempty(feasible)
            @test isnothing(bounds)
        else
            next=[fld(2(n+1)*width+d,2d)-sum(loss) for d in feasible]
            @test bounds==(;extent=width,lower=first(feasible),upper=last(feasible),
                least=minimum(next),most=maximum(next))
        end
    end
    a=T.stroke_prediction([2,2,2,3,2,2,2,2,2,2],64)
    @test a.signal.next==2 && a.stroke.original==3 && a.stroke.lower==a.stroke.upper==30
    b=T.stroke_prediction(ones(Int,7),64)
    @test b.stroke.least==1 && b.stroke.most==2 && !b.stroke.changed
    @test isnothing(T.stroke_prediction(ones(Int,7),nothing).stroke)
end

@testset "残差的步长变化保留同证的置换，跨过未解释动作时只保留板面" begin
    T=TddESCat
    point=(6,1,2)
    function scene(colors,loss)
        frame=zeros(UInt8,6,9)
        frame[3,2:2:8]=colors
        frame[1,loss+1:9].=7
        return frame
    end
    index=IdDict()
    rows=NamedTuple[]
    function row(f,g,k)
        (;command=k,before=f,after=g,event_id=string(length(rows)+1),
         left=T.response_index!(index,f),right=T.response_index!(index,g),
         edits=T.response_edits(f,g),inferred=Dict{Symbol,Any}())
    end
    a,b,c=scene(1:4,0),scene([2,3,4,1],1),scene([3,4,1,2],3)
    push!(rows,row(a,b,point))
    push!(rows,row(b,b,(6,8,1)))
    push!(rows,row(b,c,point))
    parts=NamedTuple[]
    @test T.permutation_response!(parts,rows,c,point,index)==["1","3"]
    @test first(parts).shift==3 && last(parts).exposure.loss==[1,2]
    @test last(parts).exposure.sources==["1","3"]
    @test last(parts).exposure.stroke.lower==7
    alien=copy(c)
    alien[6,1]=3
    push!(rows,row(c,alien,(6,8,4)))
    empty!(parts)
    @test T.permutation_response!(parts,rows,alien,point,index)==["1","3"]
    @test last(parts).mode=="unknown" && !isempty(first(parts).writes)
    alien[1,:].=0
    @test isnothing(T.permutation_clock(rows,alien,(;faces=Dict()),(;face=(1,9,0,1,7),value=0)))
end

@testset "不完整的周期与整条可分辨的短周期按假设分开" begin
    T=TddESCat
    for extent in 1:40, lower in 1:40, upper in lower:40
        values=[n÷gcd(n,extent) for n in lower:upper]
        best=minimum(values)
        winners=findall(==(best),values).+lower.-1
        @test T.shortest_stroke((;extent,lower,upper))==
            (;duration=length(winners)==1 ? only(winners) : nothing,denominator=best)
    end
    for (loss,expected,n) in (([1,2,1,1,1,2,1,1],2,50),([1,1,0,1,1,1],1,80))
        result=T.stroke_prediction(loss,64)
        old=T.stroke_prediction(loss,64;rank_duration=false)
        @test result.stroke.least<result.stroke.most && result.stroke.changed
        @test result.signal.next==expected && result.stroke.ranking.duration==n
        @test old.signal.next==result.stroke.original && old.signal.next!=expected
    end
    replay=T.stroke_prediction([0,1,0,1,0],64)
    @test isnothing(replay.stroke.ranking) && replay.signal.next==1 && replay.signal.period==2
end
