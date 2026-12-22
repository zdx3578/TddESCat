using Test,TddESCat
const T=TddESCat

@testset "来源复核只采用原付费用，跨机恢复不让新费用进入旧窗口" for version in (1,2,3)
    history=T.origin_price_history()
    for i in 1:12
        event="e$i"
        groups=Dict("a"=>"a","b"=>"b",event=>event)
        machine=merge(T.origin_machine(),(threads=333,))
        prior=deepcopy(history)
        context=version==1 ? nothing : T.origin_context(history,event;version,machine)
        function run(pricing)
            s=T.receipt_sources(groups,event;routing=true,pricing)
            for refs in (["a"],["a","b"],["a",event],["a"])
                T.consume_source_declaration!(s,refs)
            end
            return s
        end
        log=T.source_independence_record(run(context))
        old=T.parse_json(T.JSON.json(log))
        paid=(;row=Dict("source_independence"=>old))
        prices=version==1 ? nothing : T.receipt_pricing(prior,event,version,paid)
        replay=run(prices)
        replay.setup_ns+=1
        if version>=2
            @test prices.machine==machine
            @test event ∉ prior.groups
        end
        T.recorded_source_charges!(replay,old)
        actual=T.source_independence_record(replay)
        @test T.same_paid_value(T.parse_json(T.JSON.json(actual)),old)
        if version>=2
            @test event ∉ prior.groups
            T.accept_paid_prices!(prior,prices.history)
            @test prior==history
            @test_throws ErrorException T.recorded_source_charges!(replay,old)
        end
        corrupt=deepcopy(old)
        corrupt["stages"]["probe"]["ns"]+=1
        @test_throws ErrorException T.recorded_source_charges!(run(nothing),corrupt)
        corrupt=deepcopy(old)
        corrupt["derivations"]["calls"][1]["active"]["allocated"]=false
        @test_throws ErrorException T.recorded_source_charges!(run(nothing),corrupt)
        pop!(old["derivations"]["calls"])
        @test_throws ErrorException T.recorded_source_charges!(run(nothing),old)
    end
end

@testset "公开实收至来源检查点之间只有一份付款" begin
    mktempdir() do dir
        store=T.RunStore(dir)
        cmd="c000000003"
        decision=repeat("c",64)
        event=Dict{String,Any}("command_ref"=>cmd,"event_id"=>"e3","before_ref"=>"e2","response_blob"=>repeat("b",64),
            "dispatch"=>Dict("decision_sha256"=>decision),"action"=>Dict("id"=>2))
        ticket=(decision_record=Dict("paid_check_version"=>1,"command_id"=>cmd),decision_sha256=decision)
        wire=(;event_ref="e3",round_trip_seconds=0.4,receipt_guard=(;target="proof",allocated=11,elapsed_ns=89),
            scopes=[1,3,2],confirmed=true,measurement=nothing)
        paths=T.paid_paths(store,cmd)
        @test isnothing(T.paid_check(store,event,ticket))
        T.atomic_json(paths.staged,(;event_ref="previous"))
        @test isnothing(T.paid_check(store,event,ticket))
        hash=T.prepare_payment(paths,event,decision,wire)
        @test !isfile(paths.check) && isfile(paths.seal) && isfile(paths.staged)
        paid=T.paid_check(store,event,ticket)
        @test paid.staged && paid.digest==hash
        for change in ((scopes=[1,2,3],),(confirmed=1,),(measurement=0,),(extra=nothing,),
                (round_trip_seconds=0.5,),(receipt_guard=merge(wire.receipt_guard,(target="other",)),))
            @test_throws ErrorException T.settle_payment(store,event,ticket,merge(wire,change),paid,true)
            @test !isfile(paths.check)
        end
        fresh=merge(wire.receipt_guard,(allocated=99,elapsed_ns=333))
        rebuilt=merge(wire,(receipt_guard=T.recorded_cost(fresh,paid.row["receipt_guard"]),))
        @test T.settle_payment(store,event,ticket,rebuilt,paid,true)==hash
        @test T.content_hash_file(paths.check)==hash && !isfile(paths.staged)
        @test_throws ErrorException T.prepare_payment(paths,event,decision,wire)
        inode=stat(paths.check).inode
        prior=T.paid_check(store,event,ticket)
        @test !prior.staged
        @test T.settle_payment(store,event,ticket,rebuilt,prior,true)==hash
        @test stat(paths.check).inode==inode
        for (k,v) in (("event_id","e4"),("before_ref","e1"),("response_blob",repeat("d",64)),
                ("dispatch",Dict("decision_sha256"=>repeat("a",64))))
            @test_throws ErrorException T.paid_check(store,merge(event,Dict(k=>v)),ticket)
        end
        @test_throws ErrorException T.paid_check(store,event,merge(ticket,(decision_record=Dict(),)))
        @test_throws ErrorException T.paid_paths(store,"../checks/xyz")
        if haskey(ENV,"TDDE_PAID_CHECK")
            T.atomic_json(ENV["TDDE_PAID_CHECK"],(;event,decision=ticket.decision_record,
                seal=T.read_json(paths.seal),check=read(paths.check,String)))
        end
        bytes=read(paths.check)
        T.atomic_write(paths.check,[bytes;UInt8(' ')])
        @test_throws ErrorException T.paid_check(store,event,ticket)
        @test_throws ErrorException T.settle_payment(store,event,ticket,rebuilt,prior,true)
        T.atomic_write(paths.check,bytes)
        T.atomic_json(paths.seal,merge(T.read_json(paths.seal),Dict("version"=>true)))
        @test_throws ErrorException T.paid_check(store,event,ticket)
        rm(paths.seal)
        @test_throws ErrorException T.paid_check(store,event,ticket)
    end
end
