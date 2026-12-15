using Test, TddESCat

@testset "守卫预测二次读取时保留关系依赖和独立的计数回执" begin
    T=TddESCat
    for count in (nothing,1)
        signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"guard-reads",
            "sorts"=>[Dict{String,Any}("id"=>sort) for sort in ("Integer","Color","Boolean")],
            "operators"=>Dict{String,Any}[])
        condition=T.relation_condition!(signature,4,2;neighbor_count=count)
        program=T.render_term(condition.term)
        entry=T.relation_definition(program,signature)
        record=Dict{String,Any}("entry"=>entry,"connectivity"=>4,"program"=>program)
        proof=Dict{String,Any}("candidates"=>[record])
        id=entry["stable_id"]
        guard=T.RelationPredicate([id],[program],signature,proof,T.semantic_hash(proof),Dict{String,Any}[],String[])
        frame=UInt8[1 2; 0 0]
        source=T.GuardQueryFrame("frame",frame)
        fragment=(family=:selection,basis=T.ColorCell[(0,0,1)])
        mktempdir() do dir
            store=T.RunStore(dir)
            capture=T.OperationReceipts((;store,before_ref="frame"),ReentrantLock(),Dict(),Set())
            T.with_compression_run(store) do _
                Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                    predict()=only(T.effect_guard_predictions([guard],[fragment],frame,();source,default=1))
                    initial=predict()
                    observed=only(values(source.bindings))
                    memo=only(values(observed.predictions))
                    @test memo.reads isa typeof(observed.context.reads)
                    @test !isempty(memo.reads)
                    empty!(observed.context.reads)
                    repeated=predict()
                    @test only(repeated.relations).truth==only(initial.relations).truth=="proven"
                    @test all(haskey(observed.context.reads,k) for k in keys(memo.reads))
                    if !isnothing(count)
                        @test length(only(repeated.relations).count_reads)==1
                    end
                end
            end
        end
    end
end
