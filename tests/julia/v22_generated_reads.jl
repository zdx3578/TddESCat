module GeneratedReadTests

using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
const G=T.GeneratedReads

obs(frames,code;state="NOT_FINISHED",guid="episode",level=0) =
    T.PublicObservation("anonymous",guid,frames,state,level,1,Dict("id"=>code),[1,2,3,4,5],false)
event(n,code;prior="e$(n-1)") = Dict{String,Any}("event_id"=>"e$n","before_ref"=>prior,
    "sequence"=>n,"action"=>Dict("id"=>code),"response_blob"=>"blob$n","completion"=>"confirmed")

function turn!(history,index,n,before,frames,code)
    e=event(n,code)
    after=obs(frames,code)
    issue=T.freeze_generated_reads(history,index,before,e["before_ref"],e["action"])
    result=T.settle_generated_reads!(index,before,after,e,issue)
    delta=A.action_frame_diff(e["event_id"],e["before_ref"],T.action_key(e["action"]),last(before.frames),frames)
    G.advance!(history,delta)
    (;issue,result,after)
end

function exercise()
    d=G.History()
    index=T.DependencyIndex()
    before=obs([UInt8[1 1 1; 0 0 0]],0)
    G.begin!(d,"e0",last(before.frames))
    @test isnothing(T.generated_prediction_pair(d,"e0",(7,-1,-1)))
    @test T.generated_prediction_pair(d,"e0",(1,-1,-1)).plain==[1,1,1,0,0,0]
    @test isempty(T.discovery_forecasts(d,before,"e0",[(1,-1,-1)])[1].effects)
    frames=[UInt8[2 2 3; 0 0 0],UInt8[2 2 1; 0 0 0]]
    a=turn!(d,index,1,before,frames,1)
    @test a.issue.status=="no_samples"
    @test a.result.omissions==[(2,0,1,3,1)]
    @test length(d.groups)==2 && length(d.paths)==3
    @test all(g->allunique(g.sites),d.groups)
    @test sort!(reduce(vcat,[g.sites for g in d.groups]))==collect(1:6)
    @test all(x->!x.control,a.result.candidates)
    @test !isempty(a.result.candidates)
    @test T.settle_generated_reads!(index,before,a.after,event(1,1),a.issue)==a.result
    @test_throws ErrorException T.settle_generated_reads!(index,before,obs(reverse(frames),1),event(1,1),a.issue)
    @test_throws ErrorException T.settle_generated_reads!(index,before,a.after,event(1,1),
        merge(a.issue,(;command=(2,-1,-1))))
    @test_throws ErrorException T.generated_prediction_pair(d,"e0",(1,-1,-1))
    @test !isempty(T.discovery_requirements(d,a.after,"e1"))
    @test any(q->q.phase==1 && q.value==3,only(T.discovery_forecasts(d,a.after,"e1",[(1,-1,-1)])).effects)
    b=turn!(d,index,2,a.after,before.frames,2)
    c=turn!(d,index,3,b.after,frames,1)
    @test !isempty(c.result.repairs)
    @test all(r->r.added[1]>=0 && !("e3" in r.sources),c.result.repairs)
    @test any(q->q.status=="supported",c.result.uses)
    @test c.result.status=="settled"
    @test isempty(intersect(Set(c.issue.reads),Set(["e3"])))
    @test !isempty(c.issue.rows)
    @test haskey(index.owners,first(c.result.repairs).id)
    id=first(c.result.repairs).id
    T.invalidate_dependents!(index,["e1"])
    @test id in index.invalid
    @test_throws ErrorException T.freeze_generated_reads(d,index,c.after,"e3",Dict("id"=>1))
    (;initial=a.result,c.result)
end

@testset "从首笔真实差分生成未列名的读数，回执对齐、重放与撤证" begin
    pure=exercise()
    N.with_backend(N.contract()) do
        worker=N.CHANNEL[]
        initial=worker.kernel.sequence
        @test exercise()==pure
        @test worker.kernel.sequence>initial
    end
end

@testset "同画面同命令的不同后继只向前追查已知原件" begin
    d=G.History()
    G.begin!(d,"e0",fill(UInt8(1),1,1))
    index=T.DependencyIndex()
    current=obs([fill(UInt8(1),1,1)],0)
    for (n,(cmd,value)) in enumerate([(1,1),(3,2),(2,1),(3,3),(1,1)])
        current=turn!(d,index,n,current,[fill(UInt8(value),1,1)],cmd).after
    end
    forecast=T.freeze_generated_reads(d,index,current,"e5",Dict("id"=>3))
    @test any(r->r.added[1]>0,forecast.repairs)
    @test all(r->r.conflict[1]!=r.conflict[2] && r.values[1]!=r.values[2],forecast.repairs)
    @test all(r->issubset(r.sources,forecast.reads),forecast.repairs)
    @test all(r->r.phase==0,forecast.repairs)
    @test_throws ErrorException G.advance!(d,A.action_frame_diff("e6","e4",(3,-1,-1),last(current.frames),current.frames))
end

@testset "假设接收集合有三重冲突、单例无解、不可分以及可替代证据" begin
    cols=[[1,1,2],[1,1,3],[1,2,1]]
    choices=[Set([1,2]),Set([2,3]),Set([1,3])]
    N.with_backend(N.contract()) do
        proof=G.joint_reads(cols,choices,["a","b","c"])
        @test proof.status=="complete"
        @test proof.first.core==[1,2,3]
        @test Set(proof.minimal)==Set([[1],[2],[3]])
        @test G.joint_reads(cols,[Set{Int}(),choices[2:3]...],["a","b","c"]).status=="inconsistent_row"
        @test G.joint_reads([[1,1,1]],choices,["a","b","c"]).status=="inseparable"
    end
end

@testset "从已结试验恢复全部条件和真实窗口，屏蔽撤证来源并重算" begin
    knowledge=T.OnlineKnowledge()
    index=knowledge.dependencies
    frames=[UInt8[1 1 1;0 0 0],UInt8[2 2 1;0 0 0],UInt8[1 1 1;0 0 0],UInt8[2 2 1;0 0 0]]
    function entry(n)
        code=n==0 ? 0 : isodd(n) ? 1 : 2
        e=event(n,code)
        e["command_ref"]="command$n"
        n==0 && (e["before_ref"]=nothing)
        (;event=e,observation=obs([frames[n+1]],code))
    end
    d=G.History()
    for n in 1:3
        a,b=entry(n-1),entry(n)
        G.refresh!(d,knowledge,a.observation,a.event["event_id"])
        plan=T.freeze_generated_reads(d,index,a.observation,a.event["event_id"],b.event["action"])
        facts=T.observed_effects(a,b)
        push!(knowledge.trials,T.PublicTrial(T.motion_example(a,b),b.observation.action,facts))
        T.read_action_object!(index,a,b,facts.pattern,"d$n",(),Dict())
        T.settle_generated_reads!(index,a.observation,b.observation,b.event,plan)
    end
    after=entry(3).observation
    G.refresh!(d,knowledge,after,"e3")
    plan=T.freeze_generated_reads(d,index,after,"e3",Dict("id"=>2))
    @test plan.reads==["e0","e1","e2","e3"]
    row=Dict{String,Any}("generated_reads"=>plan,"generated_read_version"=>plan.version)
    choice=(;action=Dict("id"=>2),source=:audit,question="replay",control=false)
    ticket=T.receipt_dispatch_inputs(row,"digest","e3",nothing,choice)
    @test ticket.decision_record==row
    @test Set(ticket.read_events)==Set(plan.reads)
    epoch=T.CognitiveEpoch()
    packed=T.pack_cognition((;ticket,index);epoch)
    wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,packed.root)))
    restored=T.unpack_cognition(wire)
    @test restored.ticket==ticket
    @test G.permissions(restored.index,after,"e3",Dict("id"=>2),restored.ticket.decision_record["generated_reads"])
    push!(index.invalid,"d2")
    G.refresh!(d,knowledge,after,"e3")
    @test T.discovery_reads(d)==["e2","e3"]
    delete!(index.invalid,"d2")
    G.refresh!(d,knowledge,after,"e3")
    @test T.freeze_generated_reads(d,index,after,"e3",Dict("id"=>2))==plan
    @test_throws ArgumentError G.read_at(d,2,(0,-1))
    @test_throws ArgumentError G.read_at(d,2,(-1,1))
    @test isnothing(T.freeze_generated_reads(d,index,after,"e3",Dict("id"=>7)))
    @test G.factor_read([1,1,2],[2,2,1]).status=="factor"
    @test G.factor_read([1,1,2],[2,1,1]).witness==(1,2)
    @test G.factor_read([1,1,2],[2,2,-1]).status=="partial"
end

@testset "压缩读法跨命令失败，撤局部、接收、重做与新前缀再用" begin
    function cycle(suppress)
        d=G.History()
        index=T.DependencyIndex()
        current=obs([UInt8[1 0]],0)
        G.begin!(d,"e0",last(current.frames))
        out=NamedTuple[]
        for (n,(cmd,x,y)) in enumerate([(1,2,1),(2,1,1),(1,1,0),(1,2,1),(2,1,0),
                                          (3,1,0),(1,2,1),(2,1,0),(3,1,0)])
            r=turn!(d,index,n,current,[UInt8[x y]],cmd)
            push!(out,r)
            if !suppress
                verdict(q;invalid=index.invalid)=T.StepReview.read_verdict(r.issue,q,current,r.after,event(n,cmd);invalid)
                paid=verdict(r.result)
                @test paid.status=="settled"
                @test paid.payments==sum(u->length(u.members),r.result.uses;init=0)
                if n==6
                    lost=filter(f->f.scope=="reduced",r.result.failures)
                    @test !isempty(lost)
                    without=filter(f->f.scope!="reduced",r.result.failures)
                    @test_throws ErrorException verdict(merge(r.result,(;failures=without)))
                    @test_throws ErrorException verdict(merge(r.result,(;failures=[r.result.failures;lost])))
                    @test_throws ErrorException verdict(merge(r.result,(;trials=NamedTuple[])))
                    @test_throws ErrorException verdict(r.result;invalid=String[])
                    @test_throws ErrorException verdict(merge(r.result,(;feedback=merge(r.result.feedback,(;received=NamedTuple[])))))
                    for changes in ((;reason="conflicting_output"),(;id="fabricated"),(;scope="endpoint"),
                                    (;members=[(1,1)]),(;actual=-1),(;expected=-1))
                        failures=[f===first(lost) ? merge(f,changes) : f for f in r.result.failures]
                        @test_throws ErrorException verdict(merge(r.result,(;failures,)))
                    end
                end
            end
            current=r.after
            if n==6
                notice=first(r.result.feedback.received)
                @test notice.scope in index.invalid && haskey(index.owners,notice.scope)
                @test notice.id ∉ index.invalid && notice.source ∉ index.invalid
                @test notice.loss=="e6"
                suppress && T.invalidate_dependents!(index,[notice.id])
            end
        end
        out
    end
    rows=cycle(false)
    notice=first(rows[6].result.feedback.received)
    modified=only(filter(r->r.notice==notice.id,rows[7].result.feedback.processed))
    @test modified.guard==(0,0,G.code((1,-1,-1)))
    trial=only(filter(r->r.notice==notice.id,rows[9].result.feedback.reused))
    @test trial.revision==modified.revision
    @test trial.without==2 && trial.predicted==1 && trial.actual==[1] && trial.improved==1
    @test trial.loss=="e6" && trial.processed=="e7" && trial.event=="e9"
    deleted=cycle(true)
    @test all(r->r.notice!=notice.id,deleted[7].result.feedback.processed)
    @test all(r->r.notice!=notice.id,deleted[9].result.feedback.reused)
    @test deleted[9].issue.image==rows[9].issue.image
    @test deleted[9].issue.command==rows[9].issue.command
end

@testset "缺失不是反例，联合删除只有真实异答才给资格" begin
    d=G.History()
    G.begin!(d,"e0",fill(UInt8(1),1,1))
    for n in 1:3
        G.advance!(d,A.action_frame_diff("e$n","e$(n-1)",(min(n,2),-1,-1),copy(d.frame),[copy(d.frame)]))
    end
    q=(;value=1,path=[(1,0,G.code((2,-1,-1)))],active=[3],steps=NamedTuple[])
    c=G.joint_conditions(d,(1,-1,-1),[2,2,1],q)
    @test c.status=="missing_read" && c.missing==[1] && isempty(c.keys)
end

@testset "准备动作保留真实外部端口，不把同色误当已经可用" begin
    d=G.History()
    G.begin!(d,"e0",UInt8[1 3 0])
    frames=[UInt8[1 2 0],UInt8[4 2 0]]
    for i in 1:2
        G.advance!(d,A.action_frame_diff("e$i","e$(i-1)",(1,-1,-1),copy(d.frame),[frames[i]]))
    end
    action=only(T.discovery_requirements(d,obs([d.frame],1),"e2"))
    effect=only(filter(r->r.value==4,action.effects))
    @test Set(effect.guards)==Set([(0,0,1),(1,0,2)])
    @test effect.sources==["e2"]
    @test only(effect.guard_witnesses).counterexample=="e1"
    @test only(effect.guard_witnesses).guard==(1,0,2)
    G.advance!(d,A.action_frame_diff("e3","e2",(1,-1,-1),copy(d.frame),[UInt8[4 3 0]]))
    @test all(r->all(e->e.value!=4,r.effects),T.discovery_requirements(d,obs([d.frame],1),"e3"))
end

@testset "同一证据纤维只核算一次，逐命令和新事件重新绑定" begin
    d=G.History()
    G.begin!(d,"a",UInt8[1 1 1])
    for (before,event,cmd,value) in (("a","b",1,2),("b","c",2,1))
        G.advance!(d,A.action_frame_diff(event,before,(cmd,-1,-1),d.frame,[fill(UInt8(value),1,3)]))
    end
    answers=only(d.groups).answers
    a=G.query(d,(1,-1,-1),answers)
    @test a.status=="known" && a.active==[1] && only(a.steps).alternatives==[(0,i) for i in 0:3]
    b=G.query(d,(2,-1,-1),answers)
    @test b.status=="known" && b.active==[2] && only(b.steps).removed==1
    @test length(d.port_groups)==1 && length(d.gains)==1
    @test length(d.port_groups[(1,2)].representatives)==2
    G.advance!(d,A.action_frame_diff("d","c",(1,-1,-1),d.frame,[UInt8[1 2 2]]))
    @test isempty(d.port_groups) && isempty(d.gains)
    @test G.query(d,(1,-1,-1),first(d.groups).answers).status!="known"
end

@testset "保持全部合取限制，按请求改绑，不展开独立分支的乘积" begin
    conditions=[[i,i+1] for i in 1:2:99]
    columns=[Int[1;[Int(j ∉ edge) for edge in conditions]] for j in 1:100]
    N.with_backend(N.contract()) do
        initial=N.CHANNEL[].kernel.sequence
        raw=G.prove_conditions(columns,conditions)
        @test N.CHANNEL[].kernel.sequence-initial==1
        @test raw.status=="factored"
        @test length(raw.minimal)<=51
        @test all(key->length(key)==50 && all(e->!isdisjoint(key,e),conditions),raw.minimal)
        @test all(k->any(key->k ∉ key,raw.minimal),first(raw.minimal))
        @test isnothing(G.rebind_condition(conditions,[1,2]))
        @test G.rebind_condition(conditions,collect(1:2:99))==collect(2:2:100)
    end
end

@testset "同前缀不同命令，未提供成员与问题的角色迁移" begin
    prior=UInt8[5 5 0 5 5; 2 2 0 2 2]
    first=copy(prior)
    first[:,1:2].=UInt8[4 4;1 1]
    last=copy(prior)
    last[:,4:5].=UInt8[4 4;1 1]
    a=A.action_frame_diff("a","p",(6,1,0),prior,[first];menu=[6])
    b=A.action_frame_diff("b","p",(6,4,0),prior,[last];menu=[6])
    fresh=UInt8[0 0 5 5 0;0 0 2 2 0]
    model=G.transfer_program([a,b])
    @test length(model.charts)==2
    @test isempty(G.transfer_program([a]).charts)
    ready=G.transfer_apply(model,fresh,[(6,3,0)])
    @test length(only(ready).claims)==2
    @test Set(r.value for r in only(ready).claims)==Set([4,1])
    @test all(q->q.new_binding && !q.control,only(ready).claims)
    @test all(q->Set(q.sources)==Set(["a","b"]),only(ready).claims)
    fresh[1,4]=7
    @test length(only(G.transfer_apply(model,fresh,[(6,3,0)])).claims)==1
    changed=A.action_frame_diff("c","q",(6,4,0),prior,[last];menu=[6])
    @test_throws ErrorException G.transfer_program([a,changed])
    @test_throws ErrorException G.transfer_program([a,a])
    N.with_backend(N.contract()) do
        @test G.transfer_program([a,b])==model
    end
end

@testset "单条生成读数被撤时收回该解释并重绑等价端口" begin
    d=G.History()
    G.begin!(d,"e0",UInt8[1 1])
    x=T.DependencyIndex()
    current=obs([UInt8[1 1]],0)
    for (n,(cmd,v)) in enumerate([(1,2),(2,1),(1,2),(2,1)])
        r=turn!(d,x,n,current,[UInt8[v v]],cmd)
        current=r.after
    end
    action=Dict("id"=>1)
    first=T.freeze_generated_reads(d,x,current,"e4",action)
    initial=only(first.rows)
    @test initial.status=="known" && initial.value==2
    id=only(initial.causes)
    @test haskey(x.owners,id)
    T.invalidate_dependents!(x,[id])
    @test_throws ErrorException G.permissions(x,current,"e4",action,first)
    second=T.freeze_generated_reads(d,x,current,"e4",action)
    @test second.reads==first.reads && second.rows[1].value==initial.value
    @test isdisjoint(second.rows[1].causes,x.invalid)
    @test second.rows[1].path!=initial.path
    clone=deepcopy(x)
    confirmed=T.settle_generated_reads!(clone,current,obs([UInt8[2 2]],1),event(5,1),second)
    @test_throws ErrorException T.freeze_generated_reads(d,clone,current,"e4",action)
    @test all(u->u.id!=id,confirmed.uses)
    @test any(u->u.status=="supported",confirmed.uses)
    T.invalidate_dependents!(x,second.rows[1].causes)
    third=T.freeze_generated_reads(d,x,current,"e4",action)
    @test third.rows[1].value==initial.value
    T.invalidate_dependents!(x,third.rows[1].causes)
    blocked=T.freeze_generated_reads(d,x,current,"e4",action)
    @test blocked.rows[1].status=="withdrawn"
    @test isempty(blocked.rows[1].causes)
end
end
