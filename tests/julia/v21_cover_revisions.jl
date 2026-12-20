using Test,TddESCat

@testset "从有反例的独立删行历史归纳适用前提与修改方法" begin
    T=TddESCat
    function history(kind,prefix)
        roots=[(;id=prefix*string(i),reader=T.cover_reader(kind),rows=[[i],[i,i+1],[i+1]]) for i in 1:2]
        return T.deletion_trials(roots)
    end
    a=history(:all,"first-")
    b=history(:any,"second-")
    @test T.deletion_definition(filter(r->r.id=="first-1",a.trials)).status==:insufficient_roots
    direct=T.deletion_definition(a.trials)
    @test direct.status==:generated && direct.body.condition==(3,)
    @test isnothing(T.emit_deletion_rule(direct,T.cover_reader(:any)))
    meta=T.revise_deletion_method([a.trials;b.trials])
    @test meta.status==:generated && meta.initial.status==:missing_reader
    @test isnothing(T.emit_deletion_rule(merge(meta,(;definition="tamper")),T.cover_reader()))
    newrows=[[4,7],[4],[7,9],[4,7],[7,9,10]]
    solve(reader)=T.apply_deletion_rule(T.emit_deletion_rule(meta,reader),newrows)
    @test solve(T.cover_reader(:all)).kept==[2,3]
    @test solve(T.cover_reader(:any)).kept==[1,5]
    indexed=solve(T.cover_reader(:weighted))
    @test indexed.kept==indexed.recovery==collect(eachindex(newrows))
    unsorted=[[3,4,7],[4],[1],Int[],[4]]
    weighted=T.apply_deletion_rule(T.emit_deletion_rule(meta,T.cover_reader(:weighted)),unsorted)
    @test weighted.kept==weighted.recovery==[1,2,3,4,5] && weighted.unsatisfied==[4]
    @test length(solve(T.cover_reader(:count)).kept)==5
    @test solve(T.cover_reader(:all;threshold=2)).unsatisfied==[2]
    # Held-out thresholds, both polarities and multiplicity. Reconstruct the
    # selected rows, never send the old answer into the new generator.
    for kind in (:all,:any,:count,:weighted), t in 1:3
        reader=T.cover_reader(kind;threshold=t)
        rule=T.emit_deletion_rule(meta,reader)
        for bits in 0:255
            rows=[[k for k in 1:3 if isodd(j>>(k-1))] for j in 0:7 if isodd(bits>>j)]
            used=T.apply_deletion_rule(rule,rows)
            function correct(mask)
                ok=[count(j->isodd(mask>>(j-1)),r)>=t for r in rows]
                kind==:weighted && used.kept!=collect(eachindex(rows)) && return false
                return T.observe_rows(reader,ok)==T.observe_rows(reader,ok[used.kept])
            end
            @test all(correct,0:7)
        end
    end
    rule=T.emit_deletion_rule(direct,T.cover_reader())
    memo=T.CoverSolves()
    for bits in 0:255
        rows=[[k for k in 1:3 if isodd(j>>(k-1))] for j in 0:7 if isodd(bits>>j)]
        @test T.checked_cover_solve!(memo,rows,collect(eachindex(rows)),:learned,rule)==T.minimal_distinction_cover(rows)
    end
    needs=[(;action=Dict("id"=>i)) for i in 1:3]
    strategies=[(;event="held1",menu=[3]),(;event="held2",menu=[1,3])]
    generator=T.cover_generator(;solver=:learned,rule)
    baseline=T.discover_preservation(nothing,needs,strategies)
    learned=T.discover_preservation(nothing,needs,strategies;generator)
    @test baseline.result==learned.result && baseline.audit.paths==learned.audit.paths
    @test last(learned.audit.execution.calls).mode==:learned
    grammar=(;version=1,programs=[(;op=:different,outer=:all,inner=:any)],sources=["k1","k2"])
    knowledge=(;status=:generated,method=grammar,definition=T.response_digest(grammar))
    controls=T.compare_cover_revision(knowledge,direct,needs,strategies)
    @test controls.status==:equivalent
    @test [(a.updated,a.has_edit) for a in controls.arms]==[(false,false),(true,false),(false,true),(true,true)]
    @test all(r->r.mode==:original,controls.removed.execution.calls)
    @test T.compare_cover_revision(knowledge,direct,needs,strategies;max_work=1).status==:inconclusive
    @test_throws ArgumentError T.discover_preservation(nothing,needs,strategies;
        generator=T.cover_generator(;solver=:learned,rule=T.emit_deletion_rule(meta,T.cover_reader(:any))))
    if haskey(ENV,"TDDE_REVISION_CASES")
        T.atomic_json(ENV["TDDE_REVISION_CASES"],(;a,b,direct,meta,problem=(;needs,strategies),learned,controls))
    end
end
