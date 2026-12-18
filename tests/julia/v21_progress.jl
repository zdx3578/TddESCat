using Test, TddESCat

@testset "极小可分投影、反统一及竞争解释" begin
    T=TddESCat
    # Boolean relations only. These are column indices, not generated game steps.
    input(x,y,z)=(;remaining_sites=x,action=y,previous_action=z)
    cases = [(event=string(x,y,z), inputs=input(x,y,z), answer=x==1)
        for (x,y,z) in Iterators.product(0:1,0:1,0:1) if x==xor(y,z)]
    fit = T.induce_progress_rules(cases)
    @test fit.induction.status=="covered"
    @test [row.variable for row in fit.rules]==[:remaining_sites,(:action,:previous_action)]
    for rule in fit.induction.explanations
        @test length(rule.deletions)==length(rule.fields)
        for deletion in rule.deletions
            p,n=cases[deletion.positive_occurrence],cases[deletion.negative_occurrence]
            @test p.answer && !n.answer
            @test deletion.positive==p.event && deletion.negative==n.event
            @test [f for f in rule.fields if p.inputs[Symbol(f)]!=n.inputs[Symbol(f)]]==[deletion.field]
        end
    end
    for row in cases
        @test T.progress_forecast(fit.rules,row.inputs).judgment==(row.answer ? :progress : :enter_only)
    end
    crossed=T.progress_forecast(fit.rules,input(1,0,0))
    @test crossed.predictions==[:progress,:enter_only] && crossed.judgment==:unknown
    @test T.progress_forecast(fit.rules,input(1,0,2)).judgment==:unknown
    reversed=T.induce_progress_rules(reverse(cases))
    @test reversed.rules==fit.rules
    scoring=T.check_progress_holdout(crossed,fit.samples,"crossed",:enter_only)
    @test scoring.status==:unresolved && [r.status for r in scoring.alternatives]==[:refuted,:supported]
    @test !scoring.independent_intervention
    @test T.check_progress_holdout(crossed,fit.samples,first(fit.samples),:enter_only).status==:overlap
    @test T.check_progress_holdout(crossed,fit.samples,"crossed",:unknown).status==:unobserved
    excluded=T.check_progress_holdout(crossed,fit.samples,"crossed",:progress;exclusion=:changed_binding)
    @test !excluded.comparable && all(c->c.status==:changed_binding,excluded.alternatives)

    parity=vec([(event=string(x,y,z), inputs=input(x,y,z), answer=isodd(x+y+z))
        for (x,y,z) in Iterators.product(0:1,0:1,0:1)])
    triple=T.induce_progress_rules(parity)
    @test only(triple.rules).variable==T.PROGRESS_VARIABLES
    @test length(only(triple.induction.explanations).deletions)==3
    @test length(only(triple.rules).rows)==length(parity)
    @test T.progress_forecast(triple.rules,input(0,0,2)).judgment==:unknown
    contradiction=merge(first(parity),(event="collision",answer=true))
    conflict=T.induce_progress_rules([parity;contradiction])
    @test conflict.induction.status=="unseparated" && isempty(conflict.rules)
    @test conflict.induction.conflict.positive=="collision" && conflict.induction.conflict.same_action
    @test T.induce_progress_rules([first(parity)]).induction.status=="no_progress"
    @test_throws ArgumentError T.induce_progress_rules(cases;fields=(:action,:answer))
    @test_throws ArgumentError T.induce_progress_rules(cases;fields=(:action,:action))
    @test_throws ArgumentError T.induce_progress_rules([(;inputs=(action=0,),answer=true,event="a")])
    @test isnothing(T.fit_progress_relations(T.ContactSample[]).model)
end

@testset "共同参数回代保持动作角色相等和计量类型" begin
    T=TddESCat
    rows=[(;inputs=(;remaining_sites=x,action=x,previous_action=x),answer=true,event=string(x)) for x in 1:3]
    fit=T.induce_progress_rules(rows)
    pattern=fit.induction.template
    @test isempty(fit.rules) && fit.induction.status=="no_contrast"
    @test [item.slot for item in pattern.slots]==[1,2,2]
    for occurrence in pattern.instances
        source=rows[occurrence.occurrence]
        @test occurrence.event==source.event
        @test all(occurrence.arguments[row.slot]==source.inputs[Symbol(row.field)] for row in pattern.slots)
    end
end

@testset "原生归档的已结算前缀冻结与后续公开读数核对" begin
    T=TddESCat
    evidence=joinpath(@__DIR__,"..","..","docs","changelog")
    archive=T.read_json(joinpath(evidence,"2026-11-26-跨玩法泛化与统一关系闭环","evidence","policy-input-audit.json"))
    ledger=T.read_json(joinpath(evidence,"2026-11-25-自主学习通关","evidence","11-relation-goal-verification.json"))["learned_progress_relation"]
    rows=reduce(vcat,archive["episodes"])
    # Only the already recorded count is available. Do not fill unknown actions.
    columns=(:remaining_sites,)
    cases=[(;event=r["event"],inputs=(remaining_sites=Int(r["input"]),),answer=r["kind"]=="advance") for r in rows[1:end-1]]
    prior=T.induce_progress_rules(cases[1:end-1];fields=columns)
    @test prior.induction.status=="no_contrast"
    negative=last(cases)
    @test last(split(negative.event,'-'))=="c000000429" && ledger["c000000429"]["observed"]=="entered"
    @test string(T.progress_forecast(prior.rules,negative.inputs).judgment)==ledger["c000000429"]["predicted"]=="unknown"
    frozen=T.induce_progress_rules(cases;fields=columns)
    @test only(frozen.rules).variable==:remaining_sites
    @test only(frozen.rules).rows==[(1,true),(2,false)]
    deletion=only(only(frozen.induction.explanations).deletions)
    @test deletion.negative==negative.event && isnothing(deletion.same_action)
    @test maximum(row["proof"] for row in rows[1:end-1])<last(rows)["event"]
    forecast=T.progress_forecast(frozen.rules,(remaining_sites=Int(last(rows)["input"]),))
    ref=last(rows)["event"]
    @test ref ∉ frozen.samples && last(split(ref,'-'))=="c000000498"
    reported=ledger["c000000498"]
    @test string(forecast.judgment)==reported["predicted"]=="progress"
    @test reported["remaining"]==last(rows)["input"] && last(rows)["kind"]=="advance"
    settled=T.check_progress_holdout(forecast,frozen.samples,ref,Symbol(reported["observed"]))
    @test settled.status==:supported && settled.comparable && !settled.independent_intervention
end
