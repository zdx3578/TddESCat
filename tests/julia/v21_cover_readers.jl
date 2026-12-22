using Test, TddESCat

@testset "已实用的删行父本由真实量词产生新读者，隔窗试用、撤证与恢复" begin
    T=TddESCat
    wire(x)=T.parse_json(T.JSON.json(x))
    derive=get(ENV,"TDDE_TEST_DERIVE_FOLD","0")=="1"
    groups=Dict{String,String}()
    records=Dict{String,Any}()
    receipts=NamedTuple[]
    load(ref)=records[ref]
    function source(event,n)
        groups[event]=event
        groups["pre-"*event]="pre-"*event
        family=n==0 ? "count_decoder" : "numeric_guard"
        rows=n==0 ? [[1],[2]] : [[2] for _ in 1:n]
        m=(;event,family,reads=["pre-"*event],receipt=(;phase=1),
            proof=T.minimal_distinction_cover(rows),pairs=[[(0,Int(j in row)) for j in 1:2] for row in rows])
        return (;material=m,definition=T.response_digest(m))
    end
    function step(ledger,n,inputs;sources=[],invalid=Set{String}())
        lineage=T.active_lineage(load,ledger,groups,invalid,"game")
        ctx=T.reader_context(load,lineage,ledger,invalid)
        reader=isnothing(ctx.proof) ? nothing : ctx
        learned=T.discover_cover_method(sources;reader)
        @test learned==T.discover_cover_method(sources)
        scope=(;game="game",window="w$n",revision=false,cutoff="end$n")
        interventions=wire([(;discovery=(;sources=inputs))])
        materials=T.revision_materials((),interventions)
        proposal=T.propose_cover_revision([wire(sources);materials],groups,scope;lineage)
        transfer=T.compare_live_revision(load,ledger,lineage,groups,invalid,"game",interventions)
        generator=(;version=3,parent=lineage.generator.definition,active=T.lineage_material(lineage),
            proposal,probe=(;status=:missing_knowledge),transfer)
        trial=@timed T.reader_revision(lineage,ctx,materials,groups,invalid,scope,();derive)
        price=(;elapsed_ns=T.compression_ns(trial),allocated=trial.bytes)
        reader_revision=merge(trial.value,(;price))
        record=wire((;id=scope.window,game="game",phase="settled",frozen=false,source_sequence=n*5,
            raw_cutoff=scope.cutoff,revision=false,cognition=(;open=Dict()),interventions,
            discovery=(;version=5,sources,generator,reader_revision,learning=learned.status,methods=[]),
            preservation_problems=[],previous_record=n==1 ? nothing : "w$(n-1)"))
        records[scope.window]=record
        return (;lineage,ctx,reader_revision,materials,scope,learned,record)
    end
    function commit(l,n;invalid=Set{String}(),ref="w$n",sequence=n*5+1,save=true)
        event=wire((;event_id="now$sequence",action=(;id=1),sequence,version_refs=(;game="game")))
        if n==3 && save
            @test_throws ErrorException T.stage_cover_revisions(load,l,ref,event,groups,invalid;derive=!derive)
        end
        tx=T.stage_cover_revisions(load,l,ref,event,groups,invalid;derive)
        save && push!(receipts,(;before=l,after=tx.next,ref,event,invalid=sort!(String[invalid...]),tx.results))
        return tx.next
    end
    empty=Dict{String,String}()
    a,b,c,d,e,f,g,h=(source(string(x),n) for (x,n) in zip('a':'h',[3,3,5,7,9,11,15,0]))
    @test step(empty,1,[a,b]).reader_revision.status==:missing_parent
    first=commit(empty,1)
    @test step(first,2,[c]).reader_revision.status==:missing_parent
    parent=commit(first,2)
    stage=step(parent,3,[a,d,e])
    p=stage.reader_revision
    @test p.status==:proposed && p.permission==:comparison
    @test hasproperty(p,:derivation)==derive
    inherited=T.derive_reader(stage.lineage.generator,p.trials)
    scratch=T.derive_reader(T.cover_generator(),p.trials)
    @test inherited.program==p.program
    for rows in ([[2],[2]], [BitSet([2]),BitSet([2])], [[1,3] for _ in 1:64])
        x=T.apply_deletion_rule(stage.lineage.generator.body.rule,rows)
        @test x.kept==[1] && x.recovery==ones(Int,length(rows)) && isempty(x.unsatisfied)
    end
    @test T.apply_deletion_rule(stage.lineage.generator.body.rule,[Int[],Int[]]).unsatisfied==[1,2]
    @test_throws ErrorException T.reader_trials(merge(stage.lineage.generator,(definition="wrong",)),[])
    bad=merge(stage.lineage.generator.body.rule,(method="changed",))
    @test isnothing(T.derive_reader(T.cover_generator(solver=:learned,rule=bad),p.trials))
    @test scratch.program.body.rules==p.program.body.rules
    @test scratch.derivation.inversions==1 && scratch.derivation.work>0
    @test inherited.derivation.inherited && inherited.derivation.inversions==inherited.derivation.work==0
    @test getproperty.(inherited.derivation.steps,:flip)==[false,true]
    @test !inherited.derivation.steps[1].flip && inherited.derivation.steps[2].indices==(4,3,2,1)
    @test isnothing(T.derive_reader(stage.lineage.generator,p.trials[1:4]))
    @test isnothing(T.derive_reader(stage.lineage.generator,[p.trials;p.trials]))
    for kind in (:weighted,:count), side in (true,false)
        a,b=T.cover_reader(kind),T.cover_reader()
        @test isnothing(side ? T.fold_transport(a,b) : T.fold_transport(b,a))
    end
    @test isnothing(T.fold_transport(T.cover_reader(:any;threshold=2),T.cover_reader()))
    for extra in ((;feasible=(false,true,false,true)),(;counterexample=[1]),(;accepted=true))
        changed=copy(p.trials)
        changed[2]=merge(changed[2],extra)
        @test isnothing(T.derive_reader(stage.lineage.generator,changed))
    end
    if derive
        proof=stage.record["discovery"]["reader_revision"]["derivation"]
        proof["steps"][2]["flip"]=false
        @test !haskey(commit(parent,3;save=false),"reader/"*p.id)
        proof["steps"][2]["flip"]=true
    end
    @test [r.target.id for r in p.roots]==[d.definition,e.definition]
    @test count(t->!t.accepted,p.trials)==4
    @test all(t->t.accepted || t.counterexample==(t.reader.kind==:all ? Int[] : [2]),p.trials)
    @test T.reader_revision(stage.lineage,stage.ctx,stage.materials,groups,Set(),stage.scope,["pending"]).status==:open_receipts
    @test T.reader_revision(stage.lineage,stage.ctx,stage.materials,merge(groups,Dict("e"=>"d")),
        Set(),stage.scope,()).status==:insufficient_roots
    for kind in (:any,:all,:count,:weighted), t in 1:2
        consumer=T.cover_reader(kind;threshold=t)
        keep=T.reader_projection(p.program,[[2],[2]],consumer)
        @test isnothing(keep)==(t>1 || kind in (:count,:weighted))
        @test isnothing(T.reader_projection(p.program,[[2],[1,2]],consumer))
    end
    pending=commit(parent,3)
    @test !isnothing(T.reader_pool(stage.lineage,pending,Set()).claim)
    test=step(pending,4,[d,f])
    @test isnothing(test.ctx.proof) && test.reader_revision.status==:verified
    @test test.reader_revision.target.id==f.definition
    @test getproperty.(test.reader_revision.arms,:supplied)==[11,1,11]
    @test T.reader_revision(test.lineage,test.ctx,stage.materials,groups,Set(),test.scope,()).status==:no_independent_target
    arms=test.record["discovery"]["reader_revision"]["arms"]
    arms[2]["supplied"]=2
    @test !haskey(commit(pending,4;save=false),"fold/"*p.id)
    arms[2]["supplied"]=1
    adopted=commit(pending,4)
    restored=Dict{String,String}(wire(adopted))
    active=step(restored,5,[];sources=[g.material,h.material])
    @test active.learned.status==:generated && active.reader_revision.status==:adopted
    @test only(active.ctx.calls).id==g.definition && only(active.ctx.calls).rows==15
    @test length(active.learned.lower[1].clauses)==15
    @test any(a->a.outer==:any,only(active.ctx.calls).answers)
    @test T.reader_context(load,active.lineage,restored,Set(["unrelated"])).proof==active.ctx.proof
    for removed in ("pre-d","f",p.id,p.program.definition,only(active.lineage.claims))
        @test isnothing(T.reader_context(load,active.lineage,restored,Set([removed])).proof)
    end
    # A new real consumer issues its own negative rows. The role count
    # request and the original relation are unchanged when the fold retires.
    guards=merge(groups,Dict(r=>r for r in ("now21","u","v")))
    function guard_step(rows;ledger=restored,basis=guards,invalid=String[],seq=23,loader=load)
        graph=T.DependencyIndex()
        union!(graph.invalid,invalid)
        check=Dict{String,Any}()
        paid_window=(;alignment=:aligned,before_size=(8,8),after_size=(8,8),edits=rows)
        pattern=(;boundary=:continuous,before="u",windows=[paid_window])
        guard=(;load=loader,ledger,game="game",sequence=seq,deliveries=NamedTuple[])
        T.ingest_discovery_receipt!(check,Dict{Symbol,NamedTuple}(),pattern,graph,basis,"v","u",7;guard)
        return check
    end
    raw=[0,0,5,1, 0,1,5,2, 0,2,5,2, 1,3,5,3]
    original=guard_step(raw;ledger=pending)
    @test !haskey(original,"receipt_guard")
    compiled=T.receipt_guard_context(load,restored,guards,Set{String}(),"game")
    @test compiled.program.body.reader==p.program.definition
    @test isnothing(T.execute_receipt_guard(compiled.program,("x",1),[T.ReceiptPoint(1,0),T.ReceiptPoint(2,3)],[2,3]))
    for n in 2:64
        values=[T.ReceiptPoint(0,j) for j in 1:n]
        ids=collect(n+1:-1:2)
        @test T.execute_receipt_guard(compiled.program,("y",0),values,ids)==
            T.minimal_distinction_cover(fill([1],n);sources=ids)
    end
    memory=T.RoleCoverMemory()
    window=Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
        solved=guard_step(raw)
        @test solved["discovery_sources"]==original["discovery_sources"]
        result=solved["receipt_guard"]
        @test result.claim==p.id && result.method==compiled.program.definition
        @test result.rows==3 && result.supplied==1 && result.witness==2
        @test result.target==only(s for s in solved["discovery_sources"] if s.material.family=="numeric_guard").definition
        @test guard_step(raw;loader=_ -> error("cached source reread"))["receipt_guard"].method==result.method
        @test !haskey(guard_step(raw;seq=21),"receipt_guard")
        for r in ("pre-d","f",p.id,p.program.definition,only(active.lineage.claims),"now21",result.method)
            @test guard_step(raw;invalid=[r])==original
            @test guard_step(raw)["receipt_guard"].target==result.target
        end
        for group in ("a","now21","v","f")
            @test guard_step(raw;basis=merge(guards,Dict("u"=>group)))==original
        end
        @test guard_step(raw;ledger=parent)==original
        @test !haskey(guard_step([0,0,5,1, 0,1,5,2, 1,0,5,2]),"receipt_guard")
        @test !haskey(guard_step(raw[1:8]),"receipt_guard")
        return solved
    end
    @test guard_step(raw;ledger=Dict{String,String}(wire(restored)))["discovery_sources"]==original["discovery_sources"]
    if haskey(ENV,"TDDE_RECEIPT_GUARD")
        T.atomic_json(ENV["TDDE_RECEIPT_GUARD"],(;records,groups=guards,ledger=restored,original,window))
    end
    final=commit(adopted,5)
    retired=commit(final,5;invalid=Set(["pre-d"]),sequence=27)
    @test length(last(receipts).results)==2
    @test isnothing(T.reader_context(load,active.lineage,retired,Set()).proof)
    @test T.active_lineage(load,retired,groups,Set(),"game")==active.lineage
    if haskey(ENV,"TDDE_COVER_READER_CASES")
        T.atomic_json(ENV["TDDE_COVER_READER_CASES"],(;records,groups,receipts))
    end
end
