# A fresh intervention arm. Do not infer a new alias from a repeated exact click.
include("v21_shared_bindings.jl")
module RepeatedCoordinateExperiment

using TddESCat, CodecZlib, JSON, SHA
using ..SharedBindingExperiment: proposal, with_native, digest, T, G, A
const MODES=(:repeated,)

function evaluate(source,emit,worker,proof)
    count=0
    histories=[A.CommonHistory() for _ in MODES]
    previous=nothing
    input=GzipDecompressorStream(open(source))
    try
        for line in eachline(input)
            row=JSON.parse(line)
            row.kind=="receipt" || continue
            receipt=row.value
            action=receipt.action_input
            key=action.id==6 ? (6,action.data.x,action.data.y) : (action.id,-1,-1)
            frames=[permutedims(reduce(hcat,Vector{UInt8}.(f))) for f in receipt.frame]
            image=last(frames)
            current=(;image,id=string(row.number),level=receipt.levels_completed,
                state=receipt.state,menu=Int.(receipt.available_actions))
            arms=NamedTuple[]
            comparable=!isnothing(previous) && !receipt.full_reset && 1<=key[1]<=6 &&
                previous.level==current.level && previous.state==current.state=="NOT_FINISHED"
            if comparable
                key[1] in previous.menu || error("unavailable public command")
                change=A.concrete(current.id,previous.id,key,previous.image,frames)
                scene=T.intervention_scene(image,T.public_components(image))
                obs=(;frames,levels_completed=current.level,available_actions=current.menu)
                for (history,mode) in zip(histories,MODES)
                    A.index_change!(history,change,previous.image;menu=previous.menu)
                    push!(arms,proposal(history,obs,scene,worker,current.id,proof,mode))
                end
            else
                histories=[A.CommonHistory() for _ in MODES]
            end
            row.number==count || error("nonconsecutive public events")
            println(emit,JSON.json((;index=count,observations=length(first(histories).events),key,
                image=bytes2hex(sha256(vec(permutedims(image)))),arms)))
            count+=1
            previous=current
        end
    finally
        close(input)
    end
    count
end

function main(args)
    folder,gap,roots,binary,inputs...=args
    isempty(inputs) && error("one or more public receipt logs required")
    mkdir(folder)
    worker=T.ComputeWorker(Cmd([binary]))
    tallies=NamedTuple[]
    native=try
        T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        open(joinpath(folder,"bindings.jsonl"),"w") do log
            with_native(gap,roots,log) do proof
                for (i,file) in pairs(inputs)
                    output=joinpath(folder,"offers-$i.jsonl.gz")
                    emit=GzipCompressorStream(open(output,"w"))
                    count=try
                        evaluate(file,emit,worker,proof)
                    finally
                        close(emit)
                    end
                    push!(tallies,(;source=digest(file),result=digest(output),count))
                    println(i," ",count," ",filesize(output))
                    flush(stdout)
                end
            end
        end
    finally
        close(worker)
    end
    root=joinpath(@__DIR__,"../../julia/TddESCat")
    code=Dict(file=>digest(joinpath(root,"src",file)) for file in readdir(joinpath(root,"src"))
              if endswith(file,".jl"))
    result=(;version=1,tallies,native,julia=string(VERSION),worker=digest(binary),
        script=digest(@__FILE__),base=digest(joinpath(@__DIR__,"v21_shared_bindings.jl")),code,wire=digest(joinpath(folder,"bindings.jsonl")))
    write(joinpath(folder,"sealed.json"),JSON.json(result)*"\n")
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    RepeatedCoordinateExperiment.main(ARGS)
end
