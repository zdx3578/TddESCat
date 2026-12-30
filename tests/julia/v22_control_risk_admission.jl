module ControlRiskAdmissionTests

using Test, TddESCat
const T=TddESCat
const action=Dict("id"=>2)

function observation(x;game="demo")
    frame=zeros(UInt8,4,6)
    frame[2,x+1]=1
    T.PublicObservation(game,"s",[frame],"NOT_FINISHED",0,2,action,[1,2],false)
end

function proposal(index;training=["training"],x=1)
    before=observation(x)
    role=T.ColorCell[(0,0,0x01)]
    binding=T.spatial_binding(last(before.frames),role,())
    target=(;role,orientations=(),binding,destination=binding.point .+ (1,0),orientation=nothing,signal=nothing)
    d=(;owner=:spatial,context=T.control_use_context(before),action,target,ports=())
    T.proposed_control_use(index,d,training)
end

# Only an independent sampler can attest to a frozen holdout. The online
# source-out test by itself says nothing about the trial distribution.
function declared(;checkpoints=(2,),target=1//5,sampling=:iid,omitted=0//1,basis=true,expires=nothing)
    index=T.DependencyIndex()
    u=proposal(index)
    selection="fixed-dispatch"
    population="same-scope"
    model="model-v1"
    if basis
        witness=(;kind=:control_sampling_design,u.scope,model,selection,population,at=2,
            unit=:confirmation_root,holdout=true,sampling)
        T.register_consumer!(index,"sampler",witness;reads=["sampling-frame"])
    end
    claim=T.control_risk_claim(u;model,selection,population,checkpoints,weight=1//1,
        target,sampling,omitted,expires,basis=basis ? "sampler" : nothing)
    T.install_control_risk_plan!(index,[claim];version=1,at=3,alpha=1//20)
    (;index,claim,scope=u.scope)
end

function freeze(index,n;training=["training"],participation=:dispatch)
    u=proposal(index;training)
    choice=(;question="selected",source=:spatial,action,control=!isnothing(u.grant))
    use=T.freeze_control_use(u,choice,(;action,),"before-$n",n-1,nothing)
    merge(use,(;participation,))
end

function settle(index,n;use=freeze(index,n),group="root-$n",x=2,aliases=false,learn=true)
    event=Dict{String,Any}("event_id"=>"event-$n","before_ref"=>use.before_ref,"action"=>action,
        "completion"=>"confirmed","sequence"=>n,"response_blob"=>"response-$n")
    groups=Dict{String,Union{String,Nothing}}("training"=>"fit","new"=>"new-fit")
    for i in 4:n
        groups["event-$i"]="root-$i"
    end
    groups["event-$n"]=group
    uses=aliases ? [use,merge(use,(question="alias",participation=:accompanying_validation))] : [use]
    T.settle_control_uses!(index,uses,observation(1),observation(x),event,n-1,groups;learn)["selected"]
end

restore(index)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))

@testset "单侧精确下限区分零机会、零成功、全成功与部分失败" begin
    bound=T.control_accuracy_lower
    @test isnothing(bound(0,0,1//20))
    @test bound(0,8,1//20)==0
    @test bound(5,5,1//20)≈0.05^(1/5)
    @test bound(15,15,1//20)≈0.05^(1/15)
    @test bound(298,298,1//20)<0.99<=bound(299,299,1//20)
    @test bound(29955,29955,1//20)<0.9999<=bound(29956,29956,1//20)
    @test bound(1,8,1//20)≈1-0.95^(1/8)
    p=bound(2,3,1//20)
    @test 3p^2-2p^3≈0.05
    @test bound(299,300,1//20)<0.99
    for args in ((-1,2,0.1),(2,1,0.1),(1,1,0),(1,1,1),(1,1,NaN),(true,2,0.1))
        @test_throws ArgumentError bound(args...)
    end
end

@testset "未声明强要求时保留局部试用，过期、撤根或绑定缺失立即阻断" begin
    index=T.DependencyIndex()
    u=proposal(index)
    @test T.control_risk_admission(index,u.scope).status==:undeclared
    grant=settle(index,4).admitted
    @test T.active_control_grant(index,u.scope)==grant
    @test isnothing(T.active_control_grant(index,u.scope;cutoff=3))
    @test !T.control_risk_admission(index,u.scope).numerical
    p=(;question="q",source=:spatial,action,control=true)
    use=proposal(index)
    check(u,cutoff)=T.control_preflight(u,p,(;action,),nothing,(;before_ref="prefix",cutoff),identity;index)
    @test isnothing(check(use,4))
    @test check(use,3)==:future_control_grant
    @test check(merge(use,(;scope="wrong")),4)==:changed_control_binding
    T.invalidate_dependents!(index,["training"])
    @test check(use,4)==:withdrawn_control_source
    @test isnothing(T.active_control_grant(index,u.scope))
    @test isnothing(settle(T.DependencyIndex(),4;group=nothing).admitted)
    @test isnothing(settle(T.DependencyIndex(),4;group="fit").admitted)
end

@testset "精确用途先冻结、按整组根结算，重放别名不增票" begin
    (;index,claim,scope)=declared()
    read()=T.control_risk_admission(index,scope)
    @test read().status==:no_opportunity && isnothing(read().lower)
    first=freeze(index,4)
    @test isnothing(settle(index,4;use=first,aliases=true).admitted)
    @test read().groups==1 && read().status==:pending_checkpoint
    @test isnothing(proposal(index).grant)
    @test isnothing(settle(index,5;group="root-4").admitted)
    @test read().groups==1 && read().aliases==1
    paid=freeze(index,6)
    granted=settle(index,6;use=paid).admitted
    @test !isnothing(granted) && proposal(index).grant==granted
    @test read().numerical && read().lower≈sqrt(0.05) && read().successes==read().groups==2
    @test read().checkpoint==2 && read().look==1
    @test isnothing(T.active_control_grant(index,scope;cutoff=5))
    hidden=T.control_risk_admission(index,scope;cutoff=5)
    @test hidden.status==:future && hidden.groups==0 && isnothing(hidden.latest)
    original=read()
    index=restore(index)
    @test read()==original && T.active_control_grant(index,scope)==granted
    generation=index.generation
    @test settle(index,6;use=paid).admitted==granted
    @test isnothing(settle(index,4;use=first,aliases=true).admitted)
    @test read()==original && index.generation==generation
    @test_throws ErrorException settle(index,4;use=first,aliases=true,x=1)
    @test_throws ErrorException settle(index,4;use=first)
    @test_throws ArgumentError T.install_control_risk_plan!(index,[claim];version=2,at=6,alpha=1//20)
    for lost in (scope,T.CONTROL_RISK_PLAN,T.control_risk_key(scope),T.control_risk_event(scope,"event-4"))
        copy=deepcopy(index)
        delete!(copy.owners,lost)
        @test isnothing(T.active_control_grant(copy,scope))
        @test !T.control_risk_admission(copy,scope).numerical
    end
    broken=deepcopy(index)
    delete!(broken.readers["event-4"],T.control_risk_event(scope,"event-4"))
    @test isnothing(T.active_control_grant(broken,scope))
    @test isnothing(T.active_control_grant(restore(broken),scope))
    for root in ("training","event-4","root-4","response-4","sampling-frame","sampler")
        copy=deepcopy(index)
        T.invalidate_dependents!(copy,[root])
        @test isnothing(T.active_control_grant(copy,scope))
        @test !T.control_risk_admission(copy,scope).numerical
    end
    @test !isnothing(settle(index,7;x=1).withdrawal)
    @test isnothing(T.active_control_grant(index,scope)) && !read().numerical
end

@testset "相关样本、未知风险、缺条件和改版不得认定" begin
    for (options,reason) in (((;sampling=:dependent),:dependent_sampling),
            ((;sampling=:unknown),:unknown_sampling),((;basis=false),:missing_sampling_proof),
            ((;omitted=nothing),:unknown_omission),((;omitted=1//10),:insufficient_accuracy))
        (;index,scope)=declared(;options...)
        settle(index,4)
        @test isnothing(settle(index,5).admitted)
        result=T.control_risk_admission(index,scope)
        @test !result.numerical && result.status==reason
        reason==:insufficient_accuracy || @test isnothing(result.lower)
    end
    for (options,reason) in (((;group=nothing),:missing_group),((;group="fit"),:shared_source))
        (;index,scope)=declared(;checkpoints=(1,),target=1//100)
        @test isnothing(settle(index,4;options...).admitted)
        @test T.control_risk_admission(index,scope).status==reason
    end
    (;index,scope)=declared(;checkpoints=(1,),target=1//100,expires=5)
    settle(index,4;learn=false)
    @test T.control_risk_admission(index,scope).status==:no_opportunity
    @test !isnothing(settle(index,4).admitted)
    @test !isnothing(T.active_control_grant(index,scope;cutoff=5))
    @test isnothing(T.active_control_grant(index,scope;cutoff=6))
    @test T.control_risk_admission(index,scope;cutoff=6).status==:expired
    (;index,scope)=declared(;checkpoints=(1,),target=1//100)
    @test isnothing(settle(index,4;use=freeze(index,4;training=["new"])).admitted)
    @test T.control_risk_admission(index,scope).status==:changed_training
end

@testset "检查序号不能重启，未到预定检查点不签新下限" begin
    (;index,claim,scope)=declared(;checkpoints=(1,3),target=1//10)
    read()=T.control_risk_admission(index,scope)
    @test isnothing(settle(index,4).admitted)
    @test read().look==1 && read().alpha≈0.05/2 && read().status==:insufficient_accuracy
    @test isnothing(settle(index,5).admitted)
    @test read().checkpoint==1 && read().look==1 && read().lower≈0.05/2
    @test !isnothing(settle(index,6).admitted)
    @test read().look==2 && read().alpha≈0.05/6 && read().numerical
    other=merge(claim,(;scope=proposal(index;x=2).scope))
    @test_throws ArgumentError T.install_control_risk_plan!(T.DependencyIndex(),[claim,other];version=1,at=3,alpha=1//20)
    @test_throws ArgumentError declared(;checkpoints=(1,1))
    @test_throws ArgumentError declared(;checkpoints=(3,1))
    @test_throws ArgumentError declared(;checkpoints=())
end

@testset "完整分支、共同根、重复暴露与未知风险限定可用前缀" begin
    (;index,scope)=declared()
    settle(index,4)
    grant=settle(index,5).admitted
    u=(;scope,grant=grant.id)
    seen=(;id="branch",uses=(u,u))
    obligation=(;id="branch",scopes=(scope,))
    step=(;command=T.action_key(action),expected=(obligation,),branches=(seen,),omitted=0//1,
        complete=true,legal=true,preserved=true,recoverable=true,handoff=true)
    check(steps...)=T.control_risk_prefix(index,steps;cutoff=5,target=1//5)
    @test check().status==:no_opportunity
    @test check(step).accepted==1 && check(step).failure_bound≈1-sqrt(0.05)
    @test check(step,step).accepted==1 && check(step,step).status==:exhausted_risk
    @test check(step,merge(step,(;omitted=nothing))).status==:unknown_omission
    @test check(merge(step,(;omitted=1//10))).status==:exhausted_risk
    fork=merge(step,(;expected=(obligation,merge(obligation,(;id="other")))))
    @test check(fork).status==:incomplete_branches
    @test check(merge(fork,(;branches=(seen,merge(seen,(;id="other")))))).accepted==1
    @test check(merge(step,(;branches=(merge(seen,(;uses=())),)))).status==:incomplete_group
    @test check(merge(step,(;command=(1,-1,-1)))).status==:changed_command
    for key in (:complete,:legal,:preserved,:recoverable,:handoff)
        @test check(merge(step,NamedTuple{(key,)}((false,)))).status==:incomplete_obligation
    end
    T.invalidate_dependents!(index,["event-4"])
    @test check(step).accepted==0
end

@testset "必要端口不能丢失、重复或跨支拼接" begin
    p=(kind=:effect,query="a")
    q=(kind=:effect,query="b")
    d=(;ports=[(kind=:effect,),(kind=:effect,)],target=(;))
    valid(definition,ports)=T.complete_control_bindings((;definition,ports))
    @test valid(d,[p,q])
    @test !valid(d,[p,p])
    @test !valid(d,[p])
    @test !valid(d,[p,merge(q,(;query=nothing))])
    @test !valid(d,[p,merge(q,(;kind=:endpoint))])
    split(indices)=merge(d,(;target=(;successor=(;branches=[(;indices=[1]),(;indices)]))))
    @test valid(split([2]),[p,p])
    @test !valid(split([1]),[p,q])
    @test !valid(split(Int[]),[p,q])
    @test !valid(split([2,3]),[p,q])
    index=T.DependencyIndex()
    damaged=merge(freeze(index,4),(;ports=[p]))
    @test_throws ErrorException settle(index,4;use=damaged)
    @test isempty(index.owners)
end

@testset "原生裁决只在完整经验条件满足后供实际仲裁采用" begin
    N=T.NativeActionCategory
    N.with_backend(N.contract()) do
        (;index,scope)=declared()
        @test isnothing(settle(index,4).admitted)
        @test !isnothing(settle(index,5).admitted)
        use=proposal(index)
        base=(action=Dict("id"=>1),reason="other")
        site=(id=2,reason="revisit",destination=(2,1),role=(1,1))
        menu()=T.task_arbitration(base,site,nothing,nothing,nothing;program=false,
            continuing_contact=false,conditional=false,object_probes=false,qualify_control_uses=true,
            spatial_use=use,control_index=index,control_collection=true,control_routing=true,
            science_scope=(before_ref="event-5",cutoff=5),action_comparison=true)
        ranked=only(p for p in menu().candidates if p.source==:spatial)
        @test ranked.control && ranked.control_use.mode==:adopt
        T.invalidate_dependents!(index,["event-4"])
        denied=only(p for p in menu().candidates if p.source==:spatial)
        @test !denied.control && !denied.ready
        @test !T.control_risk_admission(index,scope).numerical
    end
end

end
