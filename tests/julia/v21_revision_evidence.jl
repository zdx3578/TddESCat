module V21RevisionEvidence

using Test, TddESCat
const T=TddESCat

function mechanism(id,previous;feasible=true)
    effect=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[1,2],T.ColorCell[],false,
        nothing,T.CountDomain(),[(before=1,after=2,event="training")])
    T.advance_numeric!(effect.numeric,2)
    rule=T.JointMechanism(id,1,[effect],["lib"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    guard=T.GuardSearch(T.MotionPredicate[T.RecentAction(previous)],["training"],["excluded"],
        ["pending"],true,feasible,1)
    return T.ActiveMechanism(rule,guard,["counter"],["unknown"])
end

# Independent reference for all fields, using the original per-parent scan.
function reference!(syntax,pairs_to_check,checks,event_id,new_scene)
    revisions=Any[]
    for (prior,model) in pairs_to_check
        isnothing(prior) && continue
        T.active_id(prior)!=T.active_id(model) || continue
        parent=T.active_id(prior)
        rejected=[q.query_ref for q in checks if get(q,:definition_version,nothing)==parent &&
            q.status==:refuted && q.event==event_id]
        old=T.revision_evidence!(syntax,T.mechanism_meaning(prior))
        current=T.revision_evidence!(syntax,T.mechanism_meaning(model))
        push!(revisions,Dict("withdrawn"=>parent,"replacement"=>T.active_id(model),
            "parent_meaning"=>old.meaning,"replacement_meaning"=>current.meaning,
            "parent_semantics"=>old.digest,"replacement_semantics"=>current.digest,
            "refuted_queries"=>rejected,"domain_continuous"=>!new_scene,
            "restored"=>!prior.condition.feasible && model.condition.feasible,
            "event_ref"=>event_id,"counterexamples"=>model.counterexamples,
            "outstanding"=>[model.condition.unresolved;model.condition.excluded;model.unknown]))
    end
    return revisions
end

@testset "V21 按变更前版本分发同一回执的反例" begin
    a=mechanism("a",1;feasible=false)
    b=mechanism("b",1)
    prior,other=T.active_id(a),T.active_id(b)
    row(ver,ref;status=:refuted,event="now")=(;definition_version=ver,query_ref=ref,status,event)
    checks=NamedTuple[row(prior,"q2"),row(other,"r"),row(prior,"old";event="earlier"),
        row(prior,"ok";status=:supported),row("unrelated","foreign"),row(prior,"q1"),
        (;status=:refuted,event="now",query_ref="unversioned"),row(other,"open";status=:unknown),
        (;definition_version="foreign"),(;query_ref="no-verdict"),row(prior,"q2"),row(other,nothing)]
    unchanged=[(nothing,a),(b,b),(a,deepcopy(a))]
    changed=[(a,mechanism("a",2)),(b,mechanism("b",2)),(a,mechanism("a",3))]
    for new_scene in (false,true), event in ("now","absent")
        pairs_to_check=Iterators.flatten((unchanged,changed))
        old=T.RevisionSyntax()
        expected=reference!(old,pairs_to_check,checks,event,new_scene)
        syntax=T.RevisionSyntax()
        reads=Ref(0)
        counted=((reads[]+=1; q) for q in checks)
        actual=T.mechanism_revisions!(syntax,pairs_to_check,counted,event,new_scene)
        @test reads[]==length(checks)
        @test actual==expected
        @test T.JSON.json(actual)==T.JSON.json(expected)
        @test !isempty(syntax.terms) && syntax.terms==old.terms && syntax.canonical==old.canonical
        @test length(actual)==3
        @test actual[1]["refuted_queries"]==(event=="now" ? ["q2","q1","q2"] : [])
        @test actual[2]["refuted_queries"]==(event=="now" ? ["r",nothing] : [])
        @test actual[3]["refuted_queries"]!==actual[1]["refuted_queries"]
    end
    syntax=T.RevisionSyntax()
    unread=(error("unexpected check read") for _ in 1:1)
    @test isempty(T.mechanism_revisions!(syntax,unchanged,unread,"now",false))
    @test isempty(syntax.terms)
    @test T.mechanism_revisions!(syntax,changed,NamedTuple[],"now",false)==
        reference!(T.RevisionSyntax(),changed,NamedTuple[],"now",false)
    # Malformed rows still fail when a revised parent addresses them.
    for check in ((;definition_version=prior),(;definition_version=prior,status=:refuted))
        for implementation in (reference!,T.mechanism_revisions!)
            @test_throws FieldError implementation(T.RevisionSyntax(),changed,[check],"now",false)
        end
    end
end

@testset "推导不变的数值版本时不展开语法，任何真实反例仍走原核验" begin
    original=mechanism("a",1)
    f=only(original.rule.effects).numeric
    empty!(f.claims)
    key=(T.ScalarProgram(big(4),("role",)),(("color",3),))
    extra=(T.ScalarProgram(9),())
    f.claims[key]=(;answers=T.NumericHistory(Dict("training"=>:positive),true))
    f.claims[extra]=(;answers=Dict("training"=>:positive),cover_only=true)
    whole=2length(f.claims)
    function run(models)
        trace=T.ExecutionTrace("","test",ReentrantLock(),"","",0,0,Dict(),Dict())
        checks=[(;definition_version=T.active_id(original),status=:refuted,event="now",query_ref="q")]
        pairs=[(original,m) for m in models]
        syntax=T.RevisionSyntax()
        actual=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.mechanism_revisions!(syntax,pairs,checks,"now",false)
        end
        baseline=T.RevisionSyntax()
        expected=reference!(baseline,pairs,checks,"now",false)
        @test T.JSON.json(actual)==T.JSON.json(expected)
        @test syntax.terms==baseline.terms && syntax.canonical==baseline.canonical
        (;actual,counts=trace.counters)
    end
    shared=T.ActiveMechanism(original.rule,deepcopy(original.condition),String[],["unknown","other"])
    separate=deepcopy(original)
    push!(separate.condition.support,"more")
    push!(separate.counterexamples,"other")
    deep=only(separate.rule.effects).numeric
    deep.claims[extra]=(;answers=Dict("training"=>:outside))
    control=run([shared,separate])
    @test isempty(control.actual)
    @test control.counts["revision_unchanged_pairs"]==2
    @test control.counts["revision_shared_candidates"]==whole
    @test control.counts["revision_equal_candidates"]==whole
    @test get(control.counts,"revision_numeric_claims",0)==0
    @test get(control.counts,"revision_numeric_columns",0)==0
    @test get(control.counts,"revision_numeric_sorts",0)==0
    # A later observation must invalidate the earlier equality proof.
    deep.claims[key].answers["training"]=:counterexample
    @test length(run([shared,separate]).actual)==1
    deep.claims[key].answers["training"]=:positive
    @test isempty(run([shared,separate]).actual)
    # Scheduling an extra program does not create evidence for it. A new
    # qualifying answer or a different existing key must still be detected.
    larger=deepcopy(original)
    augmented=only(larger.rule.effects).numeric
    more=(T.ScalarProgram(11),())
    augmented.claims[more]=(;answers=Dict{String,Symbol}())
    result=run([larger])
    @test isempty(result.actual)
    @test result.counts["revision_unchanged_pairs"]==1
    @test result.counts["revision_equal_candidates"]==whole+1
    @test !isnothing(T.unchanged_revision_inputs!(T.RevisionReadings(),larger,original))
    augmented.claims[more].answers["training"]=:positive
    @test length(run([larger]).actual)==1
    @test isnothing(T.unchanged_revision_inputs!(T.RevisionReadings(),larger,original))
    augmented.claims[more].answers["training"]=:counterexample
    delete!(augmented.claims,key)
    augmented.claims[T.ScalarProgram(12),()]=(;answers=Dict{String,Symbol}())
    @test length(run([larger]).actual)==1
    # Guard alternatives and all positions inside a component are ordered.
    function alternatives()
        T.CompetingGuards([T.MotionPredicate[],T.MotionPredicate[T.HistorySuffix([4,6])],
            T.MotionPredicate[T.ComponentColor((1,2),[(0,0),(1,0),(1,1)],0x03)]])
    end
    left=deepcopy(original)
    left.condition.atoms[1]=alternatives()
    for change in (g->reverse!(g),
            g->reverse!(g[2][1].actions), g->reverse!(g[3][1].offsets),
            g->(g[3][1]=T.ComponentColor((2,2),g[3][1].offsets,0x03)),
            g->(g[3][1]=T.ComponentColor((1,2),g[3][1].offsets,0x04)),
            g->push!(g,T.MotionPredicate[]), g->empty!(g[3]))
        right=deepcopy(left)
        @test !isnothing(T.unchanged_revision_inputs!(T.RevisionReadings(),left,right))
        @test T.active_id(left)==T.active_id(right)
        change(right.condition.atoms[1].alternatives)
        @test T.active_id(left)!=T.active_id(right)
        @test isnothing(T.unchanged_revision_inputs!(T.RevisionReadings(),left,right))
        @test T.mechanism_revisions!(T.RevisionSyntax(),[(left,right)],(),"now",false)==
            reference!(T.RevisionSyntax(),[(left,right)],(),"now",false)
    end
    guard=original.condition
    incomplete=T.GuardSearch(guard.atoms,guard.support,guard.excluded,guard.unresolved,false,true,1)
    changed=[mechanism("a",1;feasible=false),mechanism("a",2),mechanism("b",1),
             T.ActiveMechanism(original.rule,incomplete,String[],String[])]
    # Keep cardinalities fixed while varying independent version inputs.
    for change in (
            (m,x)->push!(m.condition.origins,(;version="new-origin")),
            (m,x)->push!(m.meter_scopes,("meter",1)),
            (m,x)->(x.rows["training"].state.features["value"]=2),
            (m,x)->(x.rows["training"].state.slots["role"]=0),
            (m,x)->push!(x.rows["training"].reads,"new-source"),
            (m,x)->(x.rows["training"]=merge(x.rows["training"],(;phase=:initial))),
            (m,x)->(x.rows["training"]=merge(x.rows["training"],(;capacity=8))),
            (m,x)->(x.claims[key].answers["training"]=:counterexample),
            (m,x)->empty!(x.claims[key].answers.entries),
            (m,x)->(x.claims[extra]=merge(x.claims[extra],(;numeric_cover=("training",)))),
            (m,x)->(x.claims[key[1],(("color",4),)]=pop!(x.claims,key)),
            (m,x)->(x.claims[T.ScalarProgram(big(4),("other",)),key[2]]=pop!(x.claims,key)),
            (m,x)->(x.claims[T.ScalarProgram(big(5),("role",)),key[2]]=pop!(x.claims,key)),
            (m,x)->push!(m.rule.effects,deepcopy(only(m.rule.effects))),
            (m,x)->begin
                x.order[1]="renamed"
                x.rows["renamed"]=pop!(x.rows,"training")
            end)
        m=deepcopy(original)
        change(m,only(m.rule.effects).numeric)
        @test T.active_id(original)!=T.active_id(m)
        push!(changed,m)
    end
    result=run([shared;changed;separate])
    @test length(result.actual)==length(changed)
    @test all(item["refuted_queries"]==["q"] for item in result.actual)
    @test result.counts["revision_unchanged_pairs"]==2
    @test result.counts["revision_numeric_columns"]==2length(changed)+1
end

@testset "同宽守卫须逐字核实条件，保留各自的版本和含义原件" begin
    work=T.RevisionReadings()
    syntax=T.RevisionSyntax()
    conditions=Dict{String,T.RevisionConditionBytes}()
    model=mechanism("ordered",2)
    model.condition.atoms[1]=T.CompetingGuards([
        T.MotionPredicate[T.HistorySuffix([4,6]),T.RecentAction(6)],
        T.MotionPredicate[T.ComponentColor((2,3),[(0,0),(1,0),(2,1)],0x04)],
        T.MotionPredicate[T.TransientColor(0x02),T.DestinationColor(0x05)]])
    function publish(m)
        side=T.revision_side!(work,m)
        evidence=T.revision_side_evidence!(syntax,side,conditions,work)
        @test side.version==T.active_id(m)
        @test evidence.digest==T.mechanism_digest(m)
        @test T.JSON.json(evidence.meaning)==T.JSON.json(T.mechanism_meaning(m))
        (;side,evidence)
    end
    base=publish(model)
    peer=publish(deepcopy(model))
    @test !isnothing(base.side.guard)
    @test peer.side.guard===base.side.guard && work.guard_reuses==1
    @test peer.evidence.meaning.conditions!==base.evidence.meaning.conditions
    @test peer.evidence.meaning.numeric[1].slots!==base.evidence.meaning.numeric[1].slots
    @test base.side.guard.atoms!==model.condition.atoms
    for change in (g->reverse!(g[2][1].offsets),g->reverse!(g[1][1].actions),
                   g->(g[2][1]=T.ComponentColor((3,3),g[2][1].offsets,0x04)),
                   g->(g[2][1]=T.ComponentColor((3,3),g[2][1].offsets,0x03)),
                   g->(g[3][2]=T.DestinationColor(0x01)),
                   g->(g[3][1]=T.TransientColor(0x07)),
                   g->(g[1][2]=T.RecentAction(5)),g->reverse!(g[1]),g->reverse!(g))
        old=publish(model)
        change(only(model.condition.atoms).alternatives)
        next=publish(model)
        @test old.side.guard!==next.side.guard
        @test old.side.version!=next.side.version
        @test old.evidence.digest!=next.evidence.digest
    end
    only(model.condition.atoms).alternatives[2][1]=T.RelativeComponentColor((0,0),[(1,2)],0x01)
    @test isnothing(publish(model).side.guard)
    @test isnothing(publish(mechanism("other",3)).side.guard)
    @test isempty(T.RevisionReadings().guards)
end

end
