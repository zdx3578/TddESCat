using Test,TddESCat
isdefined(@__MODULE__,:cardinality_fixture) || include("v21_cardinality_requests.jl")

function profile_batch_examples(base)
    T=TddESCat
    indices=(base,base+2,base+4)
    cases=[cardinality_fixture(i,n) for (i,n) in zip(indices,(1,2,0))]
    frames=[r.observed for r in cases]
    examples=[(;sample=(;before_id="e$i",event_id="e$(i+1)")) for i in indices]
    counts=[T.observed_neighbor_counts(r,4) for r in frames]
    incidence=Dict((i,j-1)=>(counts[i][j]>0 ? T.proven : T.disproven) for i in 1:3 for j in 1:16)
    return (;frames,examples,counts,incidence)
end

function run_profile_query(base;exact=false)
    T=TddESCat
    (;frames,examples,counts,incidence)=profile_batch_examples(base)
    b=T.begin_cardinality_batch(frames,examples,4,incidence,[1],[1,2,3])
    if exact
        @test !T.cardinality_equal(b,2,4,counts[2][4],counts[1][4],"distinct_count")
    else
        before=T.count_guard_pattern(counts,[1],[2,3])
        @test before==T.count_guard_pattern(counts,[1],[2,3];comparisons=b)
    end
    T.finish_cardinality_batch!(b)
    return b
end

@testset "相邻计数从原调用发现、另组受验、后继采用和失效" begin
    T=TddESCat
    @test isnothing(run_profile_query(1))
    @test_throws ErrorException T.member_journal(;review=1,cardinality=1)
    journal=T.member_journal(;review=1,revision=1,cardinality=1)
    groups=Dict{String,Union{Nothing,String}}("e$i"=>"g$i" for i in 1:48)
    bad=Set{String}()
    function work(j,i,base;during=false,exact=false,action=2,replay=false)
        svc=T.new_member_router(j)
        return Base.ScopedValues.with(T.MEMBER_ROUTER=>svc) do
            T.bind_member_journal!(groups,bad)
            for k in 1:i
                j.frames["e$k"]=k
            end
            e="e$i"
            input=(;event=Dict("event_id"=>e,"sequence"=>i))
            event=Dict("event_id"=>"e$(i+1)","sequence"=>i+1,"action"=>Dict("id"=>action),
                "before_ref"=>e,"completion"=>"confirmed","response_blob"=>"data-$i")
            state=(;membership=j)
            T.open_member_command!(input,i+1)
            during || run_profile_query(base;exact)
            record=Dict{String,Any}("before_ref"=>e)
            T.record_member_decision!(record)
            T.check_member_dispatch!(state,record,i+1,e)
            dispatch=record["member_observer"]
            @test isnothing(run_profile_query(base;exact=true))
            if replay
                T.recover_member_review!(state,event,record)
            else
                T.with_member_review(state,event,record) do
                    during && run_profile_query(base;exact)
                end
            end
            review=only(j.active).review
            @test dispatch.seal==review.parent
            T.close_member_command!(state,event)
            @test isempty(j.cardinality.pending)
            return (;dispatch,review,svc.learning.counters)
        end
    end
    x=work(journal,7,1;exact=true)
    @test x.dispatch.cardinality.sample.stage=="discover" && length(journal.cardinality.history)==1
    @test x.dispatch.cardinality.sample.window=="dispatch"
    @test x.counters["profile_split"]==1
    @test !haskey(x.counters,"profile_same")
    @test only(journal.cardinality.history).regions==[(;lower=2,past=0)]
    @test length(journal.cardinality.history)==1
    rebuilt=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(journal))))
    y=work(rebuilt,9,1)
    @test isnothing(y.dispatch.cardinality.sample) && y.counters["profile_blocked"]>0
    @test length(rebuilt.cardinality.history)==1
    z=work(rebuilt,16,10;during=true)
    @test isnothing(z.dispatch.cardinality.sample)
    @test z.review.cardinality.sample.stage=="verify" && z.review.cardinality.sample.window=="review"
    @test length(rebuilt.cardinality.history)==2
    @test z.counters["profile_skipped_common"]==z.counters["profile_same"]
    @test z.counters["profile_different_lower"]+z.counters["profile_split"]+z.counters["profile_same"]==48
    use=work(rebuilt,24,18;exact=true)
    @test use.dispatch.cardinality.sample.stage=="use" && use.counters["profile_use"]==1
    @test !last(use.dispatch.cardinality.sample.uses).truth
    @test length(rebuilt.cardinality.history)==2
    corrupt=deepcopy(rebuilt)
    corrupt.cardinality.history[1]=merge(first(corrupt.cardinality.history),(;seal="bad"))
    @test_throws ErrorException T.new_member_router(corrupt)
    unconfirmed=deepcopy(rebuilt)
    empty!(unconfirmed.settled)
    @test_throws ErrorException T.new_member_router(unconfirmed)
    partial=deepcopy(rebuilt)
    entry=first(partial.cardinality.history)
    data=merge(Base.structdiff(entry,(;seal=nothing)),(;regions=[(;lower=1,past=0)]))
    partial.cardinality.history[1]=(;data...,seal=T.semantic_hash(data))
    @test_throws ErrorException T.new_member_router(partial)
    push!(bad,first(first(rebuilt.cardinality.history).sample.pair.source.rows.proofs).ref)
    cut=work(rebuilt,33,26)
    @test isnothing(cut.dispatch.cardinality.sample) && isempty(rebuilt.cardinality.history)
    empty!(bad)
    recovered=work(rebuilt,40,34;exact=true,replay=true)
    @test recovered.review.replayed && recovered.dispatch.cardinality==recovered.review.cardinality
    @test length(rebuilt.cardinality.history)==1
    isolated=T.member_journal(;review=1,revision=1,cardinality=1)
    work(isolated,7,1;action=7)
    @test isempty(isolated.cardinality.history)
end

@testset "生成关系时真实的短路比较和旧候选证书保持一致" begin
    T=TddESCat
    function role_sample(i,n)
        frame=zeros(UInt8,7,9)
        frame[4,4]=9
        n>0 && (frame[4,3]=3)
        n>1 && (frame[4,5]=3)
        shape=T.ColorCell[(3,3,9)]
        return T.AssociationExample(T.MotionExample("e$(i+1)","e$i",1,frame,frame,[2]),
            T.MotionBinding(shape,(3,3)),n==1 ? T.proven : T.disproven)
    end
    xs=[role_sample(1,1),role_sample(3,2),role_sample(5,0)]
    reference=T.construct_relation(xs;local_sources=xs)
    @test !isnothing(reference)
    journal=T.member_journal(;review=1,revision=1,cardinality=1)
    groups=Dict{String,Union{Nothing,String}}("e$i"=>"g$i" for i in 1:8)
    service=T.new_member_router(journal)
    Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
        T.bind_member_journal!(groups,Set{String}())
        for i in 1:6
            journal.frames["e$i"]=i
        end
        T.open_member_command!((;event=Dict("event_id"=>"e7","sequence"=>7)),8)
        candidate=T.construct_relation(xs;local_sources=xs)
        @test candidate.certificate_sha==reference.certificate_sha
        evidence=only(journal.cardinality.pending)
        @test evidence.pair.reader=="distinct_count"
        @test evidence.pair.answers==(true,false)
        @test evidence.operands==(("e3","e4"),("e1","e2"))
        @test service.learning.counters["profile_batches"]==2
        @test service.learning.counters["profile_discover"]==1
        d=Dict{String,Any}("before_ref"=>"e7")
        T.record_member_decision!(d)
        state=(;membership=journal)
        T.check_member_dispatch!(state,d,8,"e7")
        push!(service.learning.invalid,"e6")
        @test_throws ErrorException T.check_member_dispatch!(state,d,8,"e7")
    end
end
