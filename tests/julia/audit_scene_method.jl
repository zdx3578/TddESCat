# Ordered recomputation on pre-existing, source-pinned public receipts.
# The caller supplies only the directories and command windows, never roles,
# thresholds, movements, expected actions or a replacement game environment.
using Test
include("audit_partial_public_queries.jl")

function audit_scene_method(spec,output)
    rows=Dict{String,Any}()
    function replay(visit,case,limit)
        root=case["public"]
        game=pinned_source(root)
        previous=nothing
        each_receipt(root,limit) do current
            sequence=current.event["sequence"]
            if sequence>=case["first"]
                event=current.event
                before=previous.event["event_id"]
                @test current.observation.game_id==game
                @test event["before_ref"]==before
                # Store paths and receipt identities only. Independent readers
                # use the public blobs directly instead of the extracted pixels.
                rows[before]=root
                rows[event["event_id"]]=root
                visit(previous,current)
            end
            previous=current
        end
    end
    sample(a,b)=T.scene_method_sample(T.motion_example(a,b),b.observation.action,T.receipt_pattern(a,b))
    source=NamedTuple[]
    a=spec["source"]
    replay(a,a["first"]+2) do before,current
        push!(source,sample(before,current))
    end
    @test isnothing(T.discover_scene_method(source[1:2]))
    first_fit=T.discover_scene_method(source)
    @test !isnothing(first_fit)
    @test first_fit.method.use==:experiment
    report=Dict{String,Any}("receipts"=>rows,"discovery"=>first_fit)
    for (name,required) in (("support","supported"),("refutation","refuted"))
        b=spec[name]
        target=NamedTuple[]
        outcomes=NamedTuple[]
        frozen=Ref{Any}(nothing)
        replay(b,b["last"]) do before,current
            # The candidate was already frozen at the preceding callback,
            # before this response or even the command was opened.
            if !isempty(target)
                packet=frozen[]
                @test packet.command==T.action_key(current.observation.action)
                @test packet.method==first_fit.method
                @test packet.targets[end]==current.event["before_ref"]
                @test current.event["event_id"] ∉ union(packet.sources,packet.targets)
                @test packet.definition.program["subject"]!=first_fit.calibration.code["subject"]
                @test packet.definition.program["reference"]!=first_fit.calibration.code["reference"]
                @test packet.definition.program["threshold"]!=first_fit.calibration.code["threshold"]
                actual=T.scene_method_feedback(packet,before.observation,current.observation,true)
                push!(outcomes,(;packet,event=current.event["event_id"],actual))
                @test actual.status==required
                @test isnothing(T.goal_control_use(T.DependencyIndex(),
                    (note=Dict("operation"=>"test_control_abstraction","scene_method"=>packet),),before.observation))
            end
            push!(target,sample(before,current))
            frozen[]=T.transfer_scene_method(source,target)
            if length(target)==1
                @test !isnothing(frozen[])
                # Only the operator is needed across scopes. No role,
                # coordinate axis, stride or threshold is an argument.
                blind=T.rebind_scene_method(first_fit.method,target)
                @test merge(blind,(;first_fit.sources))==frozen[]
                @test isnothing(T.transfer_scene_method(source,target;invalid=[source[2].event]))
                @test isnothing(T.transfer_scene_method(source,target;invalid=[target[1].event]))
                @test isnothing(T.transfer_scene_method(source,source))
                @test isnothing(T.rebind_scene_method(merge(first_fit.method,(use=:control,)),target))
            end
        end
        @test !isempty(outcomes)
        @test isnothing(frozen[])==(required=="refuted")
        report[name]=(;outcomes,active=!isnothing(frozen[]))
    end
    T.atomic_json(output,report)
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    @testset "已存公开前缀重算方法的发现、换域绑定和失效" begin
        audit_scene_method(T.read_json(ARGS[1]),ARGS[2])
    end
end
