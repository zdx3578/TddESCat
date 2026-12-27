# Replay the *support question* on independently checked operational offers.
# These rows do not stand in for an invoked typed draft or a new intervention.
using Test, TddESCat
const T=TddESCat

function parent_replay_input(filename)
    groups=NamedTuple[]
    games=Set{String}()
    open(filename) do io
        for (step,line) in enumerate(eachline(io))
            packet=T.parse_json(line)
            @assert step==packet["step"]
            push!(games,packet["game"])
            keys=sort!(collect(Base.keys(packet["targets"])))
            assignments=Dict{Tuple{String,NTuple{3,Int}},Int}()
            masks=Vector{BitSet}[]
            suppliers=Vector{String}[]
            for key in keys
                parents=packet["targets"][key]
                push!(suppliers,String[p["supplier"] for p in parents])
                images=BitSet[]
                for parent in parents
                    cmd=Tuple(parent["command"])
                    # Repeated bindings of a command to one event count once.
                    push!(images,BitSet(get!(assignments,(event,cmd),length(assignments)+1)
                                        for (event,_) in parent["sources"]))
                end
                push!(masks,images)
            end
            reference=packet["reference"]
            expected=NTuple{5,Int}[(step,p...) for p in reference["positions"]]
            push!(groups,(;step,masks,suppliers,eligible=length(assignments),keys,expected,
                same_command=reference["same_command"],conflicts=reference["incompatible"]))
        end
    end
    @test length(games)==25 && length(groups)==1250
    convert(Vector{typeof(first(groups))},groups)
end

# Both searches start from the very same event/command incidence data.
# For each pair of targets preserve the original slot and supplier order.
function parent_replay(groups,filtered::Bool)
    outputs=NTuple{5,Int}[]
    candidates=problems=cuts=checked=small=expanded=0
    for group in groups
        group.eligible>=2 || !filtered || continue
        stamp=string(group.step)
        for i in eachindex(group.masks), j in i+1:length(group.masks)
            problems+=1
            a,b=group.masks[i],group.masks[j]
            candidates+=length(a)*length(b)
            if filtered
                profiles=(;stamp,masks=(a,b),eligible=1:group.eligible)
                report=T.visit_joint_parents!(profiles,2) do ids
                    push!(outputs,(group.step,i,j,ids[1],ids[2]))
                    true
                end
                @assert report.complete
                expanded+=report.expanded
                checked+=report.checked
                cuts+=report.pruned
            else
                for (x,y) in Iterators.product(eachindex(a),eachindex(b))
                    checked+=1
                    length(intersect(a[x],b[y]))>=2 || continue
                    push!(outputs,(group.step,i,j,x,y))
                end
                group.eligible<2 && (small+=1)
            end
        end
    end
    filtered && @assert expanded==length(outputs)
    (;outputs,candidates,checked,cuts,problems,small,expanded)
end

function compare_replay(input,output)
    ispath(output) && error("Choose a new output path")
    groups=parent_replay_input(input)
    expected=parent_replay(groups,false)
    actual=parent_replay(groups,true)
    @test expected.outputs==actual.outputs==reduce(vcat,getproperty.(groups,:expected))
    proof=map(expected.outputs) do (step,i,j,a,b)
        scope=groups[step]
        (;step,targets=(scope.keys[i],scope.keys[j]),suppliers=(scope.suppliers[i][a],scope.suppliers[j][b]))
    end
    stamp=T.semantic_hash(proof)
    measurements=NamedTuple[]
    for filtered in repeat([false,true,true,false],5)
        GC.gc()
        result=@timed parent_replay(groups,filtered)
        @test result.value.outputs==expected.outputs
        push!(measurements,(;filtered,result.time,result.bytes,result.gctime))
    end
    report=(;source=T.content_hash_file(input),stamp,measurements,steps=length(groups),
        questions=expected.problems,questions_under_threshold=expected.small,total_pairs=expected.candidates,
        same_command=sum(g->g.same_command,groups),incompatible=sum(g->g.conflicts,groups),
        partial_assignments=actual.checked,expanded=actual.expanded,pruned=actual.cuts,solutions=length(proof),
        supported_questions=length(unique(row[1:3] for row in expected.outputs)),issued=0)
    T.atomic_json(output,report)
    println(T.JSON.json(report))
end

@testset "历史同命令和共同来源按原端口复算" begin
    compare_replay(ARGS...)
end
