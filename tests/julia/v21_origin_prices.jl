using Test,TddESCat
const T=TddESCat

@testset "确认组只入账一次，冻结报价在完整的旧窗口之间比较" begin
    state=T.EffectConfirmationState()
    records=NamedTuple[]
    for i in 1:17
        i==7 && (state=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state)))))
        event="e$i"
        group=i==11 ? "g1" : i==12 ? nothing : "g$i"
        state.seen[event]=group
        merge!(state.seen,Dict("a"=>"a","b"=>"b","x"=>nothing))
        pricing=T.origin_context(state.origin_prices,group)
        n=length(state.origin_prices.groups)
        s=T.receipt_sources(state.seen,event;routing=true,pricing)
        for refs in (["a"],["a","b"],["a","b","x"],["a","b"],["a",event])
            T.consume_source_declaration!(s,refs)
        end
        @test length(state.origin_prices.groups)==n
        record=T.source_independence_record(s)
        @test T.source_independence_record(s)==record
        @test record.derivations.version==2
        @test length(state.origin_prices.groups)==n+Int(i ∉ (11,12))
        @test isempty(record.derivations.pricing.closed)==(i ∉ (5,10,17))
        @test record.proofs[3].missing==(isnothing(group) ? [event,"x"] : ["x"])
        @test record.proofs[4].overlap==[event]
        for (k,c) in enumerate(record.derivations.calls)
            @test c.active.frozen.path==c.estimate.path
            @test c.estimate.windows<=div(n,5)
            @test k!=2 || c.estimate.windows==div(n,5)
            @test (c.estimate.status==:dependent_group)==(i in (11,12) && k>1)
            k==1 && continue
            if c.estimate.probe!=:measure
                @test c.comparison.status==c.estimate.probe
                @test c.estimate.probe in (:dependent_group,:already_measured)
                continue
            end
            @test c.active.frozen.path!=c.comparison.passive.frozen.path
            @test c.comparison.removed.frozen.path==:base && c.comparison.removed.frozen.raw==length(c.prefix)
            @test c.comparison.passive.frozen.reason==:observe_only
        end
        @test_throws ErrorException T.consume_source_declaration!(s,["new"])
        @test_throws ErrorException T.consume_source_declaration!(s,["a"])
        @test_throws ErrorException T.outside_confirmation_sources(s,event,["a"])
        push!(records,record)
    end
    haskey(ENV,"TDDE_ORIGIN_PRICES") && T.atomic_json(ENV["TDDE_ORIGIN_PRICES"],records)
end

@testset "成本方向、环境和冷热状态不越界" begin
    history=T.origin_price_history()
    shape=T.origin_shape([1,1,0],false,true)
    context=T.origin_context(history,"g")
    key=T.origin_price_key(context.stamp,shape)
    row(d)=(;delta_twice_ns=d,calls=1,base_max_ns=99,reuse_max_ns=110,base_max_bytes=3,reuse_max_bytes=4)
    a=T.summarize_origin_window(key,1,[row(-2),row(6)],nothing)
    @test a.median_delta_fourfold_ns==4 && a.direction===:base
    history.closed[key]=a
    @test T.origin_quote(context,shape).path==:reuse
    b=T.summarize_origin_window(key,2,[row(4)],a)
    history.closed[key]=b
    @test T.origin_quote(context,shape).path==:base
    @test T.origin_quote(context,merge(shape,(cold=false,))).status==:need_windows
    @test T.origin_quote(T.origin_context(history,"g";machine=merge(context.machine,(cpu="other",))),shape).status==:need_windows
    history.closed[key]=T.summarize_origin_window(key,3,[row(-4)],b)
    @test T.origin_quote(context,shape).status==:unstable
    @test T.origin_quote(context,shape).path==:reuse
    @test T.summarize_origin_window(key,1,[row(-1),row(1)],nothing).direction==:mixed
end
