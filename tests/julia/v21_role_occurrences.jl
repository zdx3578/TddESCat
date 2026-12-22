using Test,TddESCat

@testset "角色重现、撤证及认知恢复保留实际读取的独立见证" begin
    T=TddESCat
    before=zeros(UInt8,6,6)
    before[3,2:4].=1
    after=copy(before)
    after[3,3]=2
    template=T.shape_template(only(g for g in T.public_components(before) if first(g)[3]==1))
    members=[(1,0)]
    ref="partition-role/"*T.semantic_hash([template,members])
    occurrence(e)=(;template,members,witness=(;event=e,before_ref="pre-"*e,phase=0,side="split",point=(2,2)),
        reads=["pre-"*e,e])
    view(f)=T.EndpointView(f,T.public_components(f))
    memory=T.TransitionMemory()
    T.queue_supports!(memory,view(before),view(after),(0,1,"scope"),0,(0,0),"question","pre","context")
    for id in ["first","next","first"]
        T.sync_support_language!(memory,Dict(ref=>occurrence(id)))
    end
    @test length(memory.role_reopen)==2
    @test length(T.role_occurrences(memory.role_language[ref]))==2
    saved=T.parse_json(T.JSON.json(T.pack_cognition(memory)))
    function deliver(m)
        records=NamedTuple[]
        for i in 1:32
            isempty(m.role_reopen) && break
            T.expand_support_transitions!(m,1;reinterpretations=records)
        end
        @test isempty(m.role_reopen)
        for r in records
            @test only(r.reads)==(ref,T.semantic_hash(r.bindings[ref]))
            @test r.work==T.interpretation_work_id("question",r.kind,r.scope,r.reads)
        end
        return [r.bindings[ref].witness.event for r in records]
    end
    @test deliver(T.unpack_cognition(saved))==["first","next"]
    m=T.unpack_cognition(saved)
    T.track_reads!(m.dependencies,"uses-definition",[ref])
    T.invalidate_dependents!(m.dependencies,["first"])
    @test "uses-definition" ∉ m.dependencies.invalid
    @test deliver(m)==["next"]
    @test T.live_role_occurrence(m.role_language[ref],m.dependencies.invalid)==occurrence("next")
    T.invalidate_dependents!(m.dependencies,["next"])
    @test "uses-definition" in m.dependencies.invalid
    @test isnothing(T.live_role_occurrence(m.role_language[ref],m.dependencies.invalid))
    index=T.KnowledgeAccess()
    T.index_partition_access!(index,m.role_language)
    queried=T.access_bindings(index,"role",(object=[("parent",T.semantic_hash(template))],))
    @test length(queried.rows)==2 && length(unique(row["occurrence"] for row in queried.rows))==2
    T.invalidate_order_read!(index.orders,"first")
    @test length(T.access_bindings(index,"role",(object=[("parent",T.semantic_hash(template))],)).rows)==1
end

@testset "裁去未确定写入后，源角色仍引用原始回执端口" begin
    T=TddESCat
    frame=zeros(UInt8,6,8)
    frame[2:3,2:3].=3
    frame[4:5,6:7].=8
    function paint(color)
        before=only(g for g in T.public_components(frame) if first(g)[3]==color)
        T.LocalEffect(:pigment,before,[(x,y,2) for (x,y,_) in before],[color,2],
            sort!(collect(T.effect_points(before))),(;))
    end
    effects=paint.([3,8])
    function packet(competing)
        T.PublicEffects("event","prior",Dict("id"=>1),0,1,effects,T.Pixel[],
            ["competing_support_correspondences"],Dict("competing_supports"=>competing),
            true,2,T.MeterBinding[],String[])
    end
    full=packet([])
    @test T.local_effect_projection(full)==(full,[1,2])
    raw=packet([first(effects).before])
    output,receipt_ports=T.local_effect_projection(raw)
    @test output.effects==effects[2:2]
    @test receipt_ports==[2]
    @test output.residual==first(effects).changed
    @test isempty(last(T.local_effect_projection(packet([e.before for e in effects]))))
    proof=Dict("consumer_event"=>"event","port"=>1,"source_before"=>"anchor",
        "event"=>"witness","before_ref"=>"prior")
    schema=(;ref="parent",sources=["event"],residual_sources=[proof])
    for port in (0,1)
        language=Dict{String,NamedTuple}()
        T.register_source_roles!(language,schema,(;output,receipt_ports),port,frame)
        key,role=only(language)
        @test role.port==2
        @test role.observed_at==raw.event_id
        @test role.template==T.shape_template(raw.effects[role.port].before)
        @test key=="definition-role/parent/"*T.semantic_hash([2,role.template])
        @test role.reads==["anchor","event","prior","witness"]
    end
end

@testset "角色问题可换完整证明，已冻结果不得继承新证明" begin
    T=TddESCat
    before=zeros(UInt8,6,6)
    before[3,2:4].=1
    after=copy(before)
    after[3,3]=2
    template=T.shape_template(only(g for g in T.public_components(before) if first(g)[3]==1))
    name="definition-role/parent/"*T.semantic_hash([1,template])
    row(id)=(;parent="parent",port=1,template,observed_at=id,reads=["pre-"*id,id])
    a,b=row("a"),row("b")
    k=T.OnlineKnowledge()
    memory=T.TransitionMemory()
    memory.dependencies=k.dependencies
    deps=k.dependencies
    for source in (a,b)
        T.add_role_occurrences!(k.role_language,name,source;dependencies=deps)
        T.sync_support_language!(memory,k.role_language)
    end
    view(f)=T.EndpointView(f,T.public_components(f))
    language=memory.role_language
    function selectors()
        fs=T.support_frontiers(view(before),view(after),(0,1,"scope"),0,(0,0),"test","pre","domain";
            language,dependencies=deps)
        atoms=unique([s for f in fs for s in f.atoms if s.kind=="definition"])
        rs=T.support_relation_roles((;before,after),view(before),language;dependencies=deps)
        @test Set(atoms)==Set(s for (_,s) in rs if s.kind=="definition")
        return atoms
    end
    selector=only(selectors())
    @test selector.source_reads==a.reads
    question=(;base_question="q",selector=name,role_layout=a)
    @test T.current_output_task(k,question)===question
    rule(s)=T.SupportTransform(1,2,[s],("copy",0,0),false)
    @test T.support_role_reads(memory,rule(selector))==a.reads
    T.invalidate_dependents!(deps,["pre-a"])
    @test name ∉ deps.invalid
    @test isnothing(T.support_role_reads(memory,rule(selector)))
    @test isnothing(T.current_output_task(k,question))
    changed=T.current_output_task(k,question;restart=true)
    @test changed.role_layout==b
    @test T.current_output_task(k,changed)===changed
    @test only(selectors()).source_reads==b.reads
    @test T.support_role_reads(memory,rule(only(selectors())))==b.reads
    @test selector.source_reads==a.reads
    @test T.accept_constructed_output!(k,question,nothing,nothing,nothing)===nothing
    T.invalidate_dependents!(deps,[name])
    @test isempty(selectors())
    @test isnothing(T.current_output_task(k,changed;restart=true))
    @test isempty(T.add_role_occurrences!(k.role_language,name,row("late");dependencies=deps))
    @test name in deps.invalid
    idx=T.DependencyIndex()
    lang=Dict{String,NamedTuple}()
    T.add_role_occurrences!(lang,name,a;dependencies=idx)
    T.add_role_occurrences!(lang,name,b;dependencies=idx)
    T.invalidate_dependents!(idx,["pre-a","b"])
    @test isnothing(T.live_role_occurrence(idx,name,lang[name]))
    T.add_role_occurrences!(lang,name,row("new");dependencies=idx)
    @test T.live_role_occurrence(idx,name,lang[name])==row("new")
    empty!(idx.readers["new"])
    @test isnothing(T.live_role_occurrence(idx,name,lang[name]))
end
