using Test, TddESCat

@testset "数值程序只共享实际读列，逐绑定保留作用域和上限" begin
    T=TddESCat
    work=T.ScalarWork("arithmetic")
    binding=(;work,action=(1,-1,-1),version="first",channel="quantity",capacity=9,port=1)
    other=merge(binding,(;version="second",channel="length",capacity=2,port=2))
    function frontier(name)
        f=T.ScalarFrontier()
        push!(f.order,name)
        f.rows[name]=(;reads=[name])
        term=T.ScalarProgram(0,("x",))
        for guard in ((),(("a",1),),(("b",2),))
            f.claims[(term,guard)]=(;answers=Dict(name=>:positive))
        end
        return f
    end
    function images(f,b,input,slots,features)
        state=(;slots,features)
        plain=T.numeric_images(f,state,input;upper=b.capacity)
        optimized=T.numeric_images(f,state,input;upper=b.capacity,scalar_binding=b)
        @test optimized==plain
        return optimized
    end
    left,right=frontier("a"),frontier("b")
    a=images(left,binding,5,Dict("x"=>4,"y"=>1),Dict("a"=>1))
    b=images(right,other,6,Dict("x"=>4,"y"=>2),Dict("a"=>2))
    @test length(a)==3 && length(b)==2
    @test all(r->r.value==4 && r.reads==["a"],a)
    @test all(r->isnothing(r.value) && r.reads==["b"],b)
    @test work.rows[2].source==1 && work.rows[2].result=="4"
    @test only(work.rows[2].values)==4
    images(left,binding,5,Dict("x"=>3),Dict("a"=>1))
    images(left,binding,5,Dict("y"=>2),Dict("a"=>1))
    images(right,other,6,Dict("y"=>2),Dict("b"=>2))
    @test isnothing(work.rows[3].source) && isnothing(work.rows[4].source)
    @test work.rows[5].source==4 && isnothing(work.rows[5].result)
    diff=T.ScalarProgram(5,("x",))
    @test T.scalar_read_columns(diff)==("x","")
    @test T.shared_scalar_value(binding,diff,3,Dict("x"=>7))==4
    @test T.shared_scalar_value(other,diff,7,Dict("x"=>3)) == -4
    @test T.shared_scalar_value(other,T.ScalarProgram(5,("y",)),3,Dict("y"=>7))==4
    @test T.shared_scalar_value(other,T.ScalarProgram(17),4,Dict())==1
    @test T.shared_scalar_value(binding,T.ScalarProgram(17),5,Dict())==1
    @test work.rows[10].source==9 && isempty(work.rows[10].values)
    @test T.scalar_work_snapshot(work).evaluations==7
    @test all(r->r.start_ns<=r.lookup_ns<=r.value_ns<=r.stop_ns,work.rows)
    @test all(r->isnothing(r.source) || r.lookup_ns==r.value_ns,work.rows)
    @test T.shared_scalar_value(binding,T.ScalarProgram(0,ntuple(_->"x",33)),0,Dict("x"=>2))==2
    @test work.bypassed==1 && length(work.rows)==10
    for i in 11:T.SCALAR_WORK_LIMIT+1
        T.shared_scalar_value(binding,T.ScalarProgram(0),i,Dict())
    end
    @test work.bypassed==2 && length(work.rows)==T.SCALAR_WORK_LIMIT
    fresh=T.ScalarWork("next")
    @test T.shared_scalar_value(merge(binding,(;work=fresh)),diff,3,Dict("x"=>7))==4
    @test isnothing(only(fresh.rows).source)
end
