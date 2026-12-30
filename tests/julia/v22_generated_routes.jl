module GeneratedRouteTests

using TddESCat, Test
const T=TddESCat
const G=T.GeneratedRoutes
const N=T.NativeActionCategory
const front=UInt8[1 1 3; 4 4 5]
const arm=(1,-1,-1)
const role=(2,-1,-1)
const click=(6,2,1)
const menu=[arm,role,click]
const pair=[(0,0),(1,0)]
const reads=["start","u","v","w","before"]
action(c)=first(c)==6 ? T.click_action(c[2:3]) : Dict("id"=>first(c))
obs(frame=front;frames=[frame],command=role,level=0,state="NOT_FINISHED") =
    T.PublicObservation("opaque","same",frames,state,level,1,action(command),[1,2,6,7],false)
function effect(id,prior,value,src;members=pair,guards=NTuple{3,Int}[],phase=0,other=nothing)
    evidence=NamedTuple[(;value,sources=[src])]
    isnothing(other) || push!(evidence,(;value=other,sources=["w"]))
    rivals=Int[e.value for e in evidence if e.value!=value]
    (;id,members,prior,value,phase,guards,rivals,evidence,sources=sort!([s for e in evidence for s in e.sources]))
end
row(c,es...;before="before",history=reads)=(;command=c,before,reads=history,effects=NamedTuple[es...])
entry(o,before)=(;observation=o,event=Dict("event_id"=>before))
next(o,e="after";before="before")=(;observation=o,event=Dict("before_ref"=>before,"event_id"=>e))
function vote(route;base=role)
    T.task_arbitration((;action=action(base),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=route.offers,compatible_service_votes=true,source_routes=true)
end
function freeze(route;base=role)
    ar=vote(route;base)
    order=G.freeze(route,ar)
    @test order.before==route.before
    @test order.selected==T.action_key(ar.choice.action) && !ar.choice.control
    @test !order.changed || order.without!=order.selected
    order
end
prepare(book,rows,requires=();o=obs(),before="before",commands=menu,remaining=8,kw...)=
    G.prepare(book,o,before,commands,rows,requires,remaining;assess_returns=true,kw...)

include("v22_generated_outcome.jl")
function test_routes()
    N.begin_dispatch!()
    test_handoff_outcome()
    a=effect("a",1,2,"u")
    r=effect("r",2,1,"v";guards=[(0,0,2),(1,0,2),(2,0,3)])
    clash=effect("rival",1,2,"u";other=7)
    guarded=UInt8[2 2 3;4 4 5]
    @testset "实验按实际菜单与前提开放，不以奇偶、模七或平方步数控制" begin
        memory=T.InterventionMemory()
        ranked=[(;action=action(c),rank=i) for (i,c) in enumerate([menu;(7,-1,-1)])]
        choice(n)=T.intervention_offers(memory,(),obs(),ranked,Dict();explore=true,goal_learning=false,
            confirmed_count=n,adaptive=true)
        active=choice(0)
        @test all(i->choice(i)==active,1:15)
        @test [p.action["id"] for p in active]==[1,2,6]
        result=T.observe_intervention!(memory,first(active),entry(obs(),"before"),next(obs(;command=arm)),
            (;effects=());ordinal=1,adaptive=true)
        @test result.schedule.outcome==:unchanged && result.schedule.eligible_at==1
        @test first(choice(1)).action==action(arm)
    end

    @testset "实收以后相同用途第一次再用，消去不能改变判断的重复实验" begin
        # Three direct supports and one rival whose original context differs.
        function predicted(id="p"; p=[(0,0),(1,0)],guards=[(2,0,3)], rival=7,
                yes=["u","first","second"],no=["w"],value=2)
            (;id,members=p,prior=1,value,guards,phase=0,
              sources=sort!([yes;no]),rivals=[rival],
              evidence=[(;value,sources=yes),(;value=rival,sources=no)])
        end
        old=predicted()
        alt=merge(effect("other",4,8,"v";members=[(0,1),(1,1)],other=2),
            (;evidence=[(;value=8,sources=["u","v","start"]),(;value=2,sources=["w"])],
              sources=["u","v","start","w"]))
        hidden=copy(front)
        hidden[1,3]=4
        rival=(;command=arm,event="w",frame=hidden)
        proof=[(;command=arm,event=e,frame=front,writes=Dict(1=>258,2=>258)) for e in ["first","second"]]
        function choose(b;first=old,other=alt,prior=rival,extra=true,can=true,history=[reads;"first";"second"])
            rows=[row(arm,first;history)]
            extra && push!(rows,row(role,other;history))
            prepare(b,rows;observations=can ? [proof;prior] : ())
        end
        book=G.Memory()
        function pay(b,tag;seen=2,command=arm,e=old)
            c=(;key=G.decision(command,e),e.id,observed=[seen,seen],matched=e.value==seen,value=e.value)
            order=(;selected=command,predictions=[(;command,effects=[e])])
            G.account!(b,order,[c],tag)
        end
        @test all(t->t.risk.gain==0.5,choose(book).experiments)
        @test choose(book).offer.command==arm
        separate=G.Memory()
        pay(separate,"first";command=click)
        pay(separate,"second")
        @test isempty(choose(separate).rested)
        pay(book,"first")
        @test choose(book).offer.command==arm
        one=deepcopy(book)
        pay(book,"second")
        after=choose(book)
        @test after.offer.command==role && only(after.rested).opened=="first"
        @test only(after.rested).event=="second" && only(after.rested).avoided==0
        @test only(after.rested).post==[2,2] && only(after.rested).misses==[("w",2,0,3,4)]
        @test freeze(after;base=arm).selected==role
        @test freeze(choose(one);base=arm).selected==arm
        @test only(after.rested).redirect==after.offer.scope && only(after.rested).attempts==0
        @test choose(book;extra=false).offer.command==arm
        singleton=effect("singleton",4,8,"v";members=[(0,1)],other=2)
        @test choose(book;other=singleton).offer.command==arm
        uneven=deepcopy(book)
        uneven.attempted[after.offer.scope]=1
        @test choose(uneven).offer.command==arm
        prep=prepare(book,[row(arm,old;history=[reads;"first";"second"])],
            [row(role,r;history=[reads;"first";"second"])];observations=[proof;rival])
        @test !isempty(prep.plans) && prep.offer.kind=="experiment"
        @test isempty(choose(book;prior=merge(rival,(;frame=front))).rested)
        @test isempty(choose(book;can=false).rested)
        other=(;command=arm,event="v",frame=front,writes=Dict(1=>258,2=>263))
        @test isempty(prepare(book,[row(arm,old;history=[reads;"first";"second"])];
            observations=[proof;rival;other]).rested)
        @test isempty(choose(book;first=predicted(;rival=8)).rested)
        @test isempty(choose(book;first=predicted(;guards=[])).rested)
        @test isempty(choose(book;first=predicted(;p=[(0,0)])).rested)
        @test isempty(choose(book;first=predicted(;yes=["first","second"])).rested)
        @test isempty(choose(book;first=predicted(;yes=["u","v","second"])).rested)
        wrong=deepcopy(one)
        pay(wrong,"bad";seen=7)
        @test isempty(choose(wrong).rested)
        pay(wrong,"second")
        @test isempty(choose(wrong).rested)
        # A failed prediction or changed programme prevents reuse of the
        # earlier success, even if the new forecast has just recovered.
        G.align!(book,"opening")
        G.align!(book,"new")
        @test isempty(choose(book).rested)
        @test isempty(book.opportunities)
    end
    if isdefined(T,:GeneratedReads)
        @testset "从学习到的后继定义域发现下一项真实调用，不传判断列" begin
            d=T.GeneratedReads.History()
            initial=copy(front)
            changed=UInt8[2 2 3;4 4 5]
            T.GeneratedReads.begin!(d,"e0",initial)
            function learn!(i,cmd,from,to)
                diff=T.AdjacentEffects.action_frame_diff("e$i","e$(i-1)",cmd,from,[to])
                T.GeneratedReads.advance!(d,diff)
            end
            learn!(1,arm,initial,changed)
            learn!(2,role,changed,initial)
            now=obs(initial)
            reader=T.discovery_forecasts(d,now,"e2",[arm,role])
            needs=T.discovery_requirements(d,now,"e2")
            @test reader[1].effects[1].value==2 && !isempty(needs)
            journal=G.Memory()
            task=prepare(journal,reader,needs;before="e2",o=now,commands=[arm,role])
            @test task.offer.kind=="prepare" && task.offer.plan.caller==role
            locked=freeze(task)
            @test locked.changed && locked.served && locked.selected==arm
            prior=entry(now,"e2")
            arrived=next(obs(changed;command=arm),"e3";before="e2")
            tested=G.settle!(journal,locked,prior,arrived)
            @test tested.handoff.status=="ready"
            learn!(3,arm,initial,changed)
            forecast=T.discovery_forecasts(d,arrived.observation,"e3",[arm,role])
            request=prepare(journal,forecast;before="e3",o=arrived.observation,commands=[arm,role],remaining=1)
            @test request.offer.kind=="continue" && request.offer.command==role
            renewed=freeze(request;base=arm)
            paid=G.settle!(journal,renewed,arrived,next(now,"e4";before="e3"))
            @test paid.handoff.status=="executed" && only(paid.checks).matched
            learn!(4,role,changed,initial)
            after=T.discovery_forecasts(d,now,"e4",[arm,role])
            nextneeds=T.discovery_requirements(d,now,"e4")
            repeat=prepare(journal,after,nextneeds;before="e4",o=now,commands=[arm,role])
            @test !isempty(repeat.plans) && isempty(repeat.offers)
            @test only(repeat.answered).opened=="e3" && only(repeat.answered).event=="e4"
            @test only(repeat.answered).program==renewed.offer.effect.id
            @test only(repeat.answered).scope==locked.offer.scope
            @test length(journal.paid)==2 && journal.paid["prepare"]==journal.paid["continue"]==1
            abstain=freeze(repeat)
            @test !abstain.served && abstain.selected==role && abstain.answered==repeat.answered
            fresh=prepare(G.Memory(),after,nextneeds;before="e4",o=now,commands=[arm,role])
            @test fresh.offer.kind=="prepare" && freeze(fresh).selected==arm
            G.align!(journal,"e0")
            G.align!(journal,"e1")
            @test !isempty(prepare(journal,after,nextneeds;before="e4",o=now,commands=[arm,role]).offers)
        end
    end
    @testset "同一次已收正反作用同时核销多项问题，部分命中、新证据及保护域不可代用" begin
        second=[(0,1),(1,1)]
        b=effect("b",4,7,"u";members=second)
        u=effect("first",2,1,"v";guards=[(x,y,2) for (x,y) in pair])
        v=effect("second",7,4,"v";members=second,guards=[(x,y,7) for (x,y) in second])
        undo(e)=merge(e,(;guards=NTuple{3,Int}[]))
        book=G.Memory()
        plan=prepare(book,[row(arm,a,b)],[row(role,u,v)])
        locked=freeze(plan)
        middle=next(obs(UInt8[2 2 3;7 7 5];command=arm))
        G.settle!(book,locked,entry(obs(),"before"),middle)
        saved=T.parse_json(T.JSON.json(T.pack_cognition(book)))
        restored=T.unpack_cognition(saved)
        @test restored.live==book.live
        fields=saved["nodes"][saved["root"][2]][3]
        deleteat!(fields,findfirst(==(:returned),fieldnames(G.Memory)))
        @test_throws "Cognitive field schema changed" T.unpack_cognition(saved)
        call=prepare(book,[row(role,undo(u),undo(v);before="after",history=[reads;"after"])];
            o=middle.observation,before="after",remaining=1)
        paid=freeze(call;base=arm)
        missing=deepcopy(book)
        torn=copy(front)
        torn[2,1]=8
        G.settle!(missing,paid,middle,next(obs(torn),"return";before="after"))
        G.settle!(book,paid,middle,next(obs(),"return";before="after"))
        G.settle!(restored,paid,middle,next(obs(),"return";before="after"))
        @test length(book.returned)==2 && length(missing.returned)==1
        @test restored.returned==book.returned
        together(e,id)=merge(e,(;sources=[only(e.sources),id],evidence=[(;value=e.value,sources=[only(e.sources),id])]))
        one=map(e->together(e,"after"),[a,b])
        two=[together(u,"return"),together(v,"return")]
        here(c,es)=row(c,es...;before="return",history=[reads;"after";"return"])
        propose(state=book;first=one,last=two,c=arm)=
            prepare(state,[here(c,first)],[here(role,last)];before="return")
        covered=propose()
        complete=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(book))))
        @test propose(complete).answered==covered.answered
        @test length(covered.answered)==length(covered.plans)==2 && isempty(covered.offers)
        @test Set(p.program for p in covered.answered)==Set(["first","second"])
        @test length(book.attempted)==2 && book.paid["prepare"]==book.paid["continue"]==1
        @test propose(missing).offer.effect.id=="second"
        @test isempty(propose(;first=[a,b]).answered)
        @test isempty(propose(;last=[u,v]).answered)
        @test isempty(propose(;c=click).answered)
        other=merge(two[2],(;guards=[v.guards;(2,0,3)]))
        @test propose(;last=[two[1],other]).offer.effect.id=="second"
        rival=effect("b",4,7,"after";members=second,other=8)
        @test length(propose(;first=[one[1],rival]).answered)==1
        @test propose(;first=[one[1],rival]).offer.kind=="experiment"
        without=deepcopy(book)
        empty!(without.returned)
        @test freeze(propose(without)).selected==arm
        @test freeze(covered).selected==role
    end
    @testset "问题来自真实分歧，固定前缀去掉新供方，按首次实收再用核用途" begin
        book=G.Memory()
        plain=prepare(book,[row(arm,a)])
        @test isempty(plain.offers)
        @test isempty(prepare(book,[row(arm,clash)];remaining=1).offers)
        @test isempty(prepare(book,[row(arm,clash)];invalid=Set(["w"])).offers)
        @test_throws ErrorException prepare(book,[row(arm,clash;before="later")])
        @test_throws ErrorException prepare(book,[row(arm,merge(a,(;prior=8)))])
        @test_throws ErrorException prepare(book,[row(arm,merge(a,(;sources=["future"])))])
        trial=prepare(book,[row(arm,clash,clash)])
        @test length(trial.offers)==length(trial.experiments)==1
        @test only(trial.experiments).risk.gain==1 && isnothing(only(trial.experiments).chance)
        sealed=freeze(trial)
        @test sealed.changed && sealed.without==role && sealed.selected==arm && sealed.served
        @test sealed.offer.kind=="experiment" && sealed.question==only(trial.offers).probe.question
        @test_throws ErrorException G.settle!(book,sealed,entry(obs(),"before"),next(obs(guarded)))
        alter=UInt8[7 7 3;4 4 5]
        actual=next(obs(alter;command=arm))
        feedback=G.settle!(book,sealed,entry(obs(),"before"),actual)
        @test !only(feedback.checks).matched && only(feedback.checks).observed==[7,7]
        @test length(book.pending)==1 && isempty(feedback.reused)
        ar=vote(trial)
        contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),"before",(),nothing)
        c=only(contracts)
        @test c.generated_probe.question==c.question
        @test T.question_result(c,(),(;generated=feedback);event="after")==(:resolved,:generated_response)
        @test_throws ErrorException T.question_result(c,(),(;generated=feedback);event="other")
        dispatch=T.receipt_dispatch_inputs(Dict("generated_route"=>sealed),"digest","before",nothing,ar.choice)
        @test dispatch.decision_record["generated_route"]==sealed && Set(dispatch.read_events)==Set(reads)
        @test_throws ErrorException G.settle!(book,sealed,entry(obs(),"before"),actual)
        again=prepare(book,[row(arm,effect("new",1,7,"v");before="later",history=[reads;"after";"later"])];
            before="later")
        receipt=G.settle!(book,freeze(again;base=arm),entry(obs(),"later"),
            next(obs(alter;command=arm),"again";before="later"))
        @test only(receipt.reused).avoided==2 && isempty(book.pending)
        @test only(values(book.stats)).used==1
    end
    @testset "冻结命令后仅同令实验可随读，不增加选令票或领走改选" begin
        function keep(route,c;with=true)
            item=(;action=action(role),reason="ordinary")
            confirmation=(;origin="u",action=action(c))
            function run(service)
                T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,conditional=false,
                    continuing_contact=false,object_probes=false,service,confirmation,
                    generated_offers=with ? route.offers : (),compatible_service_votes=true,source_routes=true)
            end
            service=T.ServiceRound()
            first=run(service)
            push!(service.remaining,only(p.question for p in first.candidates if p.source==:repeat_confirmation))
            service.number=2
            run(service)
        end
        for c in (arm,click)
            book=G.Memory()
            trial=prepare(book,[row(c,clash)])
            q=only(trial.offers).probe.question
            ar=keep(trial,c)
            plain=keep(trial,c;with=false)
            @test ar.choice==plain.choice && ar.choice.source==:repeat_confirmation
            @test ar.ranking_ready==plain.ranking_ready && q ∉ ar.ranking_ready
            @test q in ar.ready && count(==(q),ar.served)==1
            measured=G.freeze(trial,ar)
            @test measured.companion && measured.selected==measured.without==c && !measured.changed
            now=next(obs(guarded;command=c))
            result=G.settle!(book,measured,entry(obs(),"before"),now)
            @test result.served && length(book.pending)==1 && book.paid["experiment"]==1
            @test isempty(prepare(book,[row(c,clash)]).offers)
            other=c==click ? (6,1,0) : role
            no=G.freeze(trial,keep(trial,other))
            @test !no.served && !no.companion && no.selected==other
        end
        plan=prepare(G.Memory(),[row(arm,a)],[row(role,r)])
        protected=G.freeze(plan,keep(plan,arm))
        @test !protected.companion && !protected.served
    end
    @testset "准备请求再多也不能挤掉需要分辨的实测冲突" begin
        book=G.Memory()
        cases=[row(arm,clash)]
        # Both uses compete at the very same visible state.
        option=prepare(book,cases,[row(role,r)])
        @test length(option.plans)==length(option.experiments)==1
        @test option.offer.kind=="experiment"
        order=freeze(option)
        paid=G.settle!(book,order,entry(obs(),"before"),next(obs(;command=arm)))
        @test !only(paid.checks).matched && book.paid["experiment"]==1
        rival=effect("another",4,8,"u";members=[(0,1),(1,1)],other=2)
        second=prepare(book,[row(arm,clash,rival)],[row(role,r)])
        @test !isempty(second.experiments) && second.offer.kind=="prepare"
        @test length(second.offers)==1
        action7=(;choice=(;action=Dict("id"=>7)))
        @test isnothing(G.freeze(second,action7))
    end
    @testset "目标原像不混配无共同来源的成员，保留平行准备命令和保护域" begin
        book=G.Memory()
        need=[row(role,r)]
        mixed=[effect("first",1,2,"u";members=pair[1:1]),effect("second",1,2,"v";members=pair[2:2])]
        @test isempty(prepare(book,[row(arm,mixed...)],need).offers)
        @test isempty(prepare(book,[row(arm,a)],need;remaining=1).offers)
        @test isempty(prepare(book,[row(arm,a)],need;commands=[arm]).offers)
        @test isempty(prepare(book,[row(arm,a,effect("damage",3,8,"u";members=[(2,0)],phase=1))],need).offers)
        proposal=prepare(book,[row(arm,a),row(click,a)],need)
        @test proposal.offer.kind=="prepare" && length(proposal.offers)==1
        @test sort(proposal.offer.plan.candidates)==[arm,click]
        @test proposal.offer.plan.holds==[(2,0,3)]
        @test isempty(proposal.offer.plan.universal)
        @test isempty(prepare(book,[],need;commands=[(7,-1,-1)]).offers)
        @test_throws ErrorException prepare(book,[row((6,2,0),a)],need)
        @test_throws ErrorException prepare(book,[],need;commands=[(6,64,0)])
    end
    @testset "只付当前一步，逐相位保护，重绑必须保全原成员与末端作用" begin
        book=G.Memory()
        order=freeze(prepare(book,[row(arm,a)],[row(role,r)]))
        @test order.selected==arm && order.served
        @test isnothing(book.live)
        wrong=deepcopy(guarded)
        wrong[1,3]=0
        transient=next(obs(guarded;frames=[wrong,guarded],command=arm))
        lost=G.settle!(deepcopy(book),order,entry(obs(),"before"),transient)
        @test lost.handoff.status=="violated" && lost.damage==[(1,2,0,3,0)]
        partial=deepcopy(guarded)
        partial[1,2]=1
        miss=next(obs(partial;command=arm))
        @test G.settle!(deepcopy(book),order,entry(obs(),"before"),miss).handoff.status=="refuted"
        boundary=next(obs(guarded;command=arm,level=1))
        crossing=G.settle!(deepcopy(book),order,entry(obs(),"before"),boundary)
        @test crossing.handoff.status=="boundary" && crossing.progress==1 && isempty(crossing.checks)
        reached=next(obs(guarded;command=arm))
        good=G.settle!(book,order,entry(obs(),"before"),reached)
        @test good.handoff.status=="ready" && book.live.event=="after"
        @test good.outside==0 && good.error==0 && only(good.checks).matched
        reachable=effect("r",2,1,"v";guards=[(2,0,3)])
        resume(e;kw...)=prepare(book,[row(role,e;before="after",history=[reads;"after"])];
            o=reached.observation,before="after",kw...)
        @test isempty(resume(merge(reachable,(;value=3,evidence=[(;value=3,sources=["v"])]))).offers)
        @test isempty(resume(merge(reachable,(;members=pair[2:2]))).offers)
        @test isempty(resume(reachable;invalid=Set(["u"])).offers)
        rebound=resume(reachable;remaining=1)
        @test rebound.offer.kind=="continue" && rebound.rebind.status=="natural"
        paid=freeze(rebound;base=arm)
        @test paid.selected==role && paid.served
        follow=G.settle!(book,paid,reached,next(obs(),"return";before="after"))
        @test follow.handoff.status=="executed" && isnothing(book.live)
        @test follow.handoff.opened=="after" && follow.error==0
        record=Dict("generated_route"=>order,"action"=>action(arm))
        index=Set{String}()
        knowledge=(;dependencies=(;invalid=index))
        @test isnothing(G.revision(knowledge,entry(obs(),"before"),record))
        push!(index,"v")
        stale=G.revision(knowledge,entry(obs(),"before"),record)
        @test stale.reason==:generated_sources && stale.previous!=stale.current
        empty!(index)
        push!(index,T.action_object_owner("v"))
        @test G.revision(knowledge,entry(obs(),"before"),record).excluded==["v"]
        anchored=merge(record,Dict("generated_reads"=>(;anchor="start",reads)))
        empty!(index)
        push!(index,T.action_object_owner("start"))
        @test isnothing(G.revision(knowledge,entry(obs(),"before"),anchored))
        push!(index,"start")
        @test G.revision(knowledge,entry(obs(),"before"),anchored).excluded==["start"]
        empty!(index)
        push!(index,T.action_object_owner("u"))
        @test G.revision(knowledge,entry(obs(),"before"),anchored).excluded==["u"]
        @test_throws ErrorException G.admissible((6,3,1),obs())
        @test G.admissible(click,obs())
        @test G.admissible((6,0,0),obs())
        G.align!(book,"start")
        book.pending["open"]=(;event="v")
        G.align!(book,"start")
        @test haskey(book.pending,"open") && !isempty(book.attempted)
        G.align!(book,"v")
        @test !haskey(book.pending,"open") && isempty(book.attempted) && isempty(book.paid)
        @test book.last=="return"
        @test isnothing(G.freeze(prepare(G.Memory(),[]),(;choice=(;action=Dict("id"=>7)))))
    end
end
test_routes()
N.with_backend(N.contract()) do
    test_routes()
end
end

isempty(ARGS) || include(joinpath(@__DIR__, "..", "bench", "v22_generated_routes.jl"))

include("../bench/v22_conditional_contract.jl")
include("../bench/v22_conditional_ballot_contract.jl")
include("../bench/v22_waiting_contract.jl")
