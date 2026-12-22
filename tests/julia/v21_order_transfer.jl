using Test,TddESCat

@testset "跨游戏读者只见前态，重绑后逐次实收、独立撤证" begin
    T=TddESCat
    click(x)=Dict("id"=>6,"x"=>x,"y"=>2)
    function obs(game,x,c;action=Dict("id"=>0),level=0)
        f=zeros(UInt8,5,7)
        f[3,x+1]=c
        T.PublicObservation(game,"local",[f],"NOT_FINISHED",level,2,action,[1,2,6,7],false)
    end
    entry(before,id,observation)=(;event=Dict("before_ref"=>before,"event_id"=>id),observation)
    function initial(game,ref,x,c)
        previous=obs(game,x,c)
        state=T.RebindingHistory(game,ref)
        request=T.preaction_orders(state,previous,click(x),ref)
        return (;previous,state,request)
    end
    function taught(game,x,c,next;ref="source")
        src=initial(game,ref,x,c)
        after=obs(game,x,next;action=click(x))
        return only(T.settle_role_orders!(src.state,src.request,src.previous,entry(ref,"paid",after)))
    end
    a=taught("first-42",2,3,4)
    duplicate=taught("first-42",2,3,4;ref="newsession")
    @test a.root==duplicate.root && a.value==:replaced
    target=initial("second-11","start",4,9)
    r=only(target.request.roles)
    @test r.key==a.role.key && r.site!=a.role.site && isempty(r.reads)
    @test T.rebinding_comparison(a.role,r)==(:equivalent,:equivalent,:equivalent,:equivalent,:unknown,:equivalent)
    @test isnothing(r.axes.mechanism.possible)
    @test T.dimension_order(a.role.axes.object,r.axes.object;use=:plan).truth==T.unknown_truth
    @test_throws ArgumentError T.order_transfer_library("first-99",[a])
    @test_throws ArgumentError T.order_transfer_library("first-42",[a])
    @test_throws ErrorException T.order_transfer_library("other",[a,merge(duplicate,(;value=:retained))])
    @test_throws ArgumentError T.preaction_orders(target.state,target.previous,click(8),"start")
    @test_throws ErrorException T.preaction_orders(target.state,target.previous,click(4),"other")
    library=T.order_transfer_library("second-11",[duplicate,a])
    freeze=T.propose_order_transfer(library,target.request)
    @test only(freeze.proposals).expected==:replaced && only(freeze.proposals).n==1
    @test only(only(freeze.proposals).hypotheses).roots==[a.root]
    @test T.propose_order_transfer(library,target.request)==freeze
    @test_throws ErrorException T.propose_order_transfer(library,initial("third","start",4,9).request)
    stayed=obs("second-11",4,9;action=click(4))
    changed=obs("second-11",4,2;action=click(4))
    # Two futures with the identical pre-action request.
    trial=T.settle_role_orders!(deepcopy(target.state),target.request,target.previous,entry("start","alternate",changed))
    @test only(T.review_order_transfer!(deepcopy(library),freeze,trial)).result==:agreement
    @test_throws ErrorException T.settle_role_orders!(deepcopy(target.state),target.request,target.previous,
        entry("start","paid",obs("second-11",4,9;action=click(3))))
    poisoned=deepcopy(target.request)
    push!(only(poisoned.roles).axes.object.known,"late")
    @test_throws ErrorException T.settle_role_orders!(deepcopy(target.state),poisoned,target.previous,
        entry("start","paid",stayed))
    rows=T.settle_role_orders!(target.state,target.request,target.previous,entry("start","miss",stayed))
    @test only(rows).value==:retained
    altered=deepcopy(freeze)
    push!(only(altered.proposals).compatible,77)
    @test_throws ErrorException T.review_order_transfer!(library,altered,rows)
    @test isempty(library.revoked)
    report=T.review_order_transfer!(library,freeze,rows)
    @test only(report).result==:conflict && length(library.revoked)==1
    @test T.review_order_transfer!(library,freeze,rows)==report && length(library.revoked)==1
    @test_throws ErrorException T.review_order_transfer!(library,freeze,trial)
    @test_throws ErrorException T.propose_order_transfer(library,target.request)
    next=T.preaction_orders(target.state,stayed,click(4),"miss")
    @test only(next.roles).history==only(next.roles).reads==["miss"]
    @test length(only(next.roles).axes.mechanism.known)==1
    @test only(T.propose_order_transfer(library,next).proposals).status==:withdrawn
    b=taught("third",2,3,3)
    competing=T.order_transfer_library("second-11",[a,b])
    @test only(T.propose_order_transfer(competing,target.request).proposals).status==:unresolved
    removed=T.order_transfer_library("second-11",[a,b];invalid=Set([(a.game,a.event)]))
    @test only(T.propose_order_transfer(removed,target.request).proposals).expected==:retained
    sibling=initial("fourth","fourth",4,1)
    @test only(T.propose_order_transfer(T.order_transfer_library("fourth",[a]),sibling.request).proposals).expected==:replaced
    # Changed levels and isolated actions provide no false negative target.
    advanced=obs("second-11",4,1;level=1,action=click(4))
    unread=T.settle_role_orders!(target.state,next,stayed,entry("miss","level",advanced))
    @test isnothing(only(unread).value) && isempty(target.state.commands)
    @test only(T.review_order_transfer!(library,T.propose_order_transfer(library,next),unread)).result==:unread
    @test isempty(T.order_transfer_library("other",unread;invalid=Set([("second-11","miss")])).rows)
    @test isempty(T.settle_role_orders!(target.state,nothing,advanced,entry("level","iso",
        obs("second-11",4,1;level=1,action=Dict("id"=>7)))))
    @test isempty(target.state.events) && isempty(target.state.readings)
    separate=T.preaction_orders(target.state,advanced,Dict("id"=>2),"iso")
    @test length(separate.roles)==2
    @test_throws ArgumentError T.rebinding_comparison(r,only(filter(p->p.site==r.site,separate.roles)))
end
