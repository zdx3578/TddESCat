using Test, TddESCat
const G = TddESCat

function guard_example(name, red, blue, green, verdict; offset=0)
    frame = zeros(UInt8,22,22)
    y,x = 9,9+offset
    frame[y:y+2,x:x+2] .= 4
    red >= 1 && (frame[y-1,x] = 2)
    red >= 2 && (frame[y+3,x+2] = 2)
    blue && (frame[y+1,x+3] = 3)
    green && (frame[y+1,x-1] = 5)
    shape = G.point_component(G.public_components(frame),(x,y))
    sample = G.MotionExample(name,"before-"*name,1,frame,frame,Int[])
    return G.AssociationExample(sample,G.MotionBinding(shape,G.anchor(shape)),verdict)
end

function guarded_model(predicate)
    search = G.GuardSearch(G.MotionPredicate[predicate],[],[],[],true,true,1)
    rule = G.JointMechanism("rule",1,[],[],"scope",[],[],[],nothing,nothing)
    return G.ActiveMechanism(rule,search,[],[])
end

@testset "A published relation is an operand of a new executable prediction" begin
    function check_guards(dir)
        store = G.RunStore(dir)
        knowledge = G.OnlineKnowledge()
        one = guard_example("source-one",1,false,false,G.proven)
        two = guard_example("source-two",2,false,false,G.disproven)
        parent = G.construct_relation([one,two])
        push!(knowledge.active,guarded_model(parent))
        a = only(row for row in parent.certificate["candidates"] if row["connectivity"]==4 &&
            get(row,"pigment",nothing)==2 && get(row,"neighbor_count",nothing)==1)
        def_a = a["entry"]["stable_id"]
        schema = (ref=def_a,entry=a["entry"],sources=[one.sample.event_id,two.sample.event_id],
            inputs=fill(a["program"],2),substitutions=fill([G.render_term(G.Slot(0))],2),
            slot_sorts=fill(["SceneBefore"],2),ports=[1,1])
        head = G.publish_constructed_definitions!(joinpath(dir,"publication"),[schema],parent.signature)
        knowledge.definition_depths = G.definition_depths(head.snapshot.entries)
        operands = G.published_guard_operands(knowledge)
        @test only(operands).ref==def_a

        learn = [guard_example("with-blue",1,true,false,G.proven),
                 guard_example("two-and-blue",2,true,false,G.disproven),
                 guard_example("missing-blue",1,false,false,G.disproven)]
        predicate = G.construct_relation(learn;operands,port=2)
        b = only(row for row in predicate.certificate["candidates"] if haskey(row,"composition"))
        def_b = b["entry"]["stable_id"]
        @test b["entry"]["definition"]["dependencies"]==[def_a]
        @test b["composition"]["port"]==2 && b["composition"]["definitions"]==[def_a]
        @test b["composition"]["certificates"]==[parent.certificate_sha]
        world = guard_example("elsewhere",1,true,true,G.proven;offset=3)
        counter = guard_example("other-two",2,true,true,G.disproven;offset=3)
        function answer(p,ref,e)
            return G.relation_predictions(p,e.sample.before,e.binding,e.sample.before_id)[ref].verdict
        end
        @test answer(predicate,def_b,world)==G.proven
        @test answer(predicate,def_b,counter)==G.disproven
        push!(knowledge.active,guarded_model(predicate))
        G.persist_relation_certificates!(store,knowledge.active;knowledge)
        frozen = G.read_json(joinpath(dir,"publication","constructed",predicate.certificate_sha*".json"))
        @test only(frozen["definition_library"])["stable_id"]==def_a
        @test knowledge.definition_depths[def_b]==2
        new_head=G.current_learning_library(joinpath(dir,"publication"))
        proof = only(row for row in new_head.evidence if row["stable_id"]==def_b)
        delete!(knowledge.relation_publications,predicate.certificate_sha)
        G.persist_relation_certificates!(store,knowledge.active;knowledge)
        @test G.learning_head(joinpath(dir,"publication"))["construction"]==new_head.ref
        @test proof["guard_certificate"]==predicate.certificate_sha
        @test Set(proof["events"])==Set(e.sample.event_id for e in learn) && proof["ports"]==[2,2,2]
        restored=G.unpack_cognition(G.parse_json(G.JSON.json(G.pack_cognition(knowledge))))
        @test answer(restored.active[end].condition.atoms[1],def_b,counter)==G.disproven
        without_green = guard_example("blue-only",1,true,false,G.disproven)
        learn_c = [world,counter,without_green,guard_example("green-only",1,false,true,G.disproven)]
        deeper=G.construct_relation(learn_c;operands=G.published_guard_operands(restored))
        c=only(row for row in deeper.certificate["candidates"] if haskey(row,"composition") &&
            row["composition"]["definitions"]==[def_b])
        def_c=c["entry"]["stable_id"]
        @test c["entry"]["definition"]["dependencies"]==[def_b]
        @test answer(deeper,def_c,without_green)==G.disproven
        distant=guard_example("distant",1,true,true,G.proven;offset=5)
        @test answer(deeper,def_c,distant)==G.proven
        push!(restored.active,guarded_model(deeper))
        G.persist_relation_certificates!(store,restored.active;knowledge=restored)
        # Export the original pre-state cells and bindings, independently of the computed tables.
        examples=unique(e->e.sample.event_id,[one,two,learn...,learn_c...,distant])
        events=Dict{String,Any}()
        for (i,e) in enumerate(examples)
            sample=e.sample
            body=G.JSON.json(Dict("frame"=>[[collect(row) for row in eachrow(sample.before)]]))
            digest=G.content_hash(body)
            G.atomic_write(joinpath(dir,"blobs",digest),body)
            events[sample.before_id]=(;event_id=sample.before_id,response_blob=digest,sequence=2i-1)
            events[sample.event_id]=(;event_id=sample.event_id,before_ref=sample.before_id,sequence=2i)
        end
        function heldout(p,id,e)
            read=(;certificate=p.certificate_sha,support=e.binding.support,truth=string(answer(p,id,e)))
            return (;certificate=p.certificate_sha,definition=id,heldout=e.sample.event_id,read)
        end
        G.atomic_json(joinpath(dir,"held-out.json"),(;events,cases=[heldout(predicate,def_b,world),heldout(deeper,def_c,distant)]))
        root=normpath(joinpath(@__DIR__,"../.."))
        runtime=G.TOML.parsefile(joinpath(root,"config","runtime.local.toml"))
        python=runtime["python"]["executable"]
        cmd=addenv(`$python -m tests.bench.replay_composed_guards $dir`,
            "PYTHONPATH"=>join([root,joinpath(root,"python","src")],":"),"PYTHONDONTWRITEBYTECODE"=>"1")
        @test success(pipeline(cmd;stdout,stderr))
        @test restored.definition_depths[def_c]==3
        @test G.current_learning_library(joinpath(dir,"publication")).snapshot.version!=new_head.snapshot.version
        @test isempty(G.published_guard_operands(G.OnlineKnowledge()))
        unseparated=G.construct_relation(learn_c[1:2];operands,port=2)
        @test all(row->!haskey(row,"composition"),unseparated.certificate["candidates"])
    end
    if isempty(ARGS)
        mktempdir(check_guards)
    else
        dir=abspath(only(ARGS))
        isempty(readdir(mkpath(dir))) || error("Use a fresh evidence directory")
        check_guards(dir)
    end
end
