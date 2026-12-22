using Test,TddESCat

@testset "付费历史的跨游戏投影不跨用途授权" begin
    T=TddESCat
    function row(g;k=(1,1,1,1,3,0),y=:replaced,site=(1,1))
        (;game=g,parents=[g*"e"],ancestry=[g*"first"],before=g*"e",root=g*"r",event=g*"n",
            group=g*"n",views=[g*"old",g*"new"],point=false,site,columns=k,value=y)
    end
    a=row("a")
    b=row("b")
    c=row("c";k=(2,1,1,1,3,0),y=:retained)
    d=row("d";k=(1,1,1,2,3,0),y=:partial)
    source=[a,b,c,d]
    lib=T.transition_library("held-9",[source;a])
    query=(game="held-9",action=Dict("id"=>1),root="request",before="new",
        views=["one","two"],parents=["new"],ancestry=["initial"])
    function solve(lib,k=a.columns,q=query)
        T.transition_plan!(lib,T.transition_domain(lib,q),k)
    end
    @test length(lib.rows)==4
    @test lib.catalog==T.transition_library("held-9",reverse(source)).catalog
    @test_throws ArgumentError T.transition_library("a-v2",source)
    @test_throws ErrorException T.transition_library("held",[source;merge(a,(value=:partial,))])
    @test_throws ErrorException T.transition_library("held",[a,merge(b,(views=a.views,))])
    @test_throws ErrorException T.transition_library("held",[a,merge(b,(parents=a.parents,before=a.before,))])
    @test_throws ErrorException T.transition_library("held",[merge(a,(group="other",))])
    @test_throws ErrorException T.transition_library("held",[merge(a,(ancestry=String[],))])
    @test_throws ErrorException T.transition_library("held",[merge(a,(columns=(1,1,1,1,3,3),))])
    @test_throws ErrorException solve(lib,a.columns,merge(query,(game="another",)))
    @test solve(lib,(1,1,0,1,0,0)).status==:missing_history
    @test solve(T.transition_library("held-9",[a,row("a";site=(2,2))])).status==:insufficient_families
    projection=solve(lib)
    p=only(projection.proofs)
    @test projection.status==:proposed && p.mask==9 && p.opposite==[3,4]
    @test p.origins==["a","b"] && p.roots==2 && p.n==2
    @test solve(lib)===projection
    for field in ((parents=a.parents,),(ancestry=a.ancestry,),(views=a.views,))
        alias=merge(query,field)
        @test isempty(solve(lib,a.columns,alias).proofs)
    end
    for id in ("ae","afirst","an","ar")
        reduced=T.transition_library("held-9",source;withdrawn=Set([("a",id)]))
        @test length(reduced.rows)==3 && isempty(solve(reduced).proofs)
    end
    @test T.transition_library("held-9",source;withdrawn=Set([("elsewhere","ae")])).catalog==lib.catalog
    other=T.transition_library("held-9",[source;row("e")])
    @test only(solve(other).proofs).roots==3
    @test only(solve(T.transition_library("held-9",[source;row("e")];withdrawn=Set([("a","ar")]))).proofs).roots==2
    @test solve(T.transition_library("held-9",[source;row("f";y=:partial)])).status==:unresolved
end

@testset "前驱错置、付款边界、先验撤回与整动作冻结" begin
    T=TddESCat
    target="trial-93"
    action=Dict("id"=>1)
    frame=fill(UInt8(2),4,4)
    other=fill(UInt8(3),4,4)
    obs(f)=T.PublicObservation(target,"trial",[f],"NOT_FINISHED",0,2,action,[1,2],false)
    history=T.RebindingHistory(target,"first")
    state=T.TransitionHistory(target,"first")
    function prepare(f)
        q=T.preaction_orders(history,obs(f),action,state.before)
        p=T.transition_inputs!(state,q,f)
        @test p==T.transition_inputs!(state,q,f)
        return q,p
    end
    function settle(q,p,f,endframe,ref,group)
        entry=(;event=Dict("event_id"=>ref,"before_ref"=>q.before),observation=obs(endframe))
        rows=T.settle_role_orders!(history,q,obs(f),entry)
        @test_throws ErrorException T.settle_transition_inputs!(state,p,f .+ UInt8(1),rows,group)
        paid=T.settle_transition_inputs!(state,p,f,rows,group)
        @test T.settle_transition_inputs!(state,p,f,rows,group)==paid
        @test_throws ErrorException T.settle_transition_inputs!(state,p,f,rows,"new-group")
        return paid
    end
    q,p=prepare(frame)
    @test only(p.binding).columns==(7,1,0,5,0,0)
    @test_throws ErrorException T.transition_boundary!(state,state.before,"reset")
    @test isempty(T.transition_rows(p,settle(q,p,frame,other,"second","second")))
    q,p=prepare(other)
    @test only(p.binding).columns==(7,1,1,5,3,0) && p.parents==["second"]
    @test length(p.ancestry)==1 && length(p.views)==2
    @test isempty(T.transition_rows(p,settle(q,p,other,frame,"third",nothing)))
    q,p=prepare(frame)
    @test only(p.binding).columns[5]==0 && isempty(p.parents)
    settle(q,p,frame,other,"fourth","fourth")
    q,p=prepare(other)
    function item(g)
        (;game=g,parents=[g*"e"],ancestry=[g*"first"],before=g*"e",root=g*"r",event=g*"n",
            group=g*"n",views=[g*"old",g*"new"],point=false,site=(1,1),columns=(7,1,1,5,3,0),value=:replaced)
    end
    function setup()
        T.transition_study(T.transition_library(target,item.(["a","b"])))
    end
    book=setup()
    offer=T.transition_trial!(book,state,p)
    @test offer==T.transition_trial!(book,state,p)
    @test only(offer.votes).expected==:replaced
    @test_throws ErrorException T.transition_trial!(book,state,merge(p,(before="invented",)))
    @test_throws ErrorException T.transition_paid!(book,state,offer,(;event="invented"))
    gone=deepcopy(book)
    T.invalidate_dependents!(gone.book.index,[gone.manifest.prior.id])
    receipt=settle(q,p,other,other,"fifth","fifth")
    @test_throws ErrorException T.transition_paid!(book,state,offer,merge(receipt,(event="forged",)))
    @test !T.transition_paid!(gone,state,offer,receipt).live && isempty(gone.retired)
    result=T.transition_paid!(book,state,offer,receipt)
    @test result.withdrawals==[(1,1)] && length(book.retired)==1
    @test T.transition_paid!(book,state,offer,receipt)==result
    q,p=prepare(other)
    @test only(p.binding).columns[5:6]==(1,3) && p.parents==["fourth","fifth"]
    @test only(T.transition_trial!(book,state,p).votes).status==:withdrawn
    @test only(T.transition_trial!(setup(),state,p).votes).status==:probe
    settle(q,p,other,other,"sixth","fourth")
    @test isempty(state.window)
    T.transition_boundary!(state,"sixth","reset")
    @test_throws ErrorException T.transition_boundary!(state,"reset","sixth")
end
