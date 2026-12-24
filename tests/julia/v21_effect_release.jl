using Test,TddESCat

@testset "被遮盖前的最后一读与原程序分开核验" begin
    T=TddESCat
    action=Dict("id"=>1)
    function event(i,frames)
        a=i in (2,4) ? action : Dict("id"=>2)
        e=Dict("event_id"=>"r$i","before_ref"=>"r$(i-1)","sequence"=>i+1,"action"=>a,
            "completion"=>"confirmed","response_blob"=>"s$i")
        obs=T.PublicObservation("test","same",frames,"NOT_FINISHED",0,3,a,[1,2],false)
        return (;event=e,observation=obs)
    end
    function trial(a,b)
        p=T.receipt_pattern(a,b)
        act=b.event["action"]
        sample=(;event_id=p.event,before_id=p.before,action=act["id"],
            before=last(a.observation.frames),after=last(b.observation.frames))
        return (;sample,action=act,effects=(pattern=p,))
    end
    f=[UInt8[2 2 0 0 0],UInt8[1 1 0 0 0],UInt8[2 1 1 0 0],UInt8[0 1 0 0 0],
       UInt8[0 2 1 0 0],UInt8[4 4 0 0 0],UInt8[1 1 0 0 0],UInt8[1 1 0 0 0]]
    seq=[event(i-1,[frame]) for (i,frame) in pairs(f)]
    trials=NamedTuple[trial(seq[i],seq[i+1]) for i in 1:7]
    input=T.freeze_effect_input(last(seq),action)
    rows=T.effect_training_prefix(trials,input).rows
    images=Base.ScopedValues.with(T.EFFECT_DEPARTURES=>true,T.EFFECT_TRANSPORT_GUARDS=>true) do
        T.effect_invention_images(rows,(1,-1,-1);transport=true).images
    end
    image=only(r for r in images if (r.program.old,r.program.value)==(1,2))
    @test T.release_program(image.program)
    @test !T.release_program((;transport_version=5,readers=[(;arrival=true)]))
    @test T.release_program((;transport_version=4,readers=[(;arrival=false)]))
    @test !T.release_program((;))
    record=(;image,admission=nothing)
    history=(;trials,invalid=Set{String}())
    plain=T.freeze_invented_response(input,[record];verify=true)
    @test only(plain.relations).writes==[(0,0,1,2)]
    compete=T.freeze_invented_response(input,[record];verify=true,history)
    part=only(compete.trace.parts)
    reading=part.release
    @test part.cells==only(plain.trace.parts).cells
    @test reading.reads==[(2,4)]
    @test reading.fit.events==["r4","r2"] && reading.fit.matches==2
    @test reading.sources==["r$i" for i in 7:-1:0]
    @test reading.inspected==6 && T.release_open(part)
    @test isempty(only(compete.relations).writes)
    options=only(only(compete.relations).conflicts).options
    @test [o.value for o in options]==[2,4]
    @test last(options).proof==[image.definition*"/history/r6"]
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(compete))))==compete
    function probe(t=trials;invalid=(),im=image)
        T.read_release(input,im,part.cells,(;trials=t,invalid))
    end
    @test probe(;invalid=("other",))==reading
    for i in 0:7
        blocked=(;trials,invalid=("r$i",))
        entry=T.freeze_invented_response(input,[record];history=blocked)
        @test only(entry.trace.parts).release.fit.status=="blocked"
        @test isempty(only(entry.relations).writes)
    end
    @test probe(trials[2:end]).fit.status=="insufficient"
    @test probe(trials[3:end]).fit.status=="blocked"
    @test probe(trials[[1,2,3,4,6,7]]).fit.status=="blocked"
    @test probe(trials[1:end-1]).fit.status=="blocked"
    @test probe(reverse(trials)).fit.status=="blocked"
    for bad in ((;effects=nothing),(;action=Dict("id"=>7)),
            (;sample=(;last(trials).sample...,after=fill(UInt8(1),2,5))),
            (;sample=(;last(trials).sample...,after=zeros(UInt8,1,5))))
        @test probe([trials[1:end-1];(;last(trials)...,bad...)]).fit.status=="blocked"
    end
    altered=copy(trials)
    altered[4]=trial(seq[4],event(4,[UInt8[0 3 1 0 0],f[5]]))
    @test probe(altered).fit.status=="refuted"
    @test probe(altered).fit.counterexample.observed==2
    terminal=(;image...,program=(;image.program...,phase=T.effect_phase()))
    @test probe(altered;im=terminal)==reading
    @test_throws ErrorException probe(;im=(;image...,binding=(;command=(2,-1,-1))))
    # On agreement an inaccessible earlier interval must not be visited.
    alt=copy(trials)
    alt[6]=trial(event(5,[f[1]]),seq[7])
    aligned=probe(alt;invalid=("r4",))
    @test aligned.fit.status=="unopposed" && aligned.inspected==2
    @test aligned.sources==["r7","r6","r5"]
    @test T.read_release(input,image,part.cells,(;trials=[],invalid=())).reads==[(0,-1)]
    bank=T.RelationConstructionBank()
    index=T.DependencyIndex()
    bank.effect_images[((1,-1,-1),0,1,2)]=record
    T.register_consumer!(index,image.definition,(;kind=:effect_construction);reads=image.path.sources)
    knowledge=(;trials,dependencies=index,constructions=bank)
    ranked=[(;action)]
    menu=T.effect_menu(knowledge,last(seq),ranked;verify=true,release=true)
    @test only(menu.menu.calls).response==compete && isempty(menu.offers)
    decision=T.bind_effect_menu(menu.menu,action)
    ticket=Dict("effect_invention"=>decision,"effect_transport_version"=>6)
    context=(;knowledge,entry=last(seq))
    @test isnothing(T.check_effect_permissions(index,ticket,action,"r7";context))
    @test_throws ErrorException T.check_effect_permissions(index,ticket,action,"r7")
    @test_throws ErrorException T.check_effect_permissions(index,merge(ticket,Dict("effect_transport_version"=>5)),action,"r7";context)
    forged=deepcopy(decision)
    original=only(forged.menu.calls).response
    only(original.trace.parts).release.sources[2]="other"
    unsigned=Base.structdiff(original,(;seal=nothing))
    forged.menu.calls[1]=(;only(forged.menu.calls)...,response=(;unsigned...,seal=T.semantic_hash(unsigned)))
    @test_throws ErrorException T.check_effect_permissions(index,merge(ticket,Dict("effect_invention"=>forged)),action,"r7";context)
    T.revalidate_consumers!(index;withdrawn=("r5",))
    @test_throws ErrorException T.check_effect_permissions(index,ticket,action,"r7";context)
    # A correct original in a disputed area may not obtain a new grant.
    # A refuted original is withdrawn even though the public cell is open.
    for value in (2,4,1)
        receipt=event(8,[UInt8[value 1 1 0 0]])
        entry=(;event=merge(receipt.event,Dict("action"=>action)),
            observation=T.PublicObservation("test","same",receipt.observation.frames,"NOT_FINISHED",0,3,action,[1,2],false))
        pattern=T.receipt_pattern(last(seq),entry)
        result=T.settle_invented_response!(knowledge,decision,last(seq),entry,pattern,Dict();frozen=true)
        @test only(result.parts).status==(value==2 ? "unresolved" : "refuted")
        @test only(result.judgment.verdicts).committed==0
    end
end
