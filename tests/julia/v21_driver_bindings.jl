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
    for name in names(driver;all=true)
        isdefined(driver,name) || continue
        f=getfield(driver,name)
        f isa Function || continue
        for m in methods(f)
            m.module===driver || continue
            push!(scanned,m.name)
            foreach(inspect,Base.uncompressed_ast(m).code)
        end
    end
    @test :run_traced! in scanned
    @test isempty(missing)
    @test driver.PREFIX_HISTORY_VERSION===TddESCat.PREFIX_HISTORY_VERSION
end
