module FactorUseTests
using Test,TddESCat
const T=TddESCat
const F=T.FactorUses
const N=T.NativeActionCategory
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

function entry(i,frame,action)
    event=Dict{String,Any}("event_id"=>"e$i","before_ref"=>"e$(i-1)","sequence"=>i,
        "completion"=>"confirmed","action"=>action,"response_blob"=>"blob$i")
    observation=T.PublicObservation("g","s",[frame],"NOT_FINISHED",0,1,action,[1,2,3],false)
    (;event,observation)
end
function scene(i,sites;mode="full",claimed=3,refuted=false,button=cld(first(sites),3))
    C=(button,-1,-1)
    action=Dict("id"=>button)
    base=ones(UInt8,1,10)
    signed=copy(base)
    signed[sites[2:end]].=2
    actual=copy(signed)
    actual[first(sites)]=refuted ? 1 : claimed
    a=entry(i,base,action)
    b=entry(i+1,actual,action)
    order=(;before="e$i",anchor="e1",selected=C,served=true,mode,
        choice=(;problem=string(first(sites)),binding="binding$i",sites,
            values=[claimed],reference=4,answers=[4]),
        reads=["e$j" for j in 1:i],build="v",catalog="c",menu=(),protection=(),seal="s$i")
    forecast=(;command=C,edits=[(0,k-1,0,1,2) for k in sites[2:end]],expects_empty=true)
    record=Dict{String,Any}("search_experiment"=>order,"action"=>action,"adjacent_effect"=>(;forecast))
    paid=(;event="e$(i+1)",order.before,order.seal,selected=C,boundary="continuous")
    (;a,b,order,record,paid)
end

function drive(k,book,groups,s;mutate=false)
    (;a,b,order,record,paid)=s
    p=F.freeze(k,book,record,a)
    record["factor_uses"]=restore(p)
    @test F.authorize(k,book,record,a)
    if mutate
        trial=deepcopy(record)
        empty!(trial["factor_uses"].uses)
        @test_throws ErrorException F.authorize(k,book,trial,a)
        @test_throws ErrorException F.feedback!(k,book,trial,a,b,groups,paid)
    end
    cold=restore(book)
    saved=deepcopy(k)
    checks=Dict("search_experiment"=>paid)
    feedback=F.settle!(k,book,record,checks,a,b,groups,nothing)
    old=(;row=T.parse_json(T.JSON.json(Dict("factor_uses"=>feedback))))
    @test feedback==F.settle!(saved,cold,record,checks,a,b,groups,old)
    (;p,feedback)
end

function scenario()
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    groups=Dict("e$i"=>"g$i" for i in 1:20)
    results=NamedTuple[]
    for (i,sites) in enumerate(([1,2,3],[1,2,3],[4,5,6],[4,5,6],[7,8,9],[7,8,9]))
        s=scene(1+i,sites;refuted=i==6)
        r=drive(k,book,groups,s;mutate=i==1)
        push!(results,r)
        @test r.feedback.retain && r.feedback.separation=="separate"
        @test length(only(r.p.uses).layers)==3 && r.feedback.state=="checked"
        @test_throws ErrorException F.feedback!(k,book,s.record,s.a,s.b,groups,s.paid)
        if i==4
            book=restore(book)
            # A new, disjoint row must not suppress the previous unsolved
            # members of the same command.
            other=scene(6,[7,8,9];button=2)
            q=F.freeze(k,book,other.record,other.a)
            @test [u.owner for u in q.uses]==["ballot","uncovered"]
        end
    end
    use(i)=only(results[i].p.uses)
    paid(i)=only(results[i].feedback.checked)
    @test all(x->x.scope=="unknown",use(1).layers)
    @test use(2).sources==["e3"]
    @test only(paid(1).edits).state=="repaired"
    @test only(paid(2).edits).teaching.state=="waiting"
    teaching=only(paid(4).edits).teaching
    @test teaching.state=="generated" && haskey(k.dependencies.owners,teaching.id)
    @test isnothing(only(use(4).edits).generated)
    child=only(use(5).edits).generated
    @test child.id==teaching.id && child.opportunity && child.image==[3,2,2]
    @test only(paid(5).edits).changed.correct
    @test results[5].feedback.surface_scores.proposed==0
    @test results[5].feedback.surface_scores.removed==2
    @test all(>(0),paid(5).comparison.references)
    @test !only(use(6).edits).generated.opportunity && !only(paid(6).edits).changed.correct
    later=scene(8,[7,8,9])
    @test isnothing(only(only(F.freeze(k,book,later.record,later.a).uses).edits).generated)
    another=scene(8,[8,9,10])
    T.invalidate_dependents!(k.dependencies,("g3",))
    @test teaching.id in k.dependencies.invalid
    @test isnothing(only(only(F.freeze(k,book,another.record,another.a).uses).edits).generated)
    for mode in ("shadow","no_retention","no_discovery")
        s=scene(8,[1,2,3];mode)
        t=drive(k,book,groups,s)
        @test mode=="no_discovery" ? t.feedback.state=="disabled" : !t.feedback.retain
    end
    groups["e9"]=groups["e5"]
    t=drive(k,book,groups,another)
    @test !t.feedback.retain && t.feedback.separation=="overlap"
end

function predecessor()
    s=scene(9,[7,8,9])
    snap=F.snapshot(s.order)
    work=T.joint_workspace(T.OnlineKnowledge())
    x=F.interface([1,2,3],["p","q","r"],[[2,0,0],[2,2,2],[1,1,0]])
    history=NamedTuple[]
    for i in 1:9
        layers=[F.factor!(work,snap,"trial$i",history,j,x.readings[j]) for j in 1:3]
        decision=F.consume(x,layers)
        actual=x.images[mod1(i,2)]
        observed=F.observe(x,decision,actual)
        push!(history,(;event="e$i",x.readings,observed.allowed))
        if i>=4
            @test decision.image==actual && decision.value==2
            @test length(layers[2].trace)==2 && first(layers[2].trace).factor.need=="reading"
            @test observed.comparisons==minimum(observed.counts)
        end
    end
end

function new_reading()
    x=F.interface([1,2],["u","v","s"],[[1,1],[2,2],[3,3]])
    view=F.mask_view(x,2)
    pair=F.mask_view(F.interface([1,2],["a","b","c"],[[1,1],[2,2],[3,1]]),2)
    firstrow=(;at=5,roots=["e3","g3"],sample=T.relation_example(view,1,[true,false]),raw=x.images)
    examples=[firstrow]
    obstruction=F.indistinguishable(examples)
    @test obstruction==[(1,1),(1,2)]
    # Two equal rows in tables with distinguishable contexts need no new
    # reading. Projection can already test for the extra row.
    a=(;sample=T.relation_example(pair,1,[true,true]))
    b=(;sample=T.relation_example(view,1,[false,false]))
    @test isempty(F.indistinguishable([a,b]))
    @test F.indistinguishable([b,(;sample=T.relation_example(view,1,[true,true]))])==[(1,1),(2,1)]
    d=(;anchor="e1",before="e4",samples=[(;event="e2",frame=UInt8[1 4]),
        (;event="e3",frame=UInt8[5 6]),(;event="e4",frame=UInt8[4 1])])
    prior=(;examples,obstruction,ports=Tuple{Int,Int}[],blocked=false,roots=["e3","g3"],support=String[])
    snap=F.snapshot(scene(4,[1,2,3]).order)
    work=T.joint_workspace(T.OnlineKnowledge())
    extension=F.language(work,d,x,snap,prior)
    @test extension.ports==[(1,-1)]
    @test extension.proof.columns==[[true,false]]
    @test extension.columns==[[false,true]]
    training=F.refined_examples(examples,extension)
    @test isempty(F.indistinguishable(training))
    @test F.indistinguishable(examples)==obstruction
    samples=[only(training).sample]
    solved=T.advance_relation!(T.relation_search(samples),samples)
    @test F.predicted_mask(solved.programs,F.refine_view(view,extension.columns))==[false,true]
    wrong=merge(d,(;before="e3"))
    @test_throws ErrorException F.language(work,wrong,x,snap,prior)
    @test isnothing(F.language(work,nothing,x,snap,prior).proof.port)
    @test isnothing(F.language(work,d,x,snap,merge(prior,(;blocked=true))).proof)
    @test_throws ErrorException F.earlier_value(d,1,-1,1)
    @test_throws ErrorException F.earlier_value(d,2,0,1)
    # A missing equality of two visible roles has priority over a longer
    # history. Neither the values nor a member address occurs in the wire.
    y=F.interface([1,2],["d","e","f","g"],[[1,1],[2,2],[7,8],[7,9]])
    row=merge(firstrow,(;raw=y.images,sample=T.relation_example(F.mask_view(y,2),1,[true,false])))
    proof=F.language(work,d,y,snap,merge(prior,(;examples=[row])))
    @test proof.ports==[(3,4)]
    push!(work.dependencies.invalid,"g3")
    @test_throws ErrorException F.language(work,d,x,snap,prior)
end

@testset "签发前多用途、独立修订、同题删法重放与失效" begin
    scenario()
    predecessor()
    new_reading()
    N.with_backend(N.contract()) do
        scenario()
        predecessor()
        new_reading()
    end
end
end
