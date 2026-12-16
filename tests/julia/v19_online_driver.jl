using Test, TddESCat

@testset "在线调度隔离编译并解析所有服务" begin
    driver = TddESCat.OnlineDriver
    @test TddESCat.run_online_recorded! === driver.run_online_recorded!
    @test TddESCat.precompile_online_methods()
    # Check references inside local functions and optional paths too. A miss
    # would otherwise surface only after reaching the corresponding situation.
    missing = Set{Symbol}()
    function inspect(x)
        if x isa GlobalRef && x.mod===driver && !isdefined(driver,x.name)
            push!(missing,x.name)
        elseif x isa Expr
            foreach(inspect,x.args)
        elseif x isa Core.ReturnNode && isdefined(x,:val)
            inspect(x.val)
        end
    end
    seen = Set{Symbol}()
    table = Base.get_methodtable(first(methods(driver.run_online_recorded!)))
    Base.visit(table) do m
        m isa Method && m.module===driver && isdefined(m,:source) || return
        push!(seen,m.name)
        foreach(inspect,Base.uncompressed_ast(m).code)
    end
    @test :run_online_recorded! in seen
    @test isempty(missing)
end
