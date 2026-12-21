using Test, TddESCat

@testset "预测前保全新拟合的关系证书，后续撤销不改写依据" begin
    T=TddESCat
    function relation(ink)
        sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"guard-reads",
            "sorts"=>[Dict{String,Any}("id"=>sort) for sort in ("Integer","Color","Boolean")],
            "operators"=>Dict{String,Any}[])
        program=T.render_term(T.relation_condition!(sig,4,ink;neighbor_count=1).term)
        entry=T.relation_definition(program,sig)
        proof=Dict{String,Any}("candidates"=>[Dict("entry"=>entry,"connectivity"=>4,"program"=>program)])
        return T.RelationPredicate([entry["stable_id"]],[program],sig,proof,T.semantic_hash(proof),
            Dict{String,Any}[],String[])
    end
    a,b,c=relation.(1:3)
    wrap=T.EffectPortPredicate(1,a)
    model(args...)=(;condition=(;atoms=collect(args)))
    active=[model(wrap,c)]
    observed=Dict(1=>model(b))
    knowledge=(;active,observed_conditions=observed)
    candidates=[Dict("relation_reads"=>[T.predicate_record(wrap),T.predicate_record(a)])]
    claims=[(;relation_reads=[(;certificate=b.certificate_sha)])]
    decision=Dict{String,Any}("candidates"=>candidates,"effect_declarations"=>claims)
    mktempdir() do root
        store=T.RunStore(root)
        directory=joinpath(root,"publication")
        @test T.freeze_relation_reads!(store,knowledge,decision)==sort([a.certificate_sha,b.certificate_sha])
        @test !isfile(joinpath(directory,"constructed",c.certificate_sha*".json"))
        @test isempty(T.current_learning_library(directory).snapshot.entries)
        empty!(active)
        empty!(observed)
        @test isempty(T.freeze_relation_reads!(store,knowledge,decision))
        for p in (a,b)
            @test T.guard_certificate_reader(directory)(p.certificate_sha)["certificate"]==p.certificate
        end
        candidates[1]["relation_reads"]=[T.predicate_record(c)]
        @test_throws ErrorException T.freeze_relation_reads!(store,knowledge,decision)
        observed[1]=model(c)
        c.certificate["candidates"][1]["connectivity"]=8
        @test_throws ErrorException T.freeze_relation_reads!(store,knowledge,decision)
        @test !isfile(joinpath(directory,"constructed",c.certificate_sha*".json"))
        candidates[1]["relation_reads"][1]["certificate_sha256"]="../invalid"
        @test_throws ErrorException T.freeze_relation_reads!(store,knowledge,decision)
    end
end
