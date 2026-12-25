module ProcessTermTest
using Test, TddESCat
const T=TddESCat
const A=T.AdjacentEffects
const P=A.ReadPort
const add=A.compose_read!
const data=A.ReadDatum
@testset "有类型的反统一、共享约束和分解" begin
    g=A.ReadGraph(P(:a,:site),P(:b,:site))
    h=A.ReadGraph(P(:x,:number),P(:y,:site),P(:z,:site))
    s=add(g,:equal_site,1,1)
    t=add(h,:equal_site,2,2)
    u=add(h,:equal_site,2,3)
    @test length(T.process_signature())==length(A.ReadCatalog)
    @test T.process_term(g,s).info.sort=="truth"
    @test T.process_abstraction(g,s,h,t).sorts==["site"]
    @test T.process_abstraction(g,s,h,u).sorts==["site","site"]
    @test isnothing(T.process_abstraction(g,1,h,1))
    @test_throws ArgumentError T.process_term(g,0)
    @test_throws ArgumentError T.process_term(g,s;limit=2)
end

@testset "维度从可执行子图恢复，时间权限来自必要端口" begin
    g=A.ReadGraph(P(:actual,:image,:after),P(:observed,:image),P(:command,:command),
        P(:projected,:image,:projected))
    click=add(g,:click,3)
    endpoint=add(g,:at,1,click)
    now=add(g,:at,2,click)
    future=add(g,:at,4,click)
    pre=UInt8[2 5; 3 4]
    values=Dict(:observed=>data(pre,:before,"prefix"),:command=>data((6,1,0),:before,"proposal"))
    for (id,phase) in ((click,:before),(now,:before),(future,:indexed),(endpoint,:after),(2,:before))
        d=T.process_dimension(:test,g,id)
        @test d.phase==phase
        @test (:predict in d.uses)==(phase!=:after)
        raw=T.canonical_bytes(T.dimension_material(d))
        clean=T.restore_dimension(T.parse_json(raw))
        h,r=T.compile_process_dimension(clean)
        @test h.kinds[r]==g.kinds[id]
        @test T.canonical_bytes(T.dimension_material(T.process_dimension(:test,h,r)))==raw
        if id==now
            @test length(h.ports)==2
            @test length(h.ops)==2
            @test A.evaluate_read(h,r,values).value==5
            values[:command]=data((6,0,1),:before,"new")
            @test A.evaluate_read(h,r,values).value==3
        elseif phase==:after
            values[:actual]=data(pre,:after,"receipt")
            @test_throws ArgumentError A.evaluate_read(h,r,values)
            @test A.evaluate_read(h,r,values;purpose=:verify).value==3
            contract=T.parse_json(raw)
            contract["uses"]=["predict","verify"]
            @test_throws ArgumentError T.compile_process_dimension(T.restore_dimension(contract))
        end
    end
end
end
