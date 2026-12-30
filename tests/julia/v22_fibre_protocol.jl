using Test
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const FILE=joinpath(@__DIR__,"../../docs/changelog/2026-12-29-认知能力自主构建/evidence/49-branch-identity.json")
const PROOF=[p["source"] for p in T.parse_json(read(FILE,String))["proofs"]]

N.with_backend(N.contract()) do
    @testset "original and frozen session contracts" begin
        old=Dict{String,Any}("common_action_version"=>T.COMMON_ACTION_VERSION)
        live=merge(old,Dict("fibre_invention_version"=>1))
        @test !haskey(T.cognitive_run_protocol(old,false),:fibre_invention_version)
        @test T.cognitive_run_protocol(live,false).fibre_invention_version===1
        @test T.cognitive_run_protocol(Dict("fibre_invention_version"=>0),true).fibre_invention_version===0
        @test_throws ErrorException T.cognitive_run_protocol(live,true)
        @test_throws ErrorException T.cognitive_run_protocol(Dict("fibre_invention_version"=>1),false)
        @test_throws ErrorException T.cognitive_run_protocol(merge(live,Dict("fibre_invention_version"=>true)),false)
    end
    @testset "frozen generator transfer into live reader discovery" begin
        N.begin_dispatch!()
        input=PROOF[1:2]
        k=T.OnlineKnowledge()
        @test T.revision_version(T.revision_history(k))==4
        grant=T.install_fibre_teachers!(k,input,64)
        @test grant.generation==1 && grant.term==Any[1,"0011",true,false]
        @test T.verify_revision_tasks(k)
        @test T.revision_version(T.revision_history(k))==8
        @test_throws ErrorException T.revision_history(k,7)
        @test_throws ArgumentError T.install_fibre_teachers!(k,input,64)
        @test_throws ArgumentError T.install_fibre_teachers!(T.OnlineKnowledge(),input,10)
        @test_throws ArgumentError T.install_fibre_teachers!(T.OnlineKnowledge(),[input[1],input[1]],64)
        for (key,value) in (("verified",input[1]["test"]),("through",1),("actual",999))
            bad=deepcopy(input)
            bad[1][key]=value
            @test_throws ArgumentError T.install_fibre_teachers!(T.OnlineKnowledge(),bad,64)
        end
        p=fill(UInt8(0),64,64)
        f=T.freeze_generated_methods(k,p,"start",(1,-1,-1),65)
        @test f.version==8
        @test f.fibre.source==grant.id && isempty(f.fibre.probes) && isempty(f.fibre.calls)
        @test T.check_method_permission(k.dependencies,f,"start",f.command)
        @test f==T.freeze_generated_methods(k,p,"start",(1,-1,-1),65)
        receipt=T.settle_generated_methods!(k,f,p,p,"e","e")
        @test isempty(receipt.fibre.uses) && isempty(receipt.fibre.revisions)
        @test T.verify_revision_tasks(k)
        saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        @test T.verify_revision_tasks(saved)
        @test T.freeze_generated_methods(saved,p,"e",(3,-1,-1),66)==
            T.freeze_generated_methods(k,p,"e",(3,-1,-1),66)
        T.invalidate_dependents!(saved.dependencies,[input[2]["test"]])
        @test grant.id in saved.dependencies.invalid
        @test isnothing(T.freeze_generated_methods(saved,p,"e",(3,-1,-1),66).fibre.source)
        @test_throws ErrorException T.check_method_permission(saved.dependencies,f,"start",f.command)
    end
end
