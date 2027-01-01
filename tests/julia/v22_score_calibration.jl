module CalibrationTests
using Test, TddESCat
const T=TddESCat
const C=T.ScoreCalibration
const cmd=(6,3,4)
const alt=(6,4,3)
const menu=[cmd,alt,(7,-1,-1)]
const classes=[C.input("x","left",0.0;terms=["x"=>1.0]),C.input("y","right",0.0;terms=["y"=>1.0])]
ticket(m,rows=classes;prefix="p$(length(m.events))",command=cmd)=C.prepare(m,prefix,"world",command,menu,rows)
pay(m,f,event="e",actual="x";group=event,sent=cmd,echo=sent,kwargs...)=
    T.pullback_scores!(m,f,f.data.prefix,sent,echo,event,group,actual;kwargs...)

@testset "逆拓扑拉回，事件去重与共享子式贡献" begin
    m=C.Model()
    f=ticket(m)
    @test f.probabilities==[0.5,0.5]
    @test pay(m,f;sent=alt).status==:not_sent
    @test pay(m,ticket(m;command=(6,1,1))).status==:unavailable
    @test_throws ArgumentError pay(m,f;echo=alt)
    @test_throws ArgumentError pay(m,f;sent=(6,1,1))
    altered=deepcopy(f)
    push!(altered.inputs[1].terms,"fictitious"=>2.0)
    @test_throws ArgumentError pay(m,altered)
    altered=deepcopy(f)
    altered.probabilities[2]=0.88
    @test_throws ArgumentError pay(m,altered)
    result=pay(m,f)
    @test result.gradient==Dict("x"=>-0.5,"y"=>0.5)
    @test result.seed==[-0.5,0.5] && result.loss≈log(2.0) && result.brier≈0.5
    @test f.probabilities==[0.5,0.5] && first(ticket(m).probabilities)>0.5
    @test pay(m,f).status==:repeated_event
    @test pay(m,ticket(m),"other";group="e").status==:repeated_group
    @test pay(m,f,"stale").status==:repeated_use
    @test pay(m,ticket(m),"missing",nothing).status==:missing
    @test pay(m,ticket(m),"same";group="right").status==:same_source
    @test pay(m,ticket(m),"new","z").status==:coverage_gap
    @test pay(m,ticket(m,C.Input[]),"zero").status==:uncovered
    @test pay(m,ticket(m),"off";enabled=false).status==:disabled
    @test pay(m,ticket(m),"boundary";comparable=false).status==:incomparable
    @test length(m.history)==m.version==1
    C.withdraw!(m,["gone"])
    @test pay(m,ticket(m),"gone").status==:withdrawn
    @test_throws ArgumentError C.input("x","left",NaN)
    @test_throws ArgumentError C.input("x","left",1.0;terms=["q"=>Inf])
    @test_throws ArgumentError ticket(m,[classes;C.input("x","left",2.0)])
    @test ticket(m,[classes;classes[1]]).probabilities==ticket(m).probabilities
    @test length(ticket(m,[classes;C.input("x","another",0.0)]).probabilities)==2
    @test ticket(C.Model(),[C.input("a","a",5000.0),C.input("b","b",-5000.0)]).probabilities==[1.0,0.0]

    rows=[C.input("a","p",0.1;terms=["shared"=>2.0,"shared"=>2.0,"a"=>1.0]),
          C.input("a","q",0.3;terms=["a"=>1.0]),
          C.input("b","r",-0.7;terms=["shared"=>2.0,"b"=>1.0]),
          C.input("c","p",1.6;terms=["c"=>1.0])]
    theta=Dict("shared"=>-0.2,"a"=>1.0,"b"=>0.8,"c"=>0.04)
    eval_at(w)=C.forward(rows,w)
    back=C.backward(eval_at(theta),"a")
    @test length(eval_at(theta).t.products)==4
    @test back.gradient["shared"]≈2*(back.seed[1]+back.seed[2])
    h=1e-5
    for k in keys(theta)
        loss(delta)=-first(eval_at(merge(theta,Dict(k=>theta[k]+delta))).logp)
        @test isapprox((loss(h)-loss(-h))/(2*h),back.gradient[k];atol=1e-9)
    end
end

@testset "撤回后从首个受影响的参数版本重放" begin
    m=C.Model()
    for (i,x) in enumerate(["x","y","x","y"])
        @test pay(m,ticket(m),"e$i",x).status==:updated
    end
    stale=ticket(m;prefix="pending")
    summary=C.withdraw!(m,["e2"])
    @test summary.removed==["e2"] && summary.replayed==["e3","e4"]
    @test_throws ArgumentError pay(m,stale,"e5")
    control=C.Model()
    for (event,x) in [("e1","x"),("e3","x"),("e4","y")]
        pay(control,ticket(control),event,x)
    end
    @test m.parameters==control.parameters
    @test C.withdraw!(m,["right"]).removed==["e1","e3","e4"]
    @test isempty(m.parameters) && isempty(m.history)
    @test ticket(m).data.labels==["x"]
    @test isempty(C.withdraw!(m,["right"]).removed)
end

@testset "旧似然与新校准按事件互斥，结构禁止保留" begin
    m=C.Model()
    scope="S"
    stratum="question"
    models=[(;id=x,prior=0.5) for x in ("u","v")]
    labels=Dict("u"=>"x","v"=>"y")
    f(evaluations)=T.circuit_score_ticket(m,"p",scope,stratum,cmd,menu,models,evaluations,labels)
    original=f(Dict())
    @test original.probabilities==[0.5,0.5]
    pay(m,original,"receipt")
    outcome(id,status,mass)=Dict("id"=>id,"status"=>status,"log_probability"=>log(mass))
    evaluation(row)=Dict("receipt"=>Dict("scope"=>scope,"stratum"=>stratum,
        "members"=>[row,outcome("v","scored",0.125)]))
    observed=evaluation(outcome("u","scored",0.875))
    old=T.circuit_member_weights(observed,scope,stratum,models)
    @test isapprox(old.weights["u"],0.875)
    # Using that likelihood a second time would assign extra weight to x.
    @test f(observed).probabilities==f(Dict()).probabilities
    @test f(evaluation(outcome("u","structural_conflict",0.25))).data.labels==["y"]
    C.withdraw!(m,["receipt"])
    @test f(observed).probabilities==original.probabilities
end

include("../bench/v22_calibration_study.jl")
@testset "同一前缀和同一输出类别上的对照，分开计入并列与首选" begin
    study=CalibrationStudy.compare()
    println(study)
    a,b=study.unchanged,study.learned
    @test a.n==b.n==352 && study.outside==0 && study.missing==5
    @test b.nll<a.nll && b.brier<a.brier
    @test (a.strict_correct,a.ties,b.strict_correct,b.ties)==(167,185,351,1)
    @test a.first_label_correct==b.first_label_correct==352 && study.changed==0
end
end
