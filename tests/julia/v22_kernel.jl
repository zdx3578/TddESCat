module V22KernelTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects

@testset "原生会话与证明域" begin
    identity=N.contract()
    version=A.ACTION_PROTOCOL
    @test identity["version"]==3 && identity["protocol"]==version
    @test A.ACTION_OPERATIONS[79]=="predicate_regions"
    @test identity["operations"]==collect(A.ACTION_OPERATIONS)
    for (i,name) in pairs(A.ACTION_OPERATIONS)
        low,high,slope,offset=A.ACTION_SHAPES[i]
        n=high==0 ? max(low,3) : high
        body=offset<0 ? "" : join(fill(-2,n*slope+offset),' ')*"\n"
        @test A.action_header(collect(codeunits("$n\n"*body)),name)==i
        request=IOBuffer()
        print(request,"$n\n",body)
        @test A.action_payload_bytes(name,request)==sizeof("$i $n\n"*body)
        @test_throws ErrorException A.action_header(collect(codeunits("$(low-1)\n"*body)),name)
        @test_throws ErrorException A.action_header(collect(codeunits("$n\n0 0 0 0 0 0 0 0 0 0 0 0 0\n")),name)
        if high!=0
            @test_throws ErrorException A.action_header(collect(codeunits("$(high+1)\n"*body)),name)
        end
    end
    @test A.action_header(collect(codeunits("1\n  3  2\t1 \r\n")),"round")==34
    @test_throws ErrorException A.action_header(collect(codeunits("1\n2   1 \n")),"round")
    @test A.action_header(collect(codeunits("0\n\n\n\n\n")),"finite")==8
    @test_throws ErrorException A.action_header(collect(codeunits("1\n1\n")),"extra")
    @test isnothing(A.ACTIVE_QUOTIENT[])
    @test isnothing(N.with_backend(()->A.ACTIVE_QUOTIENT[],nothing;frozen=true))
    @test_throws ErrorException N.with_backend(()->nothing,merge(identity,Dict("program"=>"old")))
    @test A.action_reply(split("factor $version 20 4 2 3 4"),"factor",20,4)==[3,4]
    @test A.action_reply(eachsplit(" \tfactor $version 20  4 0\n"),"factor",20,4)==Int[]
    typed=A.action_reply(eachsplit("factor $version 20 4 2\t-9  7\r\n"),"factor",20,4,Int32)
    @test typed isa Vector{Int32} && typed==[-9,7]
    for width in ("","-1","1","9223372036854775807","0 1","3 1 2","1 1 2")
        @test_throws ErrorException A.action_line("factor $version 20 4 $width","factor",20,4)
    end
    @test_throws ArgumentError A.action_reply(eachsplit("factor $version 20 4 1 z"),"factor",20,4)
    body=collect(-4096:4096)
    text="minima $version 20 4 $(length(body)) "*join(body," ") * "\n"
    @test A.action_line(text,"minima",20,4)==body
    for bad in ("factor $version 21 4 2 3 4","factor $version 20 3 2 3 4","projection $version 20 4 2 3 4",
                "factor $version 20 4 1 3 4","factor $(version-1) 20 4 2 3 4")
        @test_throws ErrorException A.action_reply(split(bad),"factor",20,4)
    end
    settings=T.TOML.parsefile(N.backend_file())
    @test_throws ErrorException A.with_action_kernel(_->nothing,
        settings["executable"],join(reverse(settings["package_roots"]),';'),identity["versions"])
    sessions=Int[]
    for _ in 1:2
        N.with_backend(identity) do
            w=N.CHANNEL[]
            @test w.kernel===A.ACTIVE_QUOTIENT[]
            @test A.Memory().quotient.worker===w.kernel
            push!(sessions,w.kernel.session)
            for body in ("0\n\n\n","2\n1 2 3\n","2\n1 2","2\n")
                raw=IOBuffer()
                print(raw,body)
                @test_throws ErrorException A.action_exchange(w.kernel,raw,"factor")
            end
            @test w.kernel.sequence==0
            @test N.projection([1,1,2],[1,2,2],[1,1,2]).failed==[1,1,0]
            N.with_backend(identity) do
                @test N.CHANNEL[]===w
                @test_throws ErrorException N.with_backend(()->nothing,nothing;frozen=true)
                x=A.quotient_factor!(w.kernel,[[1,2,2],[2,1,1]],[1,2,2])
                x.table[1]=99
                y=A.quotient_factor!(w.kernel,[[2,1,1]],[2,1,1])
                @test y.table[y.classes]==[2,1,1]
                @test w.kernel.sequence==2 && w.kernel.cache_hits==1
                @test A.quotient_factor!(w.kernel,[[2,1,1]],[1,1,2]).witness==(2,3)
                @test w.kernel.sequence==3
            end
        end
    end
    @test allunique(sessions)
    for (i,name) in pairs(A.ACTION_OPERATIONS)
        low,high,slope,offset=A.ACTION_SHAPES[i]
        n=high==0 ? max(low,3) : high
        body=offset<0 ? "" : join(fill(-2,n*slope+offset),' ')*"\n"
        @test A.action_header(collect(codeunits("$n\n"*body)),name)==i
        request=IOBuffer()
        print(request,"$n\n",body)
        @test A.action_payload_bytes(name,request)==sizeof("$i $n\n"*body)
        @test_throws ErrorException A.action_header(collect(codeunits("$(low-1)\n"*body)),name)
        @test_throws ErrorException A.action_header(collect(codeunits("$n\n0 0 0 0 0 0 0 0 0 0 0 0 0\n")),name)
        if high!=0
            @test_throws ErrorException A.action_header(collect(codeunits("$(high+1)\n"*body)),name)
        end
    end
    @test A.action_header(collect(codeunits("1\n  3  2\t1 \r\n")),"round")==34
    @test_throws ErrorException A.action_header(collect(codeunits("1\n2   1 \n")),"round")
    @test A.action_header(collect(codeunits("0\n\n\n\n\n")),"finite")==8
    @test_throws ErrorException A.action_header(collect(codeunits("1\n1\n")),"extra")
    @test isnothing(A.ACTIVE_QUOTIENT[])
    println("identity=",T.JSON.json(identity))
end

@testset "需要证明却缺查时拒发" begin
    simple=(;tests=[(;scope=:none,fragments=[])])
    role=(;tests=[(;scope=:bound,fragments=[nothing])])
    resource=(;tests=[(;scope=:replicated,fragments=[(;family=:measurement)])])
    check=T.dispatch_proofs(Dict(),nothing,"before",nothing)
    @test check(simple).admitted
    @test T.dispatch_proof_duties(role.tests)==(;role=true,resource=false)
    @test T.dispatch_proof_duties(resource.tests)==(;role=true,resource=true)
    @test !check(role).admitted && !check(resource).admitted
end
end
