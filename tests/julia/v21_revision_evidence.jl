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

end
