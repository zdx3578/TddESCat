using Test, TddESCat

@testset "在线驱动及其闭包的模块全局引用均已绑定" begin
    driver=TddESCat.OnlineDriver
    missing=Set{Symbol}()
    function inspect(x)
        if x isa GlobalRef
            x.mod===driver && !isdefined(driver,x.name) && push!(missing,x.name)
        elseif x isa Expr
            foreach(inspect,x.args)
        elseif x isa Core.ReturnNode && isdefined(x,:val)
            inspect(x.val)
        elseif x isa Core.GotoIfNot
            inspect(x.cond)
        end
    end
    scanned=Set{Symbol}()
    # Julia stores captured local functions as callable types. Walking
    # named functions alone skips lazy callbacks such as the repaint lookup.
    table=Base.get_methodtable(first(methods(driver.run_online_recorded!)))
    Base.visit(table) do m
        m isa Method && m.module===driver && isdefined(m,:source) || return
        push!(scanned,m.name)
        foreach(inspect,Base.uncompressed_ast(m).code)
    end
    @test :run_traced! in scanned
    @test isempty(missing)
    @test driver.PREFIX_HISTORY_VERSION===TddESCat.PREFIX_HISTORY_VERSION
end

@testset "实发前算子判断和世界投影分开封存，空投影不产生世界承诺" begin
    T=TddESCat
    for world in (nothing,(;frame=fill(7,2,2)))
        monitor=T.OperatorMonitor()
        for i in 1:3
            before="step$(i-1)"
            event="step$i"
            command=(2,-1,-1)
            parts=[(;kind="effect",mode="write",writes=collect(1:Int(i>1)))]
            plan=(;before,command,parts,status="forecast")
            initial=T.freeze_operator_judgment(monitor,plan)
            record=Dict{String,Any}("response_operator"=>plan,"operator_judgment"=>initial)
            isnothing(world) || (record["projection"]=world)
            @test isnothing(T.OnlineDriver.regulate_dispatch!(() -> nothing,record,monitor,repeat("d",64)))
            @test haskey(record,"projection")==!isnothing(world)
            @test get(record,"projection",nothing)===world && record["response_operator"]===plan
            frozen=record["operator_judgment"]
            @test !isnothing(frozen.projection)==(i==3)
            @test hasproperty(frozen,:regulation)
            check=T.settle_operator_judgment(frozen,(;event,status="supported",changed=Int(i>1)),
                (;event,before,windows=[]),Dict("id"=>2))
            T.observe_operator!(monitor,check)
            @test monitor.head==event
        end
    end
end
