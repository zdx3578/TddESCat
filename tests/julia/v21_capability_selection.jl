using TddESCat, Test

@testset "同义生产者全题重求，改变登记顺序与唤醒深度不改变定义顺序" begin
    T=TddESCat
    function build(order)
        catalog=T.ComputeCapabilities()
        add(n,o,inputs;version=1,meaning=T.LITERAL_MEANING)=
            T.register_capability!(catalog,n,o,inputs,identity,isequal;version,meaning)
        add(:translate,:bound,(:x,))
        for name in order
            name==:a && add(:a,:answer,(:bound,);version=2)
            name==:a && add(:a,:answer,(:bound,))
            name==:b && add(:b,:answer,(:x,))
            name==:cycle && add(:cycle,:answer,(:answer,))
            name==:unknown && add(:unknown,:answer,(:missing,))
            name==:bad && add(:bad,:answer,(:x,);meaning=T.SCHEDULE_MEANING)
        end
        return catalog
    end
    names=[:b,:a,:cycle,:bad,:unknown]
    for order in (names,reverse(names),circshift(names,1))
        book=build(order)
        resolve()=T.resolve_capability(book,:answer,(:x,);requirements=(:answer=>T.LITERAL_MEANING,))
        p=resolve()
        @test T.capability_id.(p.steps)==[(:translate,1),(:a,1)]
        @test [last(r.steps) for r in p.alternatives]==[(:a,2),(:b,1)]
        @test T.execute_capability(p,(;x=17))==17
        @test isnothing(T.rebind_capability(p,:answer,:cycle,1))
        @test isnothing(T.rebind_capability(p,:answer,:bad,1))
        T.withdraw_capability!(book,:a,1)
        @test_throws ErrorException T.execute_capability(p,(;x=17))
        @test T.capability_id(last(resolve().steps))==(:a,2)
        delete!(book.producers,:bound)
        @test T.capability_id(only(resolve().steps))==(:b,1)
        @test isempty(resolve().alternatives)
    end
end

@testset "真实读者只认各自的七项语义，撤销后禁止借另一用途交付" begin
    T=TddESCat
    book=T.calculation_methods()
    never(args...)=error("Wrong purpose")
    T.register_capability!(book,:a,:identity_schedule,(:shape,:prior,:required),never,never;meaning=T.DELIVERY_MEANING)
    T.register_capability!(book,:b,:identity_settlement,(:physical,:observed),never,never;meaning=T.SCHEDULE_MEANING)
    T.register_capability!(book,:c,:origins,(:groups,:event,:sources),never,never)
    T.register_capability!(book,:d,:source_pair,(:left,:right),never,never;meaning=T.INDEPENDENCE_MEANING)
    for producers in values(book.producers)
        reverse!(producers)
    end
    m=T.CountPlanMemory(;catalog=book)
    @test only(m.schedule.steps).meaning===T.SCHEDULE_MEANING
    @test only(m.settlement.steps).meaning===T.DELIVERY_MEANING
    @test isempty(m.schedule.alternatives) && isempty(m.settlement.alternatives)
    args=(;shape=(1,4,3,1,8,false),prior=(),required=false)
    @test_throws "Unverified" T.execute_capability(m.schedule,merge(args,(;shape=(1,2,3,1,8,false))))
    @test T.execute_capability(m.schedule,args).reason=="on_demand"
    service=T.receipt_sources(Dict("here"=>"1","there"=>"2"),"here";catalog=book)
    @test T.outside_confirmation_sources(service,"here",["there"])
    T.withdraw_capability!(book,:read_confirmation_origins,1)
    @test_throws ErrorException T.receipt_sources(Dict(),"now";catalog=book)
    T.withdraw_capability!(book,:mixed_identity_schedule,1)
    @test_throws ErrorException T.execute_capability(m.schedule,args)
    @test_throws ErrorException T.CountPlanMemory(;catalog=book)
end

@testset "启动前如实声明必要计数操作，未握手不选内核" begin
    T=TddESCat
    ops=T.required_factor_operations(nothing)
    @test "common_experiment" in ops
    @test "count_models" in ops && "count_literals" ∉ ops && "evaluate_bool_batch" ∉ ops
    @test "evaluate_bool_batch" in T.required_factor_operations(Dict("competing_role_backend"=>"factor"))
    choose(worker)=T.literal_backend((;before_ref="prior"),(;domain=[1]),worker)
    @test choose(nothing).route.reason==:local
    if haskey(ENV,"TD_TEST_FACTOR_KERNEL")
        bin=ENV["TD_TEST_FACTOR_KERNEL"]
        py=get(ENV,"TD_TEST_PYTHON","python3")
        shim=joinpath(@__DIR__,"../bench/v21_literal_perturbation.py")
        for mode in ("normal","incomplete")
            worker=T.ComputeWorker(mode=="normal" ? Cmd([bin]) : `$py $shim $bin $mode`)
            try
                @test choose(worker).route.absent==["compile_bool","count_literals","release"]
                @test choose(worker).route.backend=="finite_rows"
                if mode=="incomplete"
                    @test_throws "count_models" T.declare_compute_backend!(worker,"solver","atddc",ops)
                    @test isnothing(worker.capabilities)
                else
                    T.declare_compute_backend!(worker,"solver","atddc",ops)
                    @test choose(worker).route.backend=="factor_kernel"
                    @test only(choose(worker).proof.alternatives).steps==[(:finite_rows,1)]
                end
            finally
                close(worker)
            end
        end
    end
end
