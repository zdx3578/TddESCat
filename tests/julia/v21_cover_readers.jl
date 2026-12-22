using Test, TddESCat

@testset "已实用的删行父本由真实量词产生新读者，隔窗试用、撤证与恢复" begin
    T=TddESCat
    wire(x)=T.parse_json(T.JSON.json(x))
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
        trial=@timed T.reader_revision(lineage,ctx,materials,groups,invalid,scope,())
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
        tx=T.stage_cover_revisions(load,l,ref,event,groups,invalid)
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
    final=commit(adopted,5)
    retired=commit(final,5;invalid=Set(["pre-d"]),sequence=27)
    @test length(last(receipts).results)==2
    @test isnothing(T.reader_context(load,active.lineage,retired,Set()).proof)
    @test T.active_lineage(load,retired,groups,Set(),"game")==active.lineage
    if haskey(ENV,"TDDE_COVER_READER_CASES")
        T.atomic_json(ENV["TDDE_COVER_READER_CASES"],(;records,groups,receipts))
    end
end
