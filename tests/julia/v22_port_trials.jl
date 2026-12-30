using Test, Random

function trial_ports(E,f,trials,input;sites=[(0,0)],prior=0)
    scope=(E.quotient_scope(input),:port,prior,1)
    members=E.MemberQuotients()
    push!(members.ports,E.EffectPort(prior,1,sites))
    members.rules[scope]=f.bank
    ctx=(;trials,members,counts=Dict{Symbol,Int}())
    ctx,first(E.member_predictions(ctx,input,String[]))
end
function compare_port(E,f,trials,eager,input;sites=[(0,0)],prior=0)
    ctx,p=trial_ports(E,f,trials,input;sites,prior)
    _,q=trial_ports(E,f,eager,input;sites,prior)
    signature(r)=(r.scope,r.sites,r.observed,r.value,length(r.candidates),r.sensitive,r.invented,r.distinctions)
    @test signature(p)==signature(q)
    @test p.candidates.approved==count(r->r.verified,q.candidates)
    actual=E.member_witnesses(p.candidates)
    @test all(x->get(eager,x.identity,(0,1))[2]==0 && x.verified,actual)
    @test isempty(actual)==(q.value<0)
    @test any(x->x.sensitive,actual)==p.sensitive && any(x->x.invented,actual)==p.invented
    @test length(actual)<=2
    ctx,p,q
end
function settle_both(E,ctx,p,q,eager,actual)
    E.settle_port_trials!(ctx,p.candidates,actual)
    for x in q.candidates
        yes,no=get(eager,x.identity,(0,0))
        eager[x.identity]=(yes+(x.value==actual),no+(x.value!=actual))
    end
    @test length(ctx.trials)==length(eager)
    @test all(get(ctx.trials,id,nothing)==v for (id,v) in eager)
    @test get(ctx.counts,:member_confirmations,0)==count(x->x.value==actual,q.candidates)
    @test get(ctx.counts,:member_refutations,0)==count(x->x.value!=actual,q.candidates)
    @test get(ctx.counts,:invented_member_attempts,0)==count(x->x.invented,q.candidates)
    @test get(ctx.counts,:invented_member_correct,0)==count(x->x.invented && x.value==actual,q.candidates)
end

@testset "整组成员在交错根上的逐程序许可、撤证与完整联合结算" begin
    E=Effects
    rng=MersenneTwister(8103)
    trials=E.QuotientTrials()
    eager=Dict{Any,Tuple{Int,Int}}()
    for j in 1:24
        f=alias_case(E,3,4)
        frame=j%3==0 ? rand(rng,UInt8[1,1,2,3],1,12) : ones(UInt8,1,12)
        input=E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,frame)
        old=length(trials)
        ctx,p,q=compare_port(E,f,trials,eager,input)
        @test old==length(trials)
        settle_both(E,ctx,p,q,eager,j%5==0 ? -1 : 7)
    end
    @test !isempty(trials) && !isempty(eager)
    f=alias_case(E,2,3)
    # Commands and the *complete* translated port shape cannot transfer credit.
    f.args[4].=6
    f=merge(f,(bank=E.QuotientCatalog(),))
    E.keep_quotient_block!(f.bank,:port,f.choices,f.proof,f.args...)
    a=E.QuotientInput((6,1,0),(2,-1,-1),(0,0),1,1,ones(UInt8,1,6))
    ctx,p,q=compare_port(E,f,trials,eager,a;sites=[(1,0),(2,0)])
    settle_both(E,ctx,p,q,eager,7)
    b=E.QuotientInput((6,2,0),(2,-1,-1),(0,0),1,1,a.frame)
    @test compare_port(E,f,trials,eager,b;sites=[(2,0),(3,0)])[2].value==7
    @test compare_port(E,f,trials,eager,b;sites=[(2,0)])[2].value<0
    @test compare_port(E,f,trials,eager,b;sites=[(1,0),(2,0)])[2].value<0
end

@testset "按用途取见证，未用的并列程序保留各自反例而不计入实用" begin
    E=Effects
    db=E.QuotientTrials()
    eager=Dict{Any,Tuple{Int,Int}}()
    input=E.QuotientInput((1,-1,-1),(1,-1,-1),(0,0),1,1,ones(UInt8,1,6))
    f=alias_case(E,1,3)
    col=first(first(f.choices))[3].column
    options=only(f.choices)
    options[1]=(1,1,E.QuotientAxis((:current_kind,:identity,0),Any[col...],col))
    options[2]=(2,1,E.QuotientAxis((:previous_kind,:identity,0),Any[col...],col))
    ctx,p,q=compare_port(E,f,db,eager,input)
    settle_both(E,ctx,p,q,eager,7)
    ctx,p,q=compare_port(E,f,db,eager,input)
    @test p.candidates.approved==3
    @test [z.identity for z in E.member_witnesses(p.candidates)]==[q.candidates[j].identity for j in (1,3)]
    function issued(p)
        predictions=Dict(input.command=>(;members=[p],admitted=false))
        memory=(;quotient=(;predictions))
        forecast=(;command=input.command,quotient=(;applied=[1],enabled=false))
        only(E.paid_quotient_bindings(memory,forecast)).active
    end
    @test length(issued(p))==2
    id=q.candidates[1].identity
    eager[id]=db[id]=(1,1)
    @test db[id]==(1,1)
    ctx,p,q=compare_port(E,f,db,eager,input)
    @test p.candidates.approved==2 && p.invented && !p.sensitive && length(issued(p))==1
    @test only(p.candidates.witnesses).identity==q.candidates[3].identity
    # An unsupported competitor still blocks unanimity.
    rival=deepcopy(f)
    proof=(;classes=[1,1],table=[1],witness=(0,0))
    E.keep_quotient_block!(rival.bank,:port,E.QuotientChoices(),proof,[E.Edit[(0,0,1,256)]],
        BitSet(),["p","q"],[1,1])
    blocked=compare_port(E,rival,db,eager,input)[2]
    @test blocked.value==-1 && blocked.candidates.approved==2
    empty_choice=(;bank=E.QuotientCatalog())
    E.keep_quotient_block!(empty_choice.bank,:port,E.QuotientChoices(),proof,[E.Edit[(0,0,1,256)]],
        BitSet(),["p","q"],[1,1])
    ctx,p,q=compare_port(E,empty_choice,db,eager,input)
    settle_both(E,ctx,p,q,eager,1)
    @test compare_port(E,empty_choice,db,eager,input)[2].value==1
end

@testset "逐项复查大族，未下发不改账，失效仅约束命中读值" begin
    E=Effects
    db=E.QuotientTrials()
    f=alias_case(E,5,64)
    frame=ones(UInt8,1,320)
    input=E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,frame)
    ctx,p=trial_ports(E,f,db,input)
    @test length(p.candidates)==64^5 && isempty(db) && isempty(db.alphabet)
    E.settle_port_trials!(ctx,p.candidates,7)
    @test length(db)==64^5 && ctx.counts[:port_edges_constructed]<64^4
    ctx,p=trial_ports(E,f,db,input)
    @test p.candidates.approved==64^5 && p.value==7 && length(p.candidates.witnesses)==1
    first_id=only(p.candidates.witnesses).identity
    frame[1]=99
    ctx,p=trial_ports(E,f,db,input)
    @test length(p.candidates)==63*64^4
    E.settle_port_trials!(ctx,p.candidates,-1)
    @test db[first_id]==(1,0) && db[only(p.candidates.witnesses).identity]==(1,1)
    frame[1]=1
    ctx,p=trial_ports(E,f,db,input)
    @test p.candidates.approved==64^4 && p.value==7 && length(db)==64^5
    @test only(p.candidates.witnesses).identity==first_id
end
