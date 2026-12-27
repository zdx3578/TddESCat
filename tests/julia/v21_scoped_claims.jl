using TddESCat, Test

@testset "逐用途派发只冻结真正读取的证明，保留同题多用途" begin
    T=TddESCat
    action=Dict("id"=>6,"x"=>5,"y"=>12)
    paths=[(definition="d",question="p",evidence="other"),(definition="absent",question="p",evidence="unused")]
    q=(query_ref="q",definition="rule",definition_version="v",qualification="qualification",
        action,window=:final,phase=-1,port=1,semantics=:sufficient,
        qualification_origin=(question="p",evidence="main",ancestor_evidence=paths),output_reads=[(definition="d",)])
    control=(scope="target",grant=(event="old",),ports=[(query="q",)])
    c=(question="one",queries=["q"],source=:effect_discrimination,control_use=control)
    a=(question="one",query_ref="q",kind=:effect)
    m=(query="q",definition="d",question="p",proof="main",methods=["method"])
    uses=T.freeze_scoped_uses([q,q],[c],[a],[m])
    @test uses.services==[(reader="one",roles=["service","accompanying","experiment","control"],target="target",queries=1)]
    @test length(uses.constructed)==9
    @test Set(r.proof for r in uses.constructed)==Set(["main","other"])
    @test allunique(r.id for r in uses.constructed)
    @test only(filter(r->r.purpose=="method_evaluation",uses.constructed)).proof=="main"
    @test all(r->(r.purpose=="control")==!isnothing(r.target),uses.constructed)
    @test T.freeze_scoped_uses([q],[c],[a,a],[m,m])==uses
    @test_throws ErrorException T.freeze_scoped_uses([q],[],[a],[])
    @test_throws ErrorException T.freeze_scoped_uses([q],[c,c],[a],[])
    large=(question="many",source=:experiment,queries=string.(1:20000))
    compact=T.freeze_scoped_uses([], [large],[],[])
    @test isempty(compact.constructed) && only(compact.services).queries==20000
    @test sizeof(T.JSON.json(compact))<200
    dispatch=Dict{String,Any}("scoped_uses"=>uses,"scoped_use_version"=>1)
    ticket=T.receipt_dispatch_inputs(dispatch,"hash","before",nothing,
        (;action,source=:effect_discrimination,question="one",control=true))
    @test ticket.decision_record==dispatch
end

@testset "批量结算保留反例、用途差异、撤证和恢复" begin
    T=TddESCat
    action=Dict("id"=>3)
    origin=(question="task",evidence="proof-1",ancestor_evidence=[
        (definition="expr",question="task",evidence="proof-2")])
    query=(query_ref="q",definition="rule",definition_version="v",qualification="qualification",
        before_ref="b",action,window=:final,phase=-1,port=1,semantics=:sufficient,holds=true,
        guard="proven",reads=["old","b"],qualification_origin=origin,output_reads=[(definition="expr",)])
    control=(scope="goal",grant=(event="admitted",),ports=[(query="q",)])
    contract=(question="one",queries=["q"],source=:public_goal,control_use=control)
    adopted=(question="one",query_ref="q",kind=:effect)
    reading=T.freeze_scoped_uses([query],[contract],[adopted],[])
    decision=Dict{String,Any}("scoped_uses"=>reading,"adopted_proofs"=>[adopted],"scoped_use_version"=>2)
    event=Dict{String,Any}("event_id"=>"a","before_ref"=>"b","response_blob"=>"bytes","action"=>action,
        "sequence"=>3,"completion"=>"confirmed")
    check=(;query_ref="q",status=:supported,event="a")
    settlement=(event="a",questions=[(question="one",event="a",queries=["q"],status=:resolved)])
    answer=(scope="goal",status=:refuted,source_outside=true,participation=:dispatch,
        scope_conflict=false,grant=control.grant,event="a")
    component=(scope="goal",event="a",question="one",continuation_status=:withdrawn)
    groups=Dict("a"=>"first","old"=>"training","z"=>"second")
    knowledge=T.OnlineKnowledge()
    function confirm(k,e,answers,components,checks;g=groups)
        result=merge(settlement,(event=e["event_id"],questions=[
            merge(only(settlement.questions),(event=e["event_id"],))]))
        T.settle_scoped_uses!(k,decision,[contract],[query],checks,e,g,result,Dict("one"=>answers),[components])
    end
    @test isnothing(T.check_scoped_permission(knowledge.dependencies,decision))
    @test_throws TypeError T.dispatch_cognitive_action!(nothing,nothing,nothing,nothing,nothing,nothing,nothing,nothing;
        frozen=reading,commit=identity)
    first_read=confirm(knowledge,event,answer,component,[check])
    @test_throws ErrorException T.check_scoped_permission(knowledge.dependencies,decision)
    rechecked=T.attach_scoped_history!(copy(decision),knowledge.dependencies)
    @test_throws ErrorException T.check_scoped_permission(knowledge.dependencies,rechecked)
    @test length(first_read.facts)==6 && length(first_read.updates)==3
    @test count(r->r.judgment.status==:supported,first_read.updates)==2
    @test only(r.revision for r in first_read.updates if !isnothing(r.revision)).purpose=="control"
    @test all(r->length(r.judgment.support)<=1,first_read.updates)
    @test T.scoped_qualified(knowledge.dependencies,query)
    d=(;owner=:public_goal,action,target=(;),ports=[(kind=:effect,definition="rule")])
    issued=merge(control,(;definition=d,scope=T.response_digest(d)))
    chosen=(;question="one",source=:public_goal,action,control=true)
    function precheck(index)
        item=(;action,forecasts=[(;claims=[query])])
        T.control_preflight(issued,chosen,item,nothing,(before_ref="b",cutoff=3),_->nothing;index)
    end
    @test isnothing(precheck(knowledge.dependencies))
    isolated=deepcopy(knowledge)
    denied=T.scoped_claim_scope(query,"control","one",issued.scope)
    f=only(r for r in first_read.facts if r.proof=="proof-1" && r.purpose=="control")
    T.publish_scoped_facts!(isolated,[(fact=merge(f,(id="blocked",scope=denied)),reads=["a","proof-1"])])
    @test precheck(isolated.dependencies)==:scoped_control_refuted
    @test T.scoped_qualified(isolated.dependencies,query)
    T.invalidate_dependents!(isolated.dependencies,["proof-1"])
    @test precheck(isolated.dependencies)==:scoped_prediction_unavailable
    @test isnothing(precheck(knowledge.dependencies))
    n=length(knowledge.dependencies.owners)
    @test confirm(knowledge,event,answer,component,[check])==first_read
    @test length(knowledge.dependencies.owners)==n
    @test_throws ErrorException confirm(knowledge,event,answer,component,[merge(check,(status=:refuted,))])
    @test_throws ErrorException confirm(knowledge,event,merge(answer,(status=:supported,)),component,[check])
    @test_throws ErrorException confirm(knowledge,merge(event,Dict("response_blob"=>"other")),answer,component,[check])
    @test_throws ErrorException confirm(knowledge,merge(event,Dict("sequence"=>9)),answer,component,[check])
    @test_throws ErrorException confirm(knowledge,merge(event,Dict("completion"=>"sent")),answer,component,[check])
    scoped=only(r for r in first_read.facts if r.purpose=="prediction" && r.proof=="proof-1")
    snapshot=deepcopy(knowledge)
    T.invalidate_dependents!(knowledge.dependencies,["proof-1"])
    @test T.current_scoped_claim(knowledge.dependencies,scoped.scope).proofs==["proof-2"]
    @test !T.scoped_qualified(knowledge.dependencies,query)
    @test T.scoped_qualified(knowledge.dependencies,merge(query,(qualification_origin=(question="task",evidence="proof-2"),)))
    @test T.current_scoped_claim(snapshot.dependencies,scoped.scope).proofs==["proof-1","proof-2"]
    next_event=merge(event,Dict("event_id"=>"z","sequence"=>7))
    prior=T.scoped_prior_reads(snapshot.dependencies,reading)
    @test length(prior)==3 && all(r->length(r.sources)==2,prior)
    @test isempty(T.scoped_prior_reads(T.DependencyIndex(),reading))
    @test T.attach_scoped_history!(copy(decision),snapshot.dependencies)["scoped_history"]==prior
    selected=only(e for e in reading.constructed if e.proof=="proof-1" && e.purpose=="prediction")
    @test T.scoped_withdrawal("3/"*selected.id)==(sequence=3,use=selected.id)
    @test_throws ArgumentError T.scoped_withdrawal("3/"*selected.id*"f")
    @test_throws ArgumentError T.scoped_withdrawal("0/"*selected.id)
    unlicensed=T.OnlineKnowledge()
    function shifted(k,selector)
        T.settle_scoped_uses!(k,decision,[contract],[query],[check],event,groups,settlement,
            Dict("one"=>answer),[component];withdrawal=selector)
    end
    changed=shifted(unlicensed,"3/"*selected.id)
    @test changed.facts==first_read.facts && changed.withdraw==scoped.id
    @test_throws ErrorException shifted(unlicensed,nothing)
    @test shifted(unlicensed,"3/"*selected.id)==changed
    @test T.current_scoped_claim(unlicensed.dependencies,scoped.scope).proofs==["proof-2"]
    @test T.current_scoped_claim(snapshot.dependencies,scoped.scope).proofs==["proof-1","proof-2"]
    @test T.scoped_prior_reads(unlicensed.dependencies,reading)!=prior
    @test count(r->r.id in unlicensed.dependencies.invalid,first_read.facts)==1
    @test shifted(T.OnlineKnowledge(),"5/"*selected.id)==first_read
    @test_throws ErrorException shifted(T.OnlineKnowledge(),"3/"*repeat("e",64))
    verdict=T.scoped_verdict(first_read,event)
    @test verdict.classification==:requires_revision
    @test T.scoped_verdict(T.parse_json(T.JSON.json(first_read)),event)==verdict
    @test_throws ErrorException T.scoped_verdict(first_read,next_event)
    public_record=T.parse_json(T.JSON.json(decision))
    @test T.check_scoped_dispatch(public_record,decision)==2
    @test_throws ErrorException T.check_scoped_dispatch(public_record,delete!(copy(decision),"scoped_uses"))
    @test_throws ErrorException T.check_scoped_dispatch(public_record,merge(decision,Dict("scoped_use_version"=>1)))
    @test_throws ErrorException T.check_scoped_dispatch(public_record,merge(decision,Dict("scoped_history"=>prior)))
    reopened=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(unlicensed.dependencies))))
    @test T.scoped_prior_reads(reopened,reading)==T.scoped_prior_reads(unlicensed.dependencies,reading)
    @test T.current_scoped_claim(reopened,scoped.scope).proofs==["proof-2"]
    mktempdir() do base
        T.with_run(joinpath(base,"record")) do store
            name="c000000003.json"
            dp=T.store_path(store,"decisions",name)
            cp=T.store_path(store,"checks",name)
            T.atomic_json(dp,decision)
            seal=Dict("decision_sha256"=>T.content_hash_file(dp))
            paid=merge(event,Dict("command_ref"=>"c000000003","dispatch"=>seal))
            k=T.OnlineKnowledge()
            evidence=confirm(k,paid,answer,component,[check])
            T.atomic_json(cp,Dict("event_ref"=>"a","scoped_settlement"=>evidence))
            closure=(verdicts=Dict{String,Any}(),unfinished=Dict("a"=>true))
            state=(knowledge=k,service=(receipts=Set(["a"]),),intervention_closure=closure)
            sources=[(;event=paid)]
            verify()=T.verify_scoped_prefix(store,state,sources,3;frozen=false)
            @test verify()==1
            proof=(;check=T.content_hash_file(cp),decision=seal["decision_sha256"],scoped=T.scoped_verdict(evidence,paid))
            closure.verdicts["a"]=(proof=T.write_blob(store,codeunits(T.JSON.json(proof))),)
            empty!(closure.unfinished)
            @test verify()==1
            @test_throws ErrorException T.verify_scoped_prefix(store,state,[sources;sources],3;frozen=false)
            delete!(k.dependencies.readers["a"],scoped.id)
            @test_throws ErrorException verify()
            push!(k.dependencies.readers["a"],scoped.id)
            T.atomic_json(cp,Dict("event_ref"=>"a","scoped_settlement"=>first_read))
            @test_throws ErrorException verify()
        end
    end
    second_read=confirm(snapshot,next_event,merge(answer,(event="z",status=:supported)),
        merge(component,(event="z",continuation_status=:pending)),[merge(check,(event="z",status=:refuted))])
    @test !T.scoped_qualified(snapshot.dependencies,query)
    @test only(r.revision for r in second_read.updates if r.scope==scoped.scope).since==7
    @test T.current_scoped_claim(snapshot.dependencies,scoped.scope).status==:conflict
    @test all(r->r.outcome==:awaiting_successor,filter(r->r.purpose=="control",second_read.facts))
    material=[first_read.facts;second_read.facts]
    for scope in unique(r.scope for r in material)
        facts=filter(r->r.scope==scope,material)
        @test T.reduce_scoped_facts(facts)==T.reduce_scoped_facts(reverse(facts))==
            T.reduce_scoped_facts([facts;facts])==T.current_scoped_claim(snapshot.dependencies,scope)
    end
    @test_throws ErrorException T.reduce_scoped_facts([scoped,merge(scoped,(outcome=:refuted,))])
    decision["construction_use_lineage"]=[(query="q",definition="expr",question="task",proof="proof-1")]
    absent_proof=confirm(T.OnlineKnowledge(),event,answer,component,[check])
    @test all(r->r.eligible==(r.proof=="proof-2"),absent_proof.facts)
    delete!(decision,"construction_use_lineage")
    absent=confirm(T.OnlineKnowledge(),event,answer,component,NamedTuple[])
    @test all(r->r.outcome==:unread,filter(r->r.purpose=="prediction",absent.facts))
    dependent=confirm(T.OnlineKnowledge(),event,answer,component,[check];g=Dict("a"=>"g","old"=>"g"))
    @test all(r->!r.eligible,dependent.facts) && all(r->r.judgment.status==:unresolved,dependent.updates)
    if !isempty(ARGS) || haskey(ENV,"TDDE_SCOPED_EXAMPLE")
        output=isempty(ARGS) ? ENV["TDDE_SCOPED_EXAMPLE"] : only(ARGS)
        T.atomic_json(output,(;query,action,contract,adopted,reading,event,check,answer,component,
            settlement,groups,first_read,next_event,second_read,prior,verdict,changed,selected))
    end
end
