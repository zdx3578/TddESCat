using TddESCat, Test
const T=TddESCat
const Effects=T.AdjacentEffects
const A=Effects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
include("v22_factored_quotients.jl")

with_test_kernel(first(ARGS)) do worker
    @testset "从生效程序反查真商父边、别名、回执与联合分解" begin
        empty_steps=A.QuotientProjection[]
        axes=[A.QuotientAxis((name,:raw,0),Any[0],[1],empty_steps) for name in (:x,:y)]
        proof=(;classes=[1],table=[1])
        rule=(;dependencies=["b","e"],reference=:point,axes,proof,unresolved=Int[])
        key=(:same,:point,Tuple(a.program for a in axes),(0,0),1)
        raw=A.paid_quotient_group("endpoint",nothing,(),[(key,rule.dependencies,rule)],[(before="b",event="e")])
        @test length(raw.diagram.paths)==2
        @test [only(only(p.nodes)) for p in raw.diagram.paths]==[a.program for a in axes]
        m=A.Memory(;quotient=worker)
        k=T.OnlineKnowledge()
        action=Dict("id"=>1)
        command=(1,-1,-1)
        receipts=Dict{String,Any}()
        function receipt(n,tag,prior,kind,frame)
            event=Dict("event_id"=>tag,"before_ref"=>prior,"sequence"=>n,"completion"=>"confirmed",
                "action"=>Dict("id"=>kind))
            receipts[tag]=(event,(;frame=[[collect(row) for row in eachrow(frame)]]))
            event
        end
        # Each three-event experiment has a different public predecessor.
        # Two sufficient explanations (column and learned class) have
        # the same observed partition. They have separate program uses.
        for (i,(x,y)) in enumerate(((0,0),(0,1),(1,0),(1,1),(0,0),(0,1),(0,0)))
            prior=zeros(UInt8,2,2)
            before=copy(prior);before[y+1,x+1]=1
            after=copy(prior)
            x==0 && (after[1,1]=3)
            receipt(3i-2,"r$i",nothing,0,before)
            receipt(3i-1,"b$i","r$i",2,prior)
            m.previous=A.concrete("b$i","r$i",(2,-1,-1),before,[prior])
            change=A.concrete("e$i","b$i",command,prior,[after])
            if i<7
                receipt(3i,"e$i","b$i",1,after)
                A.learn_quotient!(m,change,prior;index_response=false)
                continue
            end
            report=A.quotient_forecast(m,prior,command)
            @test report.admitted && report.edits==change.endpoint
            @test length(report.confirmed)>=2
            q=(;applied=Int[],confirmed=length(report.confirmed),enabled=true)
            forecast=(;command,edits=[(0,e...) for e in report.edits],reads=report.reads,
                      expects_empty=false,quotient=q)
            adjacent=(;before="b$i",adopted=false,forecast,route=(;))
            record=Dict{String,Any}("scoped_use_version"=>5,"action"=>action,"before_ref"=>"b$i",
                "quotient_path_version"=>1,"scoped_uses"=>T.freeze_scoped_uses((),(),(),()),
                "question_contracts"=>[],"adopted_proofs"=>[],"adjacent_effect"=>adjacent)
            T.finalize_scoped_uses!(record,k.dependencies;memory=m)
            group=only(record["quotient_bindings"])
            @test length(group.diagram.rows)==6
            @test length(group.active)>length(group.diagram.paths)
            @test any(p->!isempty(p.arrows),group.diagram.paths)
            uses=record["scoped_uses"].applications
            @test allunique(p.definition for p in uses)
            @test allunique(p.binding for p in uses)
            @test all(p->p.role=="prediction",uses)
            legacy=A.paid_quotient_bindings(m,forecast)
            old=merge(record,Dict("quotient_path_version"=>0,"quotient_bindings"=>legacy))
            @test [p.definition for p in T.scoped_applications(old)]==[p.definition for p in uses]
            serialized=T.parse_json(T.JSON.json(record))
            @test T.check_scoped_dispatch(serialized,record)==5
            shuffled=deepcopy(record)
            reverse!(only(shuffled["quotient_bindings"]).active)
            @test reverse(T.scoped_applications(shuffled))==uses
            swapped=deepcopy(serialized)
            pop!(only(swapped["quotient_bindings"])["diagram"]["rows"])
            @test_throws ErrorException T.verify_program_dispatch(swapped)
            altered=deepcopy(serialized)
            first(only(altered["quotient_bindings"])["diagram"]["paths"])["arrows"][1][3][1]=999
            @test_throws ErrorException T.verify_program_dispatch(altered)
            @test_throws ErrorException T.check_scoped_dispatch(merge(serialized,Dict("quotient_path_version"=>0)),record)
            event=receipt(3i,"e$i","b$i",1,after)
            length(ARGS)>1 && T.atomic_json(ARGS[2],(;receipts,record,event))
        end
    end
end
