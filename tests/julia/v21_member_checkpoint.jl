using Test,TddESCat

@testset "同一实收末次增量提交必须写回成员结算，重开不二次付款" begin
    T=TddESCat
    event=Dict{String,Any}("event_id"=>"e2","before_ref"=>"e1","action"=>Dict("id"=>1),
        "sequence"=>2,"completion"=>"confirmed","response_blob"=>"visible")
    for passive in (false,true), review in (0,1)
        journal=T.member_journal(;review)
        state=(;membership=journal,confirmations=(;seen=Dict("e1"=>"g1","e2"=>"g2")),
            knowledge=(;dependencies=(;invalid=Set{String}(),),))
        owners=(;run=(;state,ticket=nothing))
        service=T.new_member_router(journal)
        Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
            T.bind_member_journal!(state.confirmations.seen,state.knowledge.dependencies.invalid)
            T.open_member_command!((;event=Dict("event_id"=>"e1","sequence"=>1)),2)
            receipt=Dict{String,Any}("before_ref"=>"e1")
            T.record_member_decision!(receipt)
            if review==1
                T.with_member_review(()->nothing,state,event,receipt)
            end
        end
        epoch=T.CognitiveEpoch()
        T.pack_cognition(owners;epoch)
        empty!(epoch.dirty)
        written=Set([:intervention_closure])
        function commit()
            return Base.ScopedValues.with(T.INTERVENTION_WRITES=>written,T.MEMBER_ROUTER=>(passive ? nothing : service)) do
                T.close_member_command!(state,event)
                stable=T.stable_intervention_owners(owners,"settled",Dict("event"=>"e2"),event)
                packed=T.pack_cognition(owners;epoch,stable_owners=stable)
                wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,packed.root)))
                return T.unpack_cognition(wire).run.state
            end
        end
        persisted=commit()
        @test :membership in written
        @test !isempty(epoch.dirty)
        @test isempty(persisted.membership.active)
        @test persisted.membership.settled==journal.settled==Dict("e2"=>2)
        @test persisted.membership.totals==journal.totals
        charged=copy(journal.totals)
        T.close_member_command!(persisted,event)
        @test persisted.membership.totals==charged
    end
end

@testset "重置撤销同一次未封口的成员读取，断点恢复不跨动作结算" begin
    T=TddESCat
    for passive in (false,true)
        journal=T.member_journal(;review=1,revision=1,cardinality=T.CARDINALITY_REQUEST_VERSION,gates=1)
        state=(;membership=journal)
        event=Dict{String,Any}("event_id"=>"reset","before_ref"=>"failed","action"=>Dict("id"=>0),
            "sequence"=>4,"completion"=>"confirmed")
        service=T.new_member_router(journal)
        Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
            T.bind_member_journal!(Dict{String,String}(),Set{String}())
            T.open_member_command!((;event=Dict("event_id"=>"failed","sequence"=>3)),4)
        end
        journal.settled["failed"]=3
        push!(journal.pending,(;unconfirmed=true))
        push!(journal.cardinality.pending,(;unconfirmed=true))
        push!(journal.cardinality.refusals,(;test=true))
        written=Set{Symbol}()
        Base.ScopedValues.with(T.INTERVENTION_WRITES=>written,T.MEMBER_ROUTER=>(passive ? nothing : service)) do
            for changed in (Dict("sequence"=>5),Dict("before_ref"=>"unrelated"),Dict("completion"=>"pending"),
                            Dict("action"=>Dict("id"=>2)))
                @test_throws ErrorException T.reset_member_command!(state,merge(event,changed))
                @test length(journal.pending)==1 && length(journal.active)==1
            end
            raw=only(journal.active)
            journal.active[1]=merge(raw,(;samples="ordinary"))
            @test_throws ErrorException T.reset_member_command!(state,event)
            journal.active[1]=raw
            T.reset_member_command!(state,event)
            @test :membership in written
            @test isempty(journal.active) && isempty(journal.pending)
            @test isempty(journal.cardinality.pending) && isempty(journal.cardinality.refusals)
            @test journal.settled==Dict("failed"=>3)
            @test journal.totals["abandoned_samples"]==1
            T.reset_member_command!(state,event)
            @test journal.totals["abandoned_samples"]==1
        end
    end
end
