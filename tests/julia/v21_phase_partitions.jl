using Test,TddESCat

@testset "带相位的变化保持未知划分与非点击拆并证据" begin
    T=TddESCat
    function source(ref,prev,frames,a;level=0)
        obs=T.PublicObservation("game","session",frames,"NOT_FINISHED",level,2,a,[1,6,7],false)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>prev,"completion"=>"confirmed","action"=>a,
            "frame_count"=>length(frames))
        return (;observation=obs,event)
    end
    frame=UInt8[1 1 1 2 2;0 0 0 2 2]
    middle=copy(frame)
    middle[1,2]=0
    before=source("b",nothing,[frame],Dict("id"=>0))
    current=source("a","b",[middle,frame],Dict("id"=>1))
    function read(entry,points;kw...)
        T.read_effect_support(T.receipt_pattern(before,entry),before,entry,points;kw...)
    end
    points=[(1,0),(1,0),(0,0),(2,0),(6,5)]
    support=read(current,points)
    @test support.source.addresses==4 && isempty(support.changed) && length(support.held)==3
    @test support.returned==[(1,0)] && support.writes==[(0,1,0,1,0),(1,1,0,0,1)]
    @test only(support.unknown).reason==:outside_view
    @test only(read(current,points;from_phase=0).changed)==(1,0,0,1)
    @test only(read(current,points;to_phase=0).changed)==(1,0,1,0)
    @test only(read(current,[(1,0)];obscured=[(0,(1,0))]).unknown).reason==:obscured
    @test_throws ArgumentError read(current,points;to_phase=2)
    @test_throws ArgumentError read(current,points;from_phase=0,to_phase=0)
    different=source("a","b",[middle],Dict("id"=>1);level=1)
    @test only(read(different,[(1,0)]).unknown).reason==:level_boundary
    shrinking=source("a","b",[middle[:,1:3]],Dict("id"=>1))
    @test only(read(shrinking,[(4,0)]).unknown).reason==:disappeared
    growing=source("a","b",[hcat(middle,middle)],Dict("id"=>1))
    @test only(read(growing,[(6,0)]).unknown).reason==:appeared
    function candidates(e;isolated=false)
        regions=T.receipt_regions(e;previous=before)
        T.partition_role_candidates(before.observation,e.observation,regions,"b";prior=before,entry=e,isolated)
    end
    roles=candidates(current)
    rows=T.partition_role_receipt(roles)
    @test length(rows)==2 && all(r->length(r.members)==3,rows)
    @test all(r->!hasproperty(r.witness,:point) && r.witness.evidence.origin=="command",rows)
    @test Set(r.witness.side for r in rows)==Set(["split","merge"])
    @test all(r->length(T.role_occurrences(r))==2,values(roles))
    @test all(r->r.witness.evidence.locator==(1,0),rows)
    @test isempty(candidates(different)) && isempty(candidates(current;isolated=true))
    @test isempty(candidates(source("a","b",[middle],Dict("id"=>7))))
    click=source("c","b",[middle],Dict("id"=>6,"x"=>4,"y"=>1))
    remote=only(T.partition_role_receipt(candidates(click)))
    @test !hasproperty(remote.witness,:point) && remote.witness.evidence.origin=="remote"
    contact=source("d","b",[middle],Dict("id"=>6,"x"=>1,"y"=>0))
    actual=only(T.partition_role_receipt(candidates(contact)))
    @test actual.witness.point==(1,0) && actual.witness.evidence.origin=="contact"
    @test actual.members==remote.members
    if haskey(ENV,"TDDE_PARTITION_SAMPLE")
        T.atomic_json(ENV["TDDE_PARTITION_SAMPLE"],(;rows,remote,actual))
    end
end

@testset "时钟写入逐位置和颜色比较，不允许重叠面积掩盖别处变化" begin
    T=TddESCat
    a=UInt8[1 1 1;0 0 2]
    b=UInt8[0 1 1;0 0 2]
    p=(;box=(1,0,2,1,1),edge=1,color=0)
    function result(after,clocks)
        left=T.response_index!(IdDict(),a)
        right=T.response_index!(IdDict(),after)
        edits=T.response_edits(a,after)
        ticks=T.response_ticks((;after),left,right)
        return T.clock_only((;left,right,ticks,edits,changes=length(edits)),clocks)
    end
    @test result(b,[p,p])
    b[2,3]=3
    @test !result(b,[p,p])
    b[2,3]=2
    @test !result(b,[merge(p,(color=5,))])
    @test result(a,[p])
    @test !result(a,[merge(p,(box=(0,0,2,1,1),))])
end
