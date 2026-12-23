using Test,TddESCat

@testset "组件键包含证明只适用于原生产者、原方向和原始版本" begin
    T=TddESCat
    frame=UInt8[1 1 2 3; 1 0 0 3; 4 0 0 4; 3 2 2 1]
    groups=T.color_components(frame,4).groups
    shape=first(groups)
    binding=T.MotionBinding(shape,T.anchor(shape))
    observed()=T.observed_relation_context(frame,binding,"first")
    input=observed()
    @test !haskey(input.context.count_workspace,:component_keys)
    generated=T.synthesize_row_handler([T.handler_snapshot([T.handler_proof(("r",),"p")])],(T.handler_condition(),))
    handler=T.VerifiedRowHandler(generated.program)
    function query(k;d=4,color=nothing)
        sig=Dict{String,Any}("schema_version"=>3,"sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
        q=T.relation_condition!(sig,d,color;neighbor_count=k)
        T.prepare_relation_query(q.term,sig;slots=["SceneBefore"])
    end
    function ask(e,q,target;step=typemax(Int))
        job=T.relation_demand(q,e,handler;pattern=(target,))
        result=T.advance_relation_demand!(job,e,step)
        while result.status==:waiting
            result=T.advance_relation_demand!(job,e,step;ticket=result.ticket)
        end
        @test result.status==:completed
        result
    end
    Base.ScopedValues.with(T.COMPONENT_KEY_PROOFS=>true) do
        source=observed()
        env=source.context
        @test length(env.count_workspace[:component_keys].facts)==2
        for d in (4,8), color in (nothing,0,3), k in (0,1,2,16)
            q=query(k;d,color)
            target=source.subjects[d]
            original=ask(input.context,q,target)
            result=ask(env,q,target;step=3)
            @test result.result.reply==original.result.reply
            @test result.result.proofs==original.result.proofs
            @test !haskey(original.work.counts,:inclusions)
            @test result.work.counts.inclusions==1
            @test result.work.counts.key_rows==result.work.counts.domain_rows==0
            @test result.work.counts.inputs==original.work.counts.inputs
            @test result.work.probes<original.work.probes
            @test ask(env,q,"absent";step=2).result.reply=="no"
        end
        q=query(1)
        target=source.subjects[4]
        @test !haskey(T.observed_relation_context(frame,binding,"first";episode="other").context.count_workspace,
            :component_keys)
        req=T.checked_relation_request(q,env,:filter;target)
        view=T.open_member_trial(env,req)
        @test length(view.target.count_workspace[:component_keys].facts)==1
        T.close_member_trial!(view)
        @test !haskey(view.target.count_workspace,:component_keys)
        waiting=T.relation_demand(q,env,handler;pattern=(target,),consumer="cover")
        paused=T.advance_relation_demand!(waiting,env,1)
        @test paused.status==:waiting
        cut=first(values(env.atoms["adjacent-4"].rows))
        T.withdraw_relation_premises!(env,[cut])
        @test T.advance_relation_demand!(waiting,env,3;ticket=paused.ticket).status==:invalidated
        uncertain=ask(env,q,target)
        @test uncertain.result.reply=="unknown" && !haskey(uncertain.work.counts,:inclusions)
        T.restore_relation_premises!(env,[cut])
        @test ask(env,q,target).work.counts.inclusions==1
        for name in ("adjacent-4","color-4")
            mutable_context=observed().context
            table=mutable_context.atoms[name]
            row=first(keys(table.rows))
            old=pop!(table.rows,row)
            table.rows[row]=old
            after=ask(mutable_context,q,target)
            @test !haskey(after.work.counts,:inclusions) && after.work.counts.key_rows>0
            exchanged=observed().context
            exchanged.atoms[name]=deepcopy(exchanged.atoms[name])
            @test !haskey(ask(exchanged,q,target).work.counts,:inclusions)
        end
        # Changing the grouping relation must not be hidden by a tuple
        # whose old scope and name are still identical.
        wrong=observed().context
        edges=wrong.atoms["adjacent-4"].rows
        edges[("outside",target)]=first(values(edges))
        @test_throws ErrorException ask(wrong,q,target)
    end
    @test !T.COMPONENT_KEY_PROOFS[]
end
