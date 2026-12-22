using Test,TddESCat
const T=TddESCat

@testset "确认组只入账一次，冻结报价在完整的旧窗口之间比较" for version in (2,3)
    state=T.EffectConfirmationState()
    records=NamedTuple[]
    for i in 1:17
        i==7 && (state=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(state)))))
        event="e$i"
        group=i==11 ? "g1" : i==12 ? nothing : "g$i"
        state.seen[event]=group
        merge!(state.seen,Dict("a"=>"a","b"=>"b","x"=>nothing))
        pricing=T.origin_context(state.origin_prices,group;version)
        n=length(state.origin_prices.groups)
        s=T.receipt_sources(state.seen,event;routing=true,pricing)
        for refs in (["a"],["a","b"],["a","b","x"],["a","b"],["a",event])
            T.consume_source_declaration!(s,refs)
        end
        @test length(state.origin_prices.groups)==n
        record=T.source_independence_record(s)
        @test T.source_independence_record(s)==record
        @test record.derivations.version==version
        if version==3
            actual=record.derivations.pricing.graded
            @test getproperty.(actual,:slot)==[c.slot for c in record.derivations.calls if c.estimate.probe==:measure]
            for obs in actual
                call=record.derivations.calls[obs.slot]
                @test (obs.status==:unknown)==isnothing(call.estimate.forecast)
                @test obs.delta_ns==T.origin_pair_price(call).reuse.ns-T.origin_pair_price(call).base.ns
                @test obs.baseline_ns==max(obs.delta_ns,0)
            end
        end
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
    field=version==2 ? "TDDE_ORIGIN_PRICES" : "TDDE_ORIGIN_FORECASTS"
    haskey(ENV,field) && T.atomic_json(ENV[field],records)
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

@testset "费用冲突不遗忘，重开只读连续的独立窗口" begin
    history=T.origin_price_history()
    shape=T.origin_shape([1,1,0],false,true)
    row(n,b)=(;delta_twice_ns=2*n,calls=1,base_max_ns=120,reuse_max_ns=120+n,
        base_max_bytes=200,reuse_max_bytes=200+b)
    function close!(n,b)
        window=1+div(length(history.groups),5)
        ctx=T.origin_context(history,"g";version=3)
        key=T.origin_price_key(ctx.stamp,shape)
        prior=get(history.closed,key,nothing)
        measured=row(n,b)
        a=T.summarize_origin_window(key,window,[measured],prior)
        history.closed[key]=merge(a,(period=T.origin_period(window,measured,prior),))
        union!(history.groups,["g$window-$j" for j in 1:5])
        return T.origin_quote(T.origin_context(history,"g";version=3),shape)
    end
    @test close!(-1,-1).status==:need_windows
    @test close!(2,-1).status==:incomparable
    first=close!(5,1)
    @test first.direction==:mixed && first.status==:need_windows
    graded=close!(9,2)
    @test graded.direction==:mixed && graded.path==:base && graded.status==:stable
    @test graded.forecast.start==3 && graded.forecast.windows==2
    @test graded.forecast.lower_ns==5 && graded.forecast.upper_ns==9
    pair=(base=(ns=140,bytes=200),reuse=(ns=133,bytes=170))
    obs=T.settle_origin_forecast((slot=1,estimate=graded),pair)
    @test obs.status==:contradicted && obs.regret_ns==7 && obs.baseline_ns==0
    @test obs.outside && obs.upper && obs.absolute_twice_ns==28 && obs.last_twice_ns==32
    @test close!(-8,-3).status==:need_windows
    @test close!(-4,0).status==:unresolved_cost
    @test close!(-7,-1).status==:unresolved_cost
    @test close!(0,0).status==:incomparable
    @test close!(10,1).status==:need_windows
    @test close!(12,1).status==:stable
    union!(history.groups,["gap-$j" for j in 1:5])
    stale=T.origin_quote(T.origin_context(history,"g";version=3),shape)
    @test stale.status==:stale && isnothing(stale.forecast) && stale.path==:reuse
    @test close!(15,6).status==:need_windows
    @test_throws ErrorException T.origin_context(history,"g";version=true)
    @test_throws ErrorException T.origin_context(history,"g";version=4)
    # A price probe is a real invocation but cannot grant a warm
    # lookup on the next declaration when production has not used it.
    service=T.OriginDerivations(nothing)
    T.origin_program!(service,false)
    observed=T.origin_program!(service,true;passive=true)
    @test isnothing(service.reuse) && observed===service.observed_reuse
    @test T.origin_program!(service,true)===service.reuse
    @test !isnothing(service.reuse)
end
