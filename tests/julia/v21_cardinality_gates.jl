using Test,TddESCat
isdefined(@__MODULE__,:run_profile_query) || include("v21_cardinality_learning.jl")

function refused_profile_case(;gate=1,stop="ungrouped",repeat=true,replay=false)
    T=TddESCat
    j=T.member_journal(;review=1,revision=1,cardinality=1,gates=gate)
    groups=Dict{String,Union{Nothing,String}}("e$i"=>"g$i" for i in 1:12)
    bad=Set{String}()
    stop=="ungrouped" && (groups["e2"]=nothing)
    stop=="invalid" && push!(bad,"g2")
    service=T.new_member_router(j)
    return Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
        T.bind_member_journal!(groups,bad)
        for i in 1:6
            j.frames["e$i"]=i
        end
        stop=="unseen" && delete!(j.frames,"e2")
        stop=="nonpast" && (j.frames["e2"]=8)
        event=Dict("event_id"=>"e8","before_ref"=>"e7","sequence"=>8,"response_blob"=>"ok",
            "action"=>Dict("id"=>2),"completion"=>"confirmed")
        state=(;membership=j)
        T.open_member_command!((;event=Dict("event_id"=>"e7","sequence"=>7)),8)
        run_profile_query(1;exact=true)
        repeat && run_profile_query(1;exact=true)
        record=Dict{String,Any}("before_ref"=>"e7")
        T.record_member_decision!(record)
        T.check_member_dispatch!(state,record,8,"e7")
        dispatch=record["member_observer"]
        @test isnothing(dispatch.cardinality.sample)
        if replay
            T.recover_member_review!(state,event,record)
        else
            T.with_member_review(state,event,record) do
                run_profile_query(1;exact=true)
            end
        end
        active=only(j.active)
        review=active.review
        @test isnothing(review.cardinality.sample)
        T.check_member_snapshot(deepcopy(j),deepcopy(active))
        if gate==1
            @test length(dispatch.cardinality.refusals)==1
            @test length(review.cardinality.refusals)==(replay ? 1 : 2)
            @test all(x->x.reason==stop && x.ref=="e2" && x.k==2 && x.n==1 &&
                x.reader=="distinct_count" && x.pigment==3,review.cardinality.refusals)
            @test first(review.cardinality.refusals).indices==(2,1)
            @test first(review.cardinality.refusals).window=="dispatch"
            @test replay || last(review.cardinality.refusals).window=="review"
            @test review.counters["profile_gate_"*stop]==1+Int(repeat)+Int(!replay)
            @test review.counters["profile_gate_"*stop]==review.counters["profile_rejected_gates"]
            @test !isnothing(only(dispatch.cardinality.refusals).bindings)
            broken=deepcopy(j)
            pop!(broken.cardinality.refusals)
            @test_throws ErrorException T.check_member_snapshot(broken,only(broken.active))
            @test_throws ErrorException T.check_member_ticket(record,(;member_observer_version=1,
                member_review_version=1,member_revision_version=1,cardinality_request_version=1))
        else
            @test !haskey(review.cardinality,:refusals)
            @test !haskey(review.counters,"profile_gate_"*stop)
        end
        T.close_member_command!(state,event)
        @test isempty(j.cardinality.history) && isempty(j.cardinality.pending)
        @test gate==0 || isempty(j.cardinality.refusals)
        @test isempty(T.new_member_router(j).learning.cardinality_handlers)
        return (;dispatch,review)
    end
end

@testset "拒绝依据只记各窗口首例，拒绝次数完整，不授予样本权" begin
    T=TddESCat
    @test_throws ErrorException T.member_journal(;review=1,revision=1,gates=1)
    @test_throws ErrorException T.member_journal(;review=1,revision=1,cardinality=1,gates=true)
    refused_profile_case(;gate=0)
    for stop in ("unseen","nonpast","ungrouped","invalid")
        refused_profile_case(;stop)
    end
    refused_profile_case(;repeat=false,replay=true)
end
