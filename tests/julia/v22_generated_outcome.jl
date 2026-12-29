function test_handoff_outcome()
    @testset "准备和接续有实际用途但没有增加已满足的目标时，保留等价实验机会" begin
        book=G.Memory()
        source=effect("a",1,2,"u")
        start=effect("r",2,1,"v";guards=[(0,0,2),(1,0,2),(2,0,3)])
        base=G.prepare(G.Memory(),obs(),"before",menu,[row(arm,source)],[row(role,start)],8)
        @test G.freeze(base,vote(base)).version==3
        order=freeze(prepare(book,[row(arm,source)],[row(role,start)]))
        @test order.version==4
        before=entry(obs(),"before")
        mid=UInt8[2 2 3;4 4 5]
        middle=next(obs(mid;command=arm))
        ready=G.settle!(book,order,before,middle)
        @test isnothing(ready.handoff.outcome)
        demand=effect("r",2,1,"v";guards=[(2,0,3)],other=3)
        continued=prepare(book,[row(role,demand;before="after",history=[reads;"after"])];
            o=middle.observation,before="after",remaining=1)
        paid=freeze(continued;base=arm)
        @test paid.served && paid.offer.kind=="continue"
        crossing=G.settle!(deepcopy(book),paid,middle,next(obs(;level=1),"crossing";before="after"))
        @test isnothing(crossing.handoff.outcome)
        partial=G.settle!(deepcopy(book),paid,middle,next(obs(UInt8[1 2 3;4 4 5]),"miss";before="after"))
        @test isnothing(partial.handoff.outcome)
        torn=UInt8[1 1 8;4 4 5]
        # The third cell is a protected input during the first command only.
        actual=G.settle!(book,paid,middle,next(obs(torn),"return";before="after"))
        outcome=actual.handoff.outcome
        @test outcome.producer==arm && outcome.caller==role && outcome.program=="r"
        @test outcome.before=="before" && outcome.opened=="after" && outcome.event=="return"
        @test outcome.prior==outcome.hits==2 && outcome.ready==outcome.net==outcome.progress==0
        @test outcome.holds==[(2,0,3)] && isempty(actual.damage) && actual.outside==1
        @test length(book.stats)==1
        recalled=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(book))))
        @test recalled.stats==book.stats
        old=effect("r",2,1,"return";guards=start.guards)
        other=[(0,1),(1,1)]
        candidate=effect("else",4,7,"v";members=other)
        replacement=effect("new",7,9,"v";members=other,guards=[(0,1,7),(1,1,7),(2,0,3)])
        history=[reads;"after";"return";"new"]
        function reserve(b=book;first=old,second=replacement,guard=source,extra=true,h=history,
                consumer=role,options=(),screen=front)
            sample(c,es...)=row(c,es...;before="new",history=h)
            demands=extra ? [sample(consumer,first,second)] : [sample(consumer,first)]
            prepare(b,[sample(click,guard),sample(arm,candidate)],demands;before="new",o=obs(screen),options...)
        end
        result=reserve()
        transfer=result.reconsidered
        @test result.offer.command==arm && result.offer.effect.id=="new"
        @test transfer.outcome==outcome && transfer.command==click && transfer.alternatives==1
        @test transfer.redirect==result.offer.scope && transfer.attempts==0
        @test reserve(recalled).reconsidered==transfer
        @test reserve(;options=(;assess_returns=false)).offer.command==click
        @test reserve(;extra=false).offer.command==click && isnothing(reserve(;extra=false).reconsidered.redirect)
        @test reserve(;second=merge(replacement,(;guards=[replacement.guards[1:2];(2,1,5)]))).offer.command==click
        @test isnothing(reserve(;first=start).reconsidered)
        @test all(e->G.fulfillment_key(e,order.offer.plan)!=G.fulfillment_key(start,order.offer.plan),
            (merge(start,(;members=other)),merge(start,(;phase=1)),merge(start,(;value=7)),merge(start,(;prior=8))))
        changed=effect("productive",2,8,"v";guards=start.guards)
        progress=G.Memory()
        opening=freeze(prepare(progress,[row(arm,source)],[row(role,changed)]))
        G.settle!(progress,opening,before,middle)
        production=effect("productive",2,8,"v";guards=[(2,0,3)])
        resume=prepare(progress,[row(role,production;before="after",history=[reads;"after"])];
            o=middle.observation,before="after",remaining=1)
        successful=G.settle!(progress,freeze(resume;base=arm),middle,
            next(obs(UInt8[8 8 3;4 4 5]),"changed";before="after"))
        @test successful.handoff.outcome.prior==successful.handoff.outcome.ready==0
        @test successful.handoff.outcome.net==successful.handoff.outcome.hits==2
        @test isnothing(reserve(;consumer=arm).reconsidered)
        @test isnothing(reserve(;h=setdiff(history,["after"])).reconsidered)
        @test isnothing(reserve(;options=(;invalid=Set(["return"]),)).offer)
        @test isnothing(reserve(;options=(;remaining=1,)).offer)
        @test isempty(book.failed) && isempty(book.pending)
        revised=deepcopy(book)
        revised.attempted[result.offer.scope]=1
        @test reserve(revised).offer.command==click
        G.clear!(recalled)
        @test reserve(recalled).offer.command==click && isempty(recalled.stats)
        @test haskey(book.stats,G.fulfillment_key(order.offer.effect,order.offer.plan))
    end
end
