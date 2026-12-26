module ContactAuthorityTests

using TddESCat, Test

const T=TddESCat
const N=T.NativeActionCategory
const A=T.AdjacentEffects
const C=T.CommonControl
isdefined(C,:contact_request) || Base.include(C,joinpath(dirname(pathof(T)),"ContactOffers.jl"))
const key=(6,0,0)
const anchor=(1,-1,-1)
const rival=(2,-1,-1)
const menu=[1,2,6]
const original=[anchor,rival]
scene(frame)=T.intervention_scene(frame,T.public_components(frame))

function record!(memory,command,first,last,choices)
    n=length(memory.history.events)+1
    change=A.concrete(string(n),string(n-1),command,first,[last])
    A.index_change!(memory.history,change,first;menu=choices)
    push!(memory.generated.reads,change.before,change.event)
end

function experiment()
    f=UInt8[8 0 1 2 3; 0 0 0 0 0]
    g=UInt8[8 0 2 1 3; 0 0 0 0 0]
    m=A.Memory()
    record!(m,key,f,g,menu)
    record!(m,key,g,f,menu)
    goal=A.edits(f,g)
    (m,f,menu,scene(f),"2",goal,original,anchor,rival)
end

function readout(c;edits=A.Edit[],held=A.Edit[],hold=false,reads=["0","1","2"])
    A.ControlReading(c,edits,held,hold,reads)
end

function request(args;settings...)
    params=merge((;locked=false,fallback=true,forecast=readout,equalize=N.equalize,
                  binding_proof=N.binding_proof),settings)
    C.contact_request(args...;params...)
end

function arbitrate(options;service=T.ServiceRound(),base=(;action=Dict("id"=>1),reason="uncovered"))
    T.task_arbitration(base,nothing,options,nothing,nothing;program=false,
        conditional=false,continuing_contact=false,object_probes=true,service)
end

function all_tests()
    N.begin_dispatch!()
    @testset "公开同段来源与持久知识分开，原目标、权限和已否决读数不丢失" begin
        args=experiment()
        m,f,_,_,_,goal=args
        @test C.contact_request(args...).status==:locked
        @test request(args;fallback=false).status==:retained
        @test request(args;invalid=Set(["1"])).status==:withdrawn
        @test request(Base.setindex(args,"3",5)).status==:stale
        @test request(Base.setindex(args,[1,2],3)).status==:menu
        @test request(Base.setindex(args,vcat(original,[(7,-1,-1)]),7)).status==:unbound_menu
        @test request(Base.setindex(args,reverse.(goal),6)).status==:changed_goal
        @test request(Base.setindex(args,vcat(goal,goal),6)).status==:ambiguous_goal
        @test request(Base.setindex(args,NamedTuple[],4)).status==:unsupported
        @test request(args;work=0).status==:budget
        @test request(args;proof_work=0).status==:unsupported
        @test request(args;binding_proof=nothing).status==:unsupported
        @test request(args;binding_proof=(x...)->nothing).status==:unsupported
        @test request(args;forecast=c->readout(c;reads=["3"])).status==:detached
        @test request(args;forecast=c->readout(c;edits=goal,hold=true)).status==:collision
        @test request(args;forecast=c->readout(c;edits=goal)).status==:already_covered
        @test request(args;forecast=c->readout(c;hold=c==key)).status==:unsupported
        @test request(args;forecast=c->readout(c;held=c==key ? [(2,0,1,1)] : A.Edit[])).status==:unsupported
        push!(m.generated.reads,"another-episode")
        p=request(args;forecast=c->readout(c;reads=["another-episode","2"]))
        @test p.status==:proposed && last(p.sources)=="another-episode"
        @test request(args;invalid=Set(["another-episode"])).status==:withdrawn
        @test request(args;forecast=c->readout(c;reads=["unmeasured"])).status==:detached
        @test request(args;forecast=c->begin
            push!(m.generated.reads,"concurrent")
            readout(c)
        end).status==:changed
        @test isnothing(C.contact_candidate(p,args...;locked=false,authorized=true))
        changed=deepcopy(m)
        e=first(changed.history.events)
        changed.history.events[1]=A.EvidenceRow(A.concrete("1","0",(7,-1,-1),e.frame,[f]),e.frame,[7])
        @test request(Base.setindex(args,changed,1)).status==:broken_chain
        @test !isempty(N.certificate().bindings)
    end

    @testset "来源等化、真实仲裁、末次读取与撤证" begin
        N.begin_dispatch!()
        args=experiment()
        goal=args[6]
        p=request(args)
        @test p.status==:proposed && isnothing(p.current)
        @test p.origins.command==key && p.origins.kind==:origins && p.origins.strict==:unknown
        @test p.origins.reading.edits==goal && p.origins.proof.edges==2 && p.product==4
        @test only(N.certificate().bindings).edges==2
        current=request(args;forecast=c->readout(c;edits=c==key ? goal : A.Edit[],hold=c==rival))
        @test current.current.strict==current.origins.strict==:supported
        @test isnothing(C.contact_candidate(p,args...))
        @test isnothing(C.contact_candidate(p,args...;locked=false))
        @test isnothing(C.contact_candidate(p,args...;authorized=true))
        @test isnothing(C.contact_candidate(p,args...;authorized=true,locked=false,invalid=Set(["0"])))
        @test isnothing(C.contact_candidate(merge(p,(;signature="altered")),args...;authorized=true,locked=false))
        ticket=NamedTuple[]
        allow=(;locked=false,authorized=true)
        @test C.attach_contact!(ticket,p,args...).status==:withheld
        @test C.attach_contact!(ticket,p,args...;allow...).status==:submitted
        @test C.attach_contact!(ticket,p,args...;allow...).status==:already_queued
        @test only(ticket).probe==:representative && only(ticket).goal===nothing
        final=readout(key)
        arb=arbitrate(ticket)
        @test C.contact_commit(p,arb,final,args...;offers=ticket).status==:withheld
        @test C.contact_commit(p,arb,final,args...;offers=ticket,allow...).status==
            (arb.choice.source==:intervention ? :matched : :not_selected)
        @test C.contact_commit(p,arbitrate(NamedTuple[]),final,args...;offers=ticket,allow...).status==:not_selected
        q=only(r for r in arb.candidates if r.source==:intervention)
        selected=arbitrate(ticket;service=T.ServiceRound(2,Set([q.question]),Dict(),Set()))
        @test selected.choice.source==:intervention && selected.choice.question in selected.served
        @test C.contact_commit(p,selected,final,args...;offers=ticket,allow...).status==:matched
        @test C.contact_commit(p,selected,readout(key;hold=true),args...;offers=ticket,allow...).status==:changed_reading
        @test C.contact_commit(p,selected,final,Base.setindex(args,reverse.(goal),6)...;
                               offers=ticket,allow...).status==:withdrawn
        lost=merge(arb,(;choice=merge(arb.choice,(;source=:other)),intervention_offer=only(ticket)))
        @test C.contact_commit(p,lost,final,args...;offers=ticket,allow...).status==:different_task
        @test C.contact_commit(p,lost,final,args...;offers=ticket,allow...,invalid=Set(["2"])).status==:withdrawn
        @test C.attach_contact!([only(ticket),only(ticket)],p,args...;allow...).status==:ambiguous
        @test C.attach_contact!(nothing,p,args...;allow...).status==:disabled
    end
end

function coordinate_tests()
    @testset "原生共同绑定签出坐标后才能查询，签名过期或来源撤回即停发" begin
        N.begin_dispatch!()
        function image(k)
            f=zeros(UInt8,9,32)
            f[3:5,2:4].=17
            f[7:8,7:8].=18
            f[2,27]=7
            for (i,value) in enumerate(circshift([7,9,4,11,23,5],k))
                x=8+(i-1)*4
                f[3:4,x:x+1].=value
            end
            f
        end
        m=A.Memory()
        actuator=(6,1,3)
        representative=(6,2,3)
        for j in 0:1
            record!(m,actuator,image(j),image(j+1),[6])
        end
        frame=image(2)
        goal=A.edits(frame,image(3))
        controls=scene(frame)
        prior=[representative,(6,6,6)]
        args=(m,frame,[6],controls,"2",goal,prior,prior...)
        @test request(args).status==:unsupported
        bindings=C.legal_bindings([6],controls)
        known=C.observed_coordinates(m.history,bindings;repeated=true)
        model=C.representative_model(m.history,frame,[6],keys(bindings);
            repeated=true,coordinates=known,binding_proof=N.binding_proof)
        bound=only(model.certified)
        @test bound.command==actuator && bound.representative==representative
        @test bound.evidence==:repeated_coordinate && bound.proof.method==:callback
        binary=get(ENV,"V21_FACTOR_KERNEL",joinpath(@__DIR__,"../../target/release/factor-kernel"))
        worker=T.ComputeWorker(Cmd([binary]))
        offers=NamedTuple[]
        try
            T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
            obs=(;levels_completed=0,frames=[frame],available_actions=[6])
            ticket=C.attach!(offers,C.Memory(),m.history,obs,controls,"2",worker,Set{String}();
                             binding_mode=:repeated,binding_proof=N.binding_proof)
            @test ticket.status==:offered && ticket.command==actuator
        finally
            close(worker)
        end
        registered=only(offers)
        probe=registered.common_probe
        @test probe.binding==bound && C.measured_coordinate(registered,actuator)
        p=request(args;offers)
        @test p.status==:proposed
        @test p.origins.mode==:coordinate && p.origins.command==actuator
        for wrong in (merge(probe,(;before="1")),merge(probe,(;command=representative)),
                      merge(probe,(;binding=merge(bound,(;sources=["0","1"])))),
                      merge(probe,(;binding=merge(bound,(;basis=(;))))),
                      merge(probe,(;binding=merge(bound,(;proof=merge(bound.proof,(;pairs=0)))))))
            bad=merge(registered,(;common_probe=wrong))
            @test request(args;offers=[bad]).status==:unsupported
        end
        allow=(;locked=false,authorized=true)
        @test isnothing(C.contact_candidate(p,args...;allow...))
        @test C.attach_contact!(offers,p,args...;allow...).status==:submitted
        @test length(offers)==1 && C.measured_coordinate(only(offers),actuator)
        @test isnothing(C.contact_candidate(p,args...;offers,allow...,invalid=Set(["1"])))
        baseline=(;action=T.click_action(representative[2:3]),reason="uncovered")
        proposals=arbitrate(offers;base=baseline).candidates
        task=only(r for r in proposals if r.source==:intervention)
        award=arbitrate(offers;base=baseline,service=T.ServiceRound(2,Set([task.question]),Dict(),Set()))
        @test C.contact_commit(p,award,readout(actuator),args...;offers,allow...).status==:accompanying
        @test request(Base.setindex(args,NamedTuple[],4);offers).status==:unsupported
        record!(m,actuator,frame,frame,[6])
        @test isnothing(C.contact_candidate(p,args...;offers,allow...))
        @test request(Base.setindex(args,"3",5);offers).status==:unsupported
    end
end

contract=N.contract()
isnothing(contract) && error("native CAP required")
N.with_backend(contract) do
    all_tests()
    coordinate_tests()
end
end
