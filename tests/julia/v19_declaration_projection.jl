using Test,TddESCat
const T=TddESCat

@testset "从冲突见证生成、迁移和缩减投影程序" begin
    mem=T.DeclarationProjectionMemory()
    constant=fill((0,1,2),9)
    @test isempty(T.discover_projection!(mem,constant).columns)
    rows=[(0,1,2),(1,1,3),(0,1,2),(1,1,3)]
    first=T.discover_projection!(mem,rows)
    @test first.columns==[1] && first.refinements==[(1,2,1)]
    @test T.discover_projection!(mem,reverse(rows)).transferred
    push!(rows,(0,1,3))
    revision=T.discover_projection!(mem,rows)
    @test !revision.transferred && revision.columns==[1,3]
    @test rows[revision.leaders[revision.slots]]==rows
    @test isempty(T.discover_projection!(mem,constant).columns)
end

@testset "先压缩声明，再精确恢复预测、反例、资格和排序" begin
    frame=zeros(UInt8,8,8)
    action=Dict("id"=>1)
    support=T.ColorCell[(2,2,0x03)]
    effect=T.EffectModel(:count,support,nothing,[1,2],T.ColorCell[],false)
    rule=T.JointMechanism("count-rule",1,[effect],["definition"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    condition=T.GuardSearch(T.MotionPredicate[T.RecentAction(2)],["training"],String[],String[],true,true,1)
    active=T.ActiveMechanism(rule,condition,String[],String[])
    function generate(project,values;feedback=Dict(),history=[2],eligible=i->T.proven,shared=false,model=active,indexed=false)
        images=[(;expression=(;code=string(i),ports=("source",),guard=(("visible",i),)),
            value=v,applicable=eligible(i),reads=["signal-$(shared ? i%3 : i)"],definitions=["source-$(shared ? i%3 : i)"]) for (i,v) in enumerate(values)]
        part=(;family=:count,basis=1,instance="visible",token_support=support,expected=2,images)
        selected=(;fragments=[part],reason="published_joint_effects")
        retired=NamedTuple[]
        prior=indexed ? T.EffectFeedbackDomain(feedback) : feedback
        claims=T.frozen_effect_queries(model,selected,frame,history,"scene",prior;
            source="old",action,retired,transients=nothing,version="v",digest="meaning",project_declarations=project)
        return claims,retired
    end
    @test generate(true,1:8)[1] isa Vector
    grouped=first(generate(true,fill(3,60);shared=true))
    @testset "未选择的声明延后逐项身份计算，撤证仍在提议前处理" begin
        baseline=first(generate(false,fill(3,60);shared=true))
        banned=baseline[11]
        attempted=baseline[12]
        feedback=Dict((banned.definition,banned.qualification)=>(;status=:refuted,event="withdrawal"),
            (attempted.definition,"older")=>(;status=:refuted,event="other-scope"))
        delayed,withdrawn=generate(true,fill(3,60);shared=true,feedback,indexed=true)
        ready,rejected=generate(false,fill(3,60);shared=true,feedback)
        @test isequal(withdrawn,rejected) && only(withdrawn).query==banned
        @test all(a->isnothing(a) || getfield(a,:query_ref) isa T.AliasScope,delayed.aliases)
        @test all(a->isnothing(a) || (getfield(a,:qualification) isa String)==(a.definition==attempted.definition),
            delayed.aliases)
        @test getproperty.(ready,:query_ref)==collect(T.claim_references(delayed))
        @test T.ranking_disagreement([(;claims=delayed)])==T.ranking_disagreement([(;claims=ready)])
        @test isequal(ready,collect(delayed))
        @test isequal(ready,collect(delayed))
        T.add_history_reads!(delayed,["new"])
        @test all(a->isnothing(a) || getfield(a,:query_ref) isa T.AliasScope,delayed.aliases)
        @test [q.query_ref for q in ready]==[q.query_ref for q in delayed]
    end
    make_item(c)=(;action,chosen=nothing,reason="read",forecasts=[(;claims=c,choice=nothing,qualification="test")])
    sealed=T.freeze_parent_predictions(make_item(grouped),nothing)
    @test only(sealed.forecasts).claims===grouped
    fast=only(T.receipt_action_item(sealed).forecasts).claims
    @test fast isa T.SharedReceiptClaims
    @test length(fast.templates)==6
    mixed=T.forecast_claims([(;claims=NamedTuple[]),(;claims=grouped),(;claims=NamedTuple[]),
        (;claims=[merge(grouped[1],(output_reads=("typed",),))])])
    @test mixed isa T.ForecastClaims && mixed.groups[2]===grouped
    @test collect(mixed)[1:end-1]==collect(grouped)
    @test only(T.output_readers(mixed))==last(mixed)
    @test_throws BoundsError mixed[0]
    @test_throws BoundsError mixed[length(mixed)+1]
    reads,expected=String[],String[]
    @test T.append_forecast_reads!(reads,mixed)==T.append_forecast_reads!(expected,collect(mixed))
    @test reads==expected
    @test collect(T.claim_definitions(mixed))==getproperty.(collect(mixed),:definition)
    @test collect(T.claim_references(mixed))==getproperty.(collect(mixed),:query_ref)
    many=first(generate(true,fill(3,1200);shared=true))
    rows=T.forecast_claims([(;claims=many)])
    @test T.prospective_effect_claim_keys(Dict(),rows)==T.prospective_effect_claim_keys(Dict(),collect(rows))
    mktempdir() do path
        store=T.RunStore(path)
        T.write_public_decision(store,"lazy.json",Dict{String,Any}("effect_declarations"=>rows))
        T.write_public_decision(store,"full.json",Dict{String,Any}("effect_declarations"=>collect(rows)))
        @test read(joinpath(path,"decisions","lazy.json"))==read(joinpath(path,"decisions","full.json"))
    end
    ordinary=only(T.receipt_action_item(make_item(collect(grouped))).forecasts).claims
    @test collect(fast)==collect(ordinary)
    @test allunique(fast.references)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(fast))))
    @test collect(restored)==collect(ordinary)
    push!(grouped[3].reads,"later")
    @test collect(fast)==collect(ordinary)
    independent=first(generate(true,fill(3,60)))
    @test isnothing(T.projected_receipt_claims(independent,IdDict()))
    @test collect(only(T.receipt_action_item(make_item(independent)).forecasts).claims)==
          collect(only(T.receipt_action_item(make_item(collect(independent))).forecasts).claims)
    @testset "同一端口只建立一次等值主体，条件身份逐项恢复" begin
        terms=[T.MotionPredicate[T.RecentAction(i)] for i in (1,3,4)]
        guards=T.GuardSearch(T.pack_guards(terms),["support"],String[],String[],true,true,3)
        for (i,atoms) in enumerate(terms)
            guards.local_support[T.guard_identity(atoms)]=["prior-$i"]
        end
        competing=T.ActiveMechanism(rule,guards,String[],String[])
        material=repeat([2,3],12)
        baseline=first(generate(false,material;shared=true,model=competing))
        @test length(unique(getproperty.(baseline,:predicate)))==3
        bans=Dict((q.definition,q.qualification)=>(;status=:refuted,event="failed")
            for q in baseline if q.predicate==first(baseline).predicate && q.value==2)
        for history in ([2],[1]), feedback in (Dict(),bans)
            raw,rejections=generate(false,material;history,feedback,shared=true,model=competing)
            result,rejected=generate(true,material;history,feedback,shared=true,model=competing)
            @test result isa T.ProjectedClaims
            @test any(a->!isnothing(a) && !isnothing(a.branch),result.aliases)
            @test length(result.bodies)==length(unique((r.guard,r.value,r.semantics) for r in raw))
            @test isequal(raw,collect(result)) && isequal(rejections,rejected)
            @test T.JSON.json(result)==T.JSON.json(raw)
            @test T.ranking_disagreement([(;claims=result)])==T.ranking_disagreement([(;claims=raw)])
            T.add_history_reads!(result,["late-event"])
            augmented=[merge(q,(reads=union(q.reads,["late-event"]),)) for q in raw]
            @test isequal(augmented,collect(result))
            restored=T.projected_receipt_claims(result,IdDict())
            @test !isnothing(restored)
            @test collect(restored)==[T.receipt_claim(q,IdDict()) for q in augmented]
            @test length(unique(q.predicate for q in restored))==3
        end
    end
    values=repeat([2,2,3,nothing],8)
    baseline=generate(false,values)[1]
    refused=first(baseline)
    feedback=Dict((refused.definition,refused.qualification)=>(;status=:refuted,event="failed"))
    for history in ([2],[3]), eligible in (i->T.proven,i->isodd(i) ? T.disproven : T.unknown_truth)
        raw,bans=generate(false,values;history,eligible,feedback)
        projected,retired=generate(true,values;history,eligible,feedback)
        @test projected isa T.ProjectedClaims
        @test length(projected.bodies)<length(raw)
        @test collect(projected)==raw
        @test T.JSON.json(projected)==T.JSON.json(raw)
        @test retired==bans
        @test !any(q->q.definition==refused.definition,projected)
        full=[(;claims=raw)]
        groups=[(;claims=projected)]
        work=T.ScalarWork("old",2)
        @test T.ranking_disagreement(groups;work,action)==T.query_disagreement(raw,q->q.definition,String)
        stats=only(work.competition).projection
        @test stats.bodies+stats.aliases==length(raw) && stats.verified==length(values)
        expected=Dict(first(raw).channel=>2)
        @test T.surviving_control_proofs(expected,projected,retired,nothing,nothing)==
            T.surviving_control_proofs(expected,raw,bans,nothing,nothing)
        @test T.disputed_control_channels([(;expected)],groups)==T.disputed_control_channels([(;expected)],full)
        T.add_history_reads!(projected,["training","delayed"])
        @test collect(projected)==[merge(q,(reads=union(q.reads,["training","delayed"]),)) for q in raw]
    end
end

@testset "同端口的等真值分支共用分区，撤证槽独立" begin
    q=T.ProjectedClaims()
    options=[(expression=(;code=string(i),ports=(),guard=()),value=3,applicability=T.proven) for i in 1:12]
    new_port()=(;scoped=true,alternatives=options,open_owner=nothing,joint_prediction=nothing,output_reads=(),
        partitions=Dict{T.Truth,Union{Nothing,NamedTuple}}())
    p=new_port()
    base=T.port_projection(q,p,T.proven,nothing)
    base.bindings[1,1]=7
    for _ in 1:14
        reuse=T.port_projection(q,p,T.proven,nothing)
        @test reuse.slots===base.slots
        @test all(iszero,reuse.bindings)
    end
    @test T.port_projection(q,p,T.disproven,nothing).slots!==base.slots
    @test T.port_projection(q,new_port(),T.proven,nothing).slots!==base.slots
    report=T.declaration_summary([(;claims=q)])
    @test report.programs==3 && report.verified==36
    @test report.reuses==14 && report.reused_rows==168
end

@testset "同一分支的成对定义按原始字节独立复核，缓存失配与异常均释放临时摘要" begin
    head="[\"作用\\\\n\",\"量测\","
    terms=[UInt8[mod(37i+length,256) for i in 1:length]
           for length in (0,1,55,56,63,64,65,127,128,129,1023,1024,65537)]
    for n in (0,1,55,56,63,64,65,127,128,129,4096)
        guard=fill(UInt8('g'),n)
        original=copy(guard)
        prefix=T.query_hash_prefix(head,guard,",")
        expires=T.with_definition_prefix(head,guard) do staged
            for term in Iterators.flatten((terms,reverse(terms)))
                pair=T.effect_definition_pair(staged,term)
                @test pair==T.effect_definition_pair(prefix,term)
                for (actual,suffix) in zip(pair,(",\"sufficient\"]",",\"total\"]"))
                    bytes=vcat(codeunits(head),guard,UInt8(','),term,codeunits(suffix))
                    @test actual==T.content_hash(bytes)
                end
            end
            staged
        end
        @test guard==original
        @test_throws ErrorException T.effect_definition_pair(expires,first(terms))
    end
    guard=UInt8[0,255,0]
    saved=Ref{T.DefinitionDigest}()
    @test_throws ArgumentError T.with_definition_prefix(head,guard) do staged
        saved[]=staged
        throw(ArgumentError("invalid declaration"))
    end
    @test_throws ErrorException T.effect_definition_pair(saved[],last(terms))
    expr=(code="88",ports=("名称","\""),guard=(("颜色",17),))
    for budget in (0,64,4096)
        memo=T.EffectDefinitionMemo(;budget)
        encoded=T.effect_expression_encoding(expr,memo)
        expected=T.effect_definition_pair(T.query_hash_prefix(head,guard,","),encoded.bytes)
        T.with_definition_prefix(head,guard) do staged
            for _ in 1:3
                groups=T.effect_definition_groups(memo,head,guard)
                @test T.effect_definition_ids!(memo,groups,staged,encoded)==expected
            end
        end
    end
end

@testset "同一计数端口按位置核对输入并保留每个条件的可变证据" begin
    batch=T.CountReadBatch(3)
    base=["origin","guard","origin"]
    a=["one","origin","two"]
    b=copy(a)
    c=["two","one"]
    T.bind_count_reads!(batch,base,true)
    first=T.count_position_reads!(batch,1,a)
    @test first==union(base,a)
    @test T.count_position_reads!(batch,2,b)===first
    @test T.count_position_reads!(batch,3,c)==union(base,c)
    @test (batch.lookups,batch.hits,batch.unions,batch.outputs)==(3,0,2,2)
    # Neither a consumer's write nor a later mutation to a source vector
    # may change an already frozen formula or a sibling's fresh evidence.
    first[2]="repaired"
    T.bind_count_reads!(batch,copy(base),true)
    second=T.count_position_reads!(batch,1,a)
    @test second!==first && second==union(base,a)
    @test T.count_position_reads!(batch,2,b)===second
    @test (batch.lookups,batch.hits,batch.unions,batch.outputs)==(3,2,2,3)
    reverse!(a)
    T.bind_count_reads!(batch,base,true)
    @test T.count_position_reads!(batch,1,a)==union(base,a)
    @test T.count_position_reads!(batch,2,b)==union(base,b)
    @test batch.lookups==4 && batch.hits==3 && batch.unions==3
    base[1]="replacement"
    T.bind_count_reads!(batch,base,true)
    @test T.count_position_reads!(batch,1,a)==union(base,a)
    @test batch.lookups==5 && batch.unions==4
    T.bind_count_reads!(batch,base,false)
    @test T.count_position_reads!(batch,2,a)==union(base,a)
    @test batch.lookups==6 && batch.unions==5
    @test first[2]=="repaired" && second==["origin","guard","one","two"]
    # Vary ordering, duplicates, mode, arity and sparsity. Within one
    # predicate, preserve exactly the previous Dictionary's sharing groups.
    for depth in 1:30
        input=depth%3==0 ? ["a","b","a"] : ["b","a"]
        columns=Dict{Vector{String},Vector{String}}()
        outputs=Dict{Vector{String},Vector{String}}()
        T.bind_count_reads!(batch,input,depth%4!=0)
        for slot in (isodd(depth) ? (3,1) : (2,1,3))
            formula=fill(string(mod(slot+depth,2)),mod(depth,6))
            expected=get!(() -> union(input,formula),columns,formula)
            result=T.count_position_reads!(batch,slot,formula)
            @test expected==result
            @test get!(outputs,formula,result)===result
        end
    end
end

@testset "争议按主体限定，投影别名和不同来源逐项核对" begin
    projected=T.ProjectedClaims()
    for (channel,holds,value,definition) in Tuple[
            ("color",true,1,"base"),("idle",true,1,"base"),("color",false,1,"deny"),
            ("color",nothing,1,"maybe"),("size",true,0.0,"same"),
            ("size",false,-0.0,"other")]
        push!(projected,(;channel,holds,value,definition))
    end
    # Repeated definitions inside and across bodies need the original conflict
    # semantics. An abstention can also invalidate an earlier assertion.
    for (i,(slot,key)) in enumerate([(1,"base"),(1,"yes"),(1,"deny"),(3,"counter"),
            (4,"maybe"),(4,"yes"),(1,"deny"),(2,"counter"),(5,"base"),(6,"undef")])
        T.append_alias!(projected,slot,T.DeclarationAlias(key,"qual-$i","ref-$i",
            "expression-$i",["witness-$i"],["definition-$i"]))
    end
    plain=[(;channel="color",holds=false,value=1,definition="base"),
           (;channel="color",holds=true,value=1,definition="other")]
    for claims in ((projected,plain),(plain,projected),(projected,plain,projected),
                   (projected,),(T.ProjectedClaims(),projected))
        groups=[(;claims=c) for c in claims]
        flat=reduce(vcat,collect.(claims))
        channels=T.disputed_ranking_channels(groups)
        @test channels==Set(["color","size"])
        function table()
            Dict(c=>Dict{String,Union{Nothing,Tuple{Any,Any}}}() for c in channels)
        end
        expected=table()
        for q in flat
            q.channel in channels || continue
            T.record_statement!(expected[q.channel],q.definition,q)
        end
        actual=table()
        expanded=sum(T.record_disputed_claims!(actual,c) for c in claims)
        @test isequal(actual,expected)
        @test expanded==count(q->q.channel in channels,flat)
        @test actual["color"]["yes"]===nothing && actual["color"]["deny"]===nothing
        @test actual["color"]["counter"]==(false,1) && actual["size"]["base"]==(true,0.0)
        @test actual["color"]["maybe"]==(nothing,1)
        @test isequal(actual["size"]["undef"],(false,-0.0))
        work=T.ScalarWork("disputed",2)
        @test T.ranking_disagreement(groups;work,action=Dict("id"=>1))==
              T.query_disagreement(flat,q->q.definition,String)
        report=only(work.competition)
        @test report.expanded==expanded && report.total==length(flat)
        @test report.deferred==length(flat)-expanded && report.disputed==length(channels)
    end
end
