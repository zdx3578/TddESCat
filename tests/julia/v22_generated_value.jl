module GeneratedValueTests
using Test, TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
const N=T.NativeActionCategory
const arm=(1,-1,-1)
const caller=(2,-1,-1)
const click=(6,2,1)
const menu=[arm,caller,click]
const initial=UInt8[1 1 3;4 4 5]
const ready=UInt8[2 2 3;4 4 5]
const members=[(0,0),(1,0)]
const base=["a","b","c","d","before"]

function obs(frame=initial,cmd=caller;frames=[frame],level=0)
    T.PublicObservation("test","one",frames,"NOT_FINISHED",level,1,G.action(cmd),[1,2,6,7],false)
end
entry(event,o=obs())=(;event=Dict("event_id"=>event),observation=o)
function arrived(order,event,o)
    (;event=Dict("before_ref"=>order.before,"event_id"=>event,"action"=>o.action,"completion"=>"confirmed"),
        observation=o)
end

function effect(id,old,value,src;guards=G.Clause[],rival=nothing,sites=members)
    evidence=NamedTuple[(;value,sources=[src])]
    isnothing(rival) || push!(evidence,(;value=rival,sources=["d"]))
    (;id,members=sites,prior=old,value,phase=0,guards,evidence,rivals=Int[r.value for r in evidence[2:end]],
        sources=sort!(vcat([r.sources for r in evidence]...)))
end
function proposal(book,history=base;options=menu,enabled=true,invalid=Set{String}(),o=obs())
    before=last(history)
    row(command,e)=(;command,effects=[e],before,reads=history)
    guards=[(0,0,2),(1,0,2),(2,0,3)]
    goal=effect("r",2,1,"b";guards)
    forecasts=[row(c,effect("pre",1,2,c==arm ? "a" : "c")) for c in options if c!=caller]
    G.prepare(book,o,before,menu,forecasts,[row(caller,goal)],4;invalid,assess_value=enabled)
end
function issue(route)
    item=only(route.offers)
    ar=(;choice=(;item.action),served=[item.probe.question],ranking_ready=[item.probe.question],
        compatible_service_votes=true)
    G.freeze(route,ar)
end
function settle(book,order,tag,o=obs(ready,order.selected);prior=obs())
    G.settle!(book,order,entry(order.before,prior),arrived(order,tag,o))
end

function pair!(book,history,number;dirty=false,teardown=false)
    request=issue(proposal(book,history))
    @test request.version===5 && request.offer.kind=="prepare"
    transient=UInt8[2 2 3;9 4 5]
    first=obs(ready,request.selected;frames=dirty ? [transient,ready] : [ready])
    opened="opened$number"
    receipt=settle(book,request,opened,first)
    @test receipt.handoff.status=="ready" && isempty(receipt.valuation.completed)
    @test receipt.valuation.opened.outside==0 && receipt.valuation.opened.windows==(dirty ? 2 : 0)
    push!(history,opened)
    changed=effect("r",2,1,"b";guards=[(2,0,3)])
    projection=(;command=caller,before=opened,reads=history,effects=[changed])
    route=G.prepare(book,first,opened,menu,[projection],[],1;assess_value=true)
    @test route.offer.kind=="continue" && route.offer.command==caller
    continuation=issue(route)
    event="done$number"
    last=teardown ? obs(UInt8[1 2 3;4 4 5],caller) : obs()
    result=settle(book,continuation,event,last;prior=first)
    row=only(result.valuation.completed)
    @test row.complete==!teardown && row.hits==2-teardown && row.net==-teardown
    @test row.actions==2 && row.delay==1 && row.progress==0 && row.touched==dirty
    @test row.before==request.before && row.opened==opened && row.event==event
    push!(history,event)
    request.selected
end

function experimental(book,h;enabled=true,choices=[arm,click],other=7,phase=0,o=obs())
    before=last(h)
    rows=map(choices) do c
        mark=effect("rival",1,1,c==arm ? "a" : "b";rival=other)
        (;command=c,before,reads=h,effects=[merge(mark,(;phase,))])
    end
    G.prepare(book,o,before,menu,rows,[],3;assess_value=enabled)
end

function experimental_pair!(book,h,i;dirty=false)
    order=issue(experimental(book,h))
    c=order.selected
    transient=UInt8[1 1 3;4 9 5]
    first=obs(initial,c;frames=dirty ? [transient,initial] : [initial])
    start=settle(book,order,"pre$i",first)
    @test start.served && length(book.pending)==1 && isempty(start.valuation.completed)
    push!(h,start.event)
    # This command is already required by another supplier and receives
    # no new experimental vote, but settles the old observation.
    route=experimental(book,h;choices=[c])
    @test isnothing(route.offer)
    paid=G.freeze(route,(;choice=(;action=G.action(c)),served=String[],compatible_service_votes=false))
    receipt=settle(book,paid,"post$i",obs(initial,c);prior=first)
    @test isempty(book.pending) && !receipt.served && only(receipt.reused).avoided==0
    use=only(receipt.valuation.completed)
    @test use.opened==start.event && use.delay==use.actions==1 && use.displaced==0
    @test use.hits==2 && use.windows==2*Int(dirty) && use.complete
    push!(h,receipt.event)
    c
end

function test_experimental()
    book=G.Memory()
    h=copy(base)
    @test experimental_pair!(book,h,1;dirty=true)==arm
    @test experimental_pair!(book,h,2)==click
    @test issue(experimental(book,h;enabled=false)).selected==arm
    chosen=issue(experimental(book,h))
    @test chosen.selected==click && chosen.valuation.compared==1
    @test chosen.valuation.alternative.history.upper[end]==-1
    @test chosen.valuation.prior.history.lower[7]==-2
    @test G.check_valuation(book,chosen)
    mask=merge(chosen,(;reads=setdiff(chosen.reads,["pre1"])))
    @test_throws ErrorException G.check_valuation(book,mask)
    switched=merge(chosen,(;valuation=merge(chosen.valuation,(;authority=true))))
    @test_throws ErrorException G.check_valuation(book,switched)
    @test isnothing(issue(experimental(book,h;phase=1)).valuation.alternative)
    next=settle(book,chosen,"resumed",obs(initial,click))
    @test isempty(next.valuation.completed)
    G.clear!(book)
    @test issue(experimental(book,h)).selected==arm
end

function test_value()
    N.begin_dispatch!()
    @testset "同一观察首次真实再用，动作代价与位置时间窗分开" begin
        test_experimental()
    end
    @testset "异单位逐维比较，仅移交可比较且已付款的完整机会" begin
        book=G.Memory()
        history=copy(base)
        @test issue(proposal(book,history;enabled=false)).version==3
        @test issue(proposal(book,history)).selected==arm
        @test pair!(book,history,1;dirty=true)==arm
        @test pair!(book,history,2)==click
        old=issue(proposal(book,history;enabled=false))
        new=issue(proposal(book,history))
        @test old.selected==arm && new.selected==click
        @test G.check_valuation(book,new) && new.valuation.compared==1 && !new.valuation.authority
        @test new.valuation.prior.scope==old.offer.scope && new.valuation.alternative.scope==new.offer.scope
        @test old.offer.plan==new.offer.plan
        @test issue(proposal(book,history;o=obs(;level=1))).selected==arm
        @test isnothing(proposal(book,history;invalid=Set(["done2"])).offer)
        dropped=setdiff(history,["opened2"])
        @test issue(proposal(book,dropped)).selected==arm
        @test issue(proposal(book,history;options=[arm,caller])).selected==arm
        clone=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(book))))
        @test issue(proposal(clone,history))==new
        bad=merge(new,(;valuation=merge(new.valuation,(;compared=2))))
        @test_throws ErrorException G.check_valuation(book,bad)
        @test_throws ErrorException settle(book,bad,"tampered")
        @test issue(proposal(book,history))==new
        cut=settle(book,new,"boundary",obs(ready,click;level=1))
        @test isempty(cut.valuation.completed) && only(cut.valuation.unpriced).reason=="boundary"
        @test cut.valuation.progress==1 && isempty(book.stats)
        @test issue(proposal(book,history)).selected==arm
    end
    @testset "保护、未实用和终点失败不补造后继" begin
        order=issue(proposal(G.Memory()))
        book=G.Memory()
        damage=obs(ready,arm;frames=[UInt8[2 2 9;4 4 5],ready])
        actual=settle(book,order,"failed",damage)
        @test actual.valuation.opened.violations==1
        @test isempty(actual.valuation.completed) && only(actual.valuation.unpriced).reason=="violated"
        @test isnothing(book.live)
        @test_throws ErrorException settle(book,order,"duplicate",damage)
        @test isempty(book.pending)
        @test pair!(G.Memory(),copy(base),3;teardown=true)==arm
    end
end
test_value()
N.with_backend(N.contract()) do
    test_value()
end
end
