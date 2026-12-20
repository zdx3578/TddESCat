using Test,TddESCat

@testset "冻结提议经普通提交领取一次，断点、撤证与重结算分离" begin
    T=TddESCat
    wire(x)=T.parse_json(T.JSON.json(x))
    function sample(event)
        rows=[[1],[1,2],[2]]
        return (;event,reads=["before-"*event],receipt=(;phase=1),family="count_decoder",
            proof=T.minimal_distinction_cover(rows),pairs=[[(0,Int(i in r)) for i in 1:2] for r in rows])
    end
    sources=[sample("a"),sample("b")]
    scope=(;game="scope",window="w",revision=false,cutoff="end")
    groups=Dict(x=>x for x in ["a","b","before-a","before-b"])
    inputs=wire(sources)
    p=T.propose_cover_revision(inputs,groups,scope)
    @test p.status==:proposed && p.permission==:comparison
    shared=merge(groups,Dict("before-a"=>"before-b"))
    @test T.propose_cover_revision(inputs,shared,scope).status==:insufficient_roots
    @test T.propose_cover_revision(inputs,Dict{String,String}(),scope).status==:insufficient_roots
    generator=(;version=2,parent=T.cover_generator().definition,proposal=p,probe=(;status=:missing_knowledge))
    record=wire((;id="w",game="scope",phase="settled",frozen=false,source_sequence=5,raw_cutoff="end",
        revision=false,cognition=(;open=Dict()),discovery=(;version=5,sources,generator,learning="insufficient_sources"),
        interventions=[],previous_record=nothing))
    @test T.verify_cover_proposal(record,groups,Set(),"scope")==:comparison
    legacy=deepcopy(record)
    legacy["discovery"]["generator"]["version"]=1
    @test T.verify_cover_proposal(legacy,groups,Set(),"scope")==:ineligible
    function repeated_sample(event,column)
        rows=fill([column],15)
        return (;event,reads=["before-"*event],receipt=(;phase=1),family="numeric_guard",
            proof=T.minimal_distinction_cover(rows),pairs=[[(0,1)] for r in rows])
    end
    copies=wire([repeated_sample("a",1),repeated_sample("b",1)])
    rpt=T.propose_cover_revision(copies,groups,scope)
    @test rpt.status==:proposed && rpt.child.body.rule.scope==:equal_rows
    @test rpt.evidence.work==4 && all(r->r.accepted || r.counterexample==[],rpt.evidence.trials)
    @test T.propose_cover_revision(copies,shared,scope).status==:insufficient_roots
    same=deepcopy(record)
    same["discovery"]["sources"]=copies
    same["discovery"]["generator"]["proposal"]=wire(rpt)
    @test T.verify_cover_proposal(same,groups,Set(),"scope")==:comparison
    @test T.verify_cover_proposal(same,groups,Set(["before-b"]),"scope")==:withdrawn
    rows=[[1,2],[1],[1],[2],[1,2]]
    reduced=T.apply_deletion_rule(rpt.child.body.rule,rows)
    @test reduced.kept==[2,4,1] && reduced.recovery==[3,1,1,2,3]
    memo=T.CoverSolves()
    answer=T.checked_cover_solve!(memo,rows,collect(1:5),:learned,rpt.child.body.rule)
    @test answer==T.minimal_distinction_cover(rows)
    @test only(memo.receipts).minima==[[1],[2],[1,2]]
    for field in ("frozen","revision")
        r=merge(record,Dict(field=>true))
        @test T.verify_cover_proposal(r,groups,Set(),"scope")!=:comparison
    end
    @test T.verify_cover_proposal(record,groups,Set(["before-a"]),"scope")==:withdrawn
    @test T.verify_cover_proposal(record,groups,Set(),"other")==:ineligible
    stale=deepcopy(record)
    stale["discovery"]["generator"]["proposal"]["parent"]="old"
    @test T.verify_cover_proposal(stale,groups,Set(),"scope")==:stale_parent
    changed=deepcopy(record)
    changed["discovery"]["generator"]["proposal"]["evidence"]["trials"][1]["keep"]=2
    @test T.verify_cover_proposal(changed,groups,Set(),"scope")==:invalid_proof
    event=wire((;event_id="fresh",action=(;id=1),sequence=6,version_refs=(;game="scope")))
    ledger=Dict{String,String}()
    load(ref)=record
    stage(l,invalid=Set())=T.stage_cover_revisions(load,l,"ref",event,groups,invalid)
    held=stage(ledger)
    @test isempty(ledger) && only(held.results).status==:comparison
    @test only(T.current_cover_revisions(held.next,Set())).claim["id"]==p.id
    @test isempty(T.current_cover_revisions(held.next,Set(["before-a"])))
    @test isempty(stage(held.next).results)
    @test only(stage(held.next,Set(["a"])).results).status==:withdrawn
    retired=stage(held.next,Set(["a"])).next
    @test isempty(T.current_cover_revisions(retired,Set()))
    replaced=deepcopy(record)
    replaced["revision"]=true
    replaced["previous_record"]="ref"
    delete!(replaced["discovery"],"generator")
    superseded=T.stage_cover_revisions(id->id=="ref" ? record : replaced,ledger,"new",event,groups,Set())
    @test only(superseded.results).status==:superseded
    mktempdir() do dir
        store=T.RunStore(dir)
        ref=T.write_blob(store,codeunits(T.JSON.json(record)))
        previous=Dict("self_diagnosis"=>Dict("record"=>ref))
        state=(;generator=ledger,knowledge=(;dependencies=T.DependencyIndex()),confirmations=(;seen=groups))
        run=(;state,recursive_discovery_version=7,enforce_ordinary_closure=true)
        progress=(;open=Dict(),closed=[(;event="fresh")])
        claim(r=run,e=event,phase="settled",pr=progress)=T.generator_transaction(store,e,phase,previous,(;run=r),pr)
        @test isnothing(claim())
        Base.ScopedValues.with(T.GENERATOR_SETTLEMENT=>"fresh") do
            @test isnothing(claim(merge(run,(;enforce_ordinary_closure=false))))
            @test isnothing(claim(merge(run,(;diagnosis_final=true))))
            @test isnothing(claim(run,event,"dispatch"))
            @test isnothing(claim(run,event,"settled",merge(progress,(;closed=[]))))
            @test isnothing(claim(run,merge(event,Dict("action"=>Dict("id"=>0)))))
            first=claim()
            @test only(first.receipt.results).status==:comparison && isempty(ledger)
            @test claim().receipt==first.receipt
            epoch=T.CognitiveEpoch()
            node=T.pack_cognition((;run=(;state=(;generator=first.next),ticket=nothing));epoch)
            restored=T.unpack_cognition(wire((;schema_version=1,epoch.types,epoch.nodes,node.root)))
            after=restored.run.state.generator
            @test after==first.next && isempty(ledger)
            @test isnothing(claim(merge(run,(state=merge(state,(generator=after,)),))))
        end
    end
    if haskey(ENV,"TDDE_PUBLICATION_CASES")
        T.atomic_json(ENV["TDDE_PUBLICATION_CASES"],(;record,groups,same,claimed=held.next,held.results,
            retired,withdrawals=stage(held.next,Set(["a"])).results))
    end
end
