using Test,TddESCat

@testset "拼接只提交完备唯一解，开放见证保留差异与可恢复前沿" begin
    T=TddESCat
    ports=[(ref="e",sort="Event",phase="event"),(ref="x",sort="RoleBefore",phase="before"),
        (ref="y",sort="RoleAfter",phase="after")]
    contract=(ref="m",event="e",before="x",after="y",ports,incidence=[("e","x"),("x","y")],
        rows=[Dict{String,Any}("x"=>1,"y"=>a) for a in Any[true,1,1]],complete=true)
    cases=Any[]
    function solve(c;kwargs...)
        result=T.join_effect_roles([c];kwargs...)
        d=T.role_distinctions(result)
        isempty(kwargs) && push!(cases,(;contracts=[c],result=d))
        return result,d
    end
    many,d=solve(contract)
    @test d.status==:ambiguous && d.resolution==:multiple && d.cases==2 && d.complete
    @test d.common==Dict("x"=>1) && d.basis==["y"] && only(d.differences).ids==[1,2]
    @test only(solve(contract;distinct=[("x","y")])[1].binding.rows)["y"]===true
    rows=contract.rows
    for (subset,complete,status,kind) in [(rows[1:0],true,:conflict,:closed_empty),
            (rows[1:0],false,:unknown,:open_empty),(rows[1:1],true,:bound,:closed_single),
            (rows[2:3],true,:bound,:closed_single),(rows[1:1],false,:unknown,:open_single),
            (rows,false,:ambiguous,:multiple),([Dict("x"=>1)],true,:unknown,:open_empty),
            ([Dict("x"=>1,"y"=>nothing)],true,:unknown,:open_empty)]
        _,report=solve((;contract...,rows=subset,complete))
        @test (report.status,report.resolution)==(status,kind)
        !report.complete && @test isempty(report.common)
    end
    early,partial=solve(contract;max_work=1)
    @test partial.resolution==:open_single && partial.status==:unknown && isempty(partial.common)
    cursor=T.parse_json(T.JSON.json(early.binding.cursor))
    finished,d2=solve(contract;cursor)
    @test d2==d && finished.binding.work==2
    changed,_=solve((;contract...,incidence=reverse(contract.incidence));cursor)
    @test changed.status==:unknown && changed.binding.remainder.reason==:invalidated
    changed,_=solve((;contract...,rows=rows[2:3]);cursor)
    @test changed.status==:unknown && changed.binding.remainder.reason==:invalidated
    for bad in ((;contract...,incidence=[("z","x")]),(;contract...,after="x"),
                (;contract...,rows=[Dict("x"=>1,"z"=>2)]))
        @test solve(bad)[1].status==:conflict
    end
    extra=(;contract...,ref="n",rows=[Dict("x"=>1,"y"=>1)])
    @test T.join_effect_roles([contract,extra]).status==:bound
    @test T.join_effect_roles([contract,(;extra...,event="other")]).status==:conflict
    if haskey(ENV,"TDDE_ROLE_CASES")
        T.atomic_json(ENV["TDDE_ROLE_CASES"],cases)
    end
end

@testset "公开多解进入有条件的首问，实收对照、重绑和撤证" begin
    T=TddESCat
    function scene(xs)
        frame=zeros(UInt8,7,14)
        for x in xs
            frame[3,x+1]=0x03
        end
        return frame
    end
    function entry(n,xs)
        action=Dict("id"=>n==1 ? 0 : 1)
        event=Dict{String,Any}("event_id"=>"r$n","before_ref"=>"r$(n-1)","sequence"=>n,
            "response_blob"=>"blob$n","completion"=>"confirmed","action"=>action)
        observation=T.PublicObservation("game","session",[scene(xs)],"NOT_FINISHED",0,1,action,[1,2],false)
        return (;event,observation)
    end
    before,after=entry(1,[2,8]),entry(2,[4,10])
    output=T.observed_effects(before,after)
    questions=T.competing_role_questions(output)
    q=only(questions)
    @test q.result.cases==2 && q.result.status==:ambiguous && isempty(q.result.common)
    original=T.relation_corpus([(before,after)])
    @test only(original.role_questions["r2"])==q && !original.complete
    bank=T.OnlineKnowledge()
    opened=T.unclaimed_observations(before.observation,after.observation,after.event,output.pattern,(),[],[],nothing;
        role_questions=questions)
    @test only(opened.rows).answer==0
    T.publish_observations!(bank,before.observation,after.event,"g1",opened.rows,())
    pending(x)=T.pending_observations(bank.dependencies,entry(3,x).observation,"r3")
    @test isempty(pending([2,8])) && isempty(pending([2,4])) && isempty(pending([8]))
    @test isempty(pending([2,3]))
    probe=only(pending([2]))
    @test only(T.observation_offers([probe])).observation_probe==probe
    left=entry(3,[2])
    for (xs,answer) in (([10],2),([4],1),([6],nothing),([4,5],nothing),([4,10],0))
        right=entry(4,xs)
        results=T.read_observation_probes((),[probe],left.observation,right.observation,right.event,
            T.receipt_pattern(left,right),String[])
        @test only(results).answer===answer
    end
    T.invalidate_dependents!(bank.dependencies,["r2"])
    @test isempty(pending([2]))
    right=entry(4,[4])
    unique=T.relation_corpus([(left,right)])
    @test haskey(unique.bindings,"effects-r4")
    function alternatives(output)
        contracts=T.observed_effect_interfaces(output)
        c=first(contracts)
        r=merge(only(c.rows),Dict(c.after=>"other"))
        contracts[1]=(;c...,rows=[only(c.rows),r])
        return contracts
    end
    mixed=T.relation_corpus([(left,right),(entry(5,[2]),entry(6,[6]))];
        interface_reader=x->x.event_id=="r4" ? alternatives(x) : T.observed_effect_interfaces(x))
    @test !mixed.complete && !haskey(mixed.bindings,"effects-r4") && haskey(mixed.bindings,"effects-r6")
    @test mixed.interface_failures["r4"]["result"].resolution==:multiple
    mktempdir() do dir
        store=T.RunStore(dir)
        job=joinpath(dir,"learning","job-000001")
        T.atomic_json(joinpath(job,"batch.json"),Dict("inputs"=>[["r3","r4","blob4"]]))
        T.atomic_json(joinpath(job,"observations.json"),(;mixed.dispositions,mixed.interface_failures))
        record=T.learning_dispositions(store)["r4"]
        @test record["needs_reinterpretation"] && record["interface_failures"]["result"]["cases"]==2
    end
    if haskey(ENV,"TDDE_ROLE_CASES")
        T.atomic_json(ENV["TDDE_ROLE_CASES"]*".public",(;q,opened,probe,after.event,evidence=T.public_effect_record(output)))
    end
end
