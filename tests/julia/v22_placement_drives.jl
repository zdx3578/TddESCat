# Run with both the finite fallback and the native category service.
function placement_drives()
    function fresh(frame)
        d=D.begin!(D.History(),"e0",frame)
        book=G.Memory()
        G.align!(book,d.anchor)
        (;d,book,roots=Dict("e$i"=>"e$i" for i in 1:12),k=T.OnlineKnowledge())
    end
    @testset "先验候选冲突不能通过关闭动力变成唯一答案" begin
        x=fresh(UInt8[1 0 0 0 0 0 0])
        advance!(x.d,UInt8[0 1 0 0 0 0 2],arm)
        advance!(x.d,UInt8[0 0 1 0 0 0 2],arm)
        advance!(x.d,UInt8[0 0 0 1 0 2 2],arm)
        advance!(x.d,copy(x.d.frame),other)
        choices=X.position_solve(x.d,arm,1:4,Ref(X.COMMAND_BUDGET);ordered=true)
        @test X.position_answers(choices.fits,[5])==[-1]
        work=Int[]
        for mode in T.SEARCH_MODES
            ticket=extra_issue(x,arm;mode)
            if mode===:no_discovery
                @test !hasproperty(ticket,:placements)
                continue
            end
            s=ticket.placements
            @test isempty(s.rows) && isempty(s.programs) && isnothing(s.consumer)
            @test Set(p.trigger for p in s.obstacles if p.status=="defined")==Set(["failure","opportunity"])
            @test s.complete && s.spent>0 && iszero(s.mask_cost)
            push!(work,s.spent)
        end
        @test allequal(work)
    end

    @testset "两种亲本的相邻作用各验整像，一格只交付一次" begin
        function scene(n;distractor=true)
            a=zeros(UInt8,2,9)
            a[1,n:n+1]=[7,2]
            a[2,4]=2
            a[1,n+4:n+5]=[5,4]
            distractor && (a[2,6]=4)
            a
        end
        for mode in T.SEARCH_MODES
            x=fresh(scene(1;distractor=false))
            advance!(x.d,scene(1),other)
            advance!(x.d,scene(2),arm)
            advance!(x.d,scene(3),arm)
            answer=scene(4)
            answer[2,5]=2
            step=extra_paid!(x,arm,answer;mode)
            if mode===:no_discovery
                @test !hasproperty(step.paid,:placements)
                continue
            end
            s=step.order.placements
            expected=mode===:no_failure ? [4,5,8,14] : mode===:no_opportunity ? [7] : [4,5,7,8,14]
            @test sort!([i for r in s.rows for i in r.sites])==expected
            @test s.complete
            for (p,r) in zip(s.rows,step.paid.placements)
                cause=only(o for o in s.obstacles if get(o,:slot,nothing)==p.slot)
                @test !cause.masked && cause.trigger==X.placement_trigger(s.programs[p.slot])
                @test cause.trigger==(p.sites==[7] ? "failure" : "opportunity")
                @test r.equal==(p.sites!=[5]) && iszero(r.errors.predicted)
                @test r.status==(mode===:shadow ? "unknown" : r.equal ? "supported" : "refuted")
                @test haskey(x.book.stats,X.placement_key(p.problem))==(mode ∉ (:no_retention,:shadow))
            end
            if mode===:full
                @test !X.placement_permitted("no_failure",s)
                @test !X.placement_permitted("no_opportunity",s)
                @test only(p.context.covered for p in s.programs
                    if p.context.state=="contact" && !isempty(p.context.covered))==[5]
            end
        end
    end

    @testset "关机会仍能凭实收授权失败修订，未具资格不给终值" begin
        mode=:no_opportunity
        image(n)=permutedims(UInt8[i<=n ? 7 : 4 for i in 1:5])
        x=fresh(image(0))
        for (i,n) in enumerate((1,1,2,2))
            advance!(x.d,image(n),i==4 ? other : arm)
        end
        forecast=(;command=arm,edits=Tuple{Int,Int,Int,Int,Int}[],expects_empty=true)
        Base.ScopedValues.with(T.SEARCH_MODE=>mode) do
            first=extra_paid!(x,arm,image(3);mode,forecast)
            a=only(first.order.placements.rows)
            @test !a.use && a.path=="trial"
            @test only(first.paid.placements).status=="supported"
            @test x.book.stats[X.REACH*"e5"].qualified==[a.binding]
            extra_paid!(x,other,image(3);mode)
            later=extra_issue(x,arm;mode,forecast)
            p=only(later.placements.rows)
            @test p.use && p.ancestor==a.binding && p.sites==[4]
            @test T.effect_candidate(later)
            @test !T.effect_candidate(merge(later,(;mode="no_failure")))
            @test !T.effect_candidate(merge(later,(;placements=merge(later.placements,(;version=7)))))
            event=Dict{String,Any}("event_id"=>"e6","before_ref"=>"e5","sequence"=>6,
                "action"=>G.action(other),"completion"=>"confirmed","response_blob"=>"blob6")
            entry=(;event,observation=publicview(image(3)))
            input=T.freeze_effect_input(entry,G.action(arm))
            base=T.freeze_effect_contract(input,[T.phase_write_relation(input,T.effect_phase(),[])];
                trace=(;reason="observational"))
            supplement(invalid)=T.complete_effect_task(base,input,later,forecast,x.book,invalid)
            filled=supplement(Set{String}())
            @test only(filled.relations).writes==[(3,0,4,7)] && T.effect_baseline(filled)==base
            @test supplement(Set([a.binding]))==base
            after=extra_paid!(x,arm,image(4);mode,forecast)
            @test only(after.paid.placements).status=="supported"
        end
    end
end
