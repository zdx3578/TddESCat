module V22KernelTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects

@testset "原生会话与证明域" begin
    identity=N.contract()
    @test identity["version"]==3 && identity["protocol"]==22
    @test identity["operations"]==collect(A.ACTION_OPERATIONS)
    @test isnothing(A.ACTIVE_QUOTIENT[])
    @test isnothing(N.with_backend(()->A.ACTIVE_QUOTIENT[],nothing;frozen=true))
    @test_throws ErrorException N.with_backend(()->nothing,merge(identity,Dict("program"=>"old")))
    for bad in ("factor 22 21 4 2 3 4","factor 22 20 3 2 3 4","projection 22 20 4 2 3 4",
                "factor 22 20 4 1 3 4","factor 21 20 4 2 3 4")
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
