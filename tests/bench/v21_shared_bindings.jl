# One production proposal per public prefix and per binding policy. No future
# image, scene name, progress result or prior answer enters the candidate.
module SharedBindingExperiment

using TddESCat, CodecZlib, JSON, SHA
const T=TddESCat
const A=T.AdjacentEffects
const G=T.CommonControl
const MODES=(:exact,:representative,:observed)
digest(path)=open(io->bytes2hex(sha256(io)),path)

function with_native(run,gap,root,log)
    script=joinpath(@__DIR__,"v21_control_cap_binding.g")
    command=`$gap -l $root -b -q -r -A --quitonbreak --alwaystrace $script`
    open(command,"r+") do service
        welcome=split(readline(service))
        first(welcome)=="versions" && length(welcome)==4 || error("no native CAP")
        counters=Dict(:queries=>0,:physical=>0,:sent=>0,:received=>0,:wait_ns=>0)
        cache=Dict{NamedTuple,NamedTuple}()
        function proof(move,left,right)
            counters[:queries]+=1
            key=(;move,left,right)
            get!(cache,key) do
                request=join((join(row,' ')*"\n" for row in (move,left,right)))
                counters[:sent]+=sizeof(request)
                start=time_ns()
                write(service,request)
                flush(service)
                reply=readline(service)
                counters[:wait_ns]+=Int(time_ns()-start)
                counters[:received]+=sizeof(reply)+1
                fields=split(reply)
                first(fields)=="binding" || error("missing native proof")
                p,q,values...=parse.(Int,fields[2:end])
                length(values)==2p+q+length(left) || error("truncated proof")
                result=(;left=values[1:p],right=values[p+1:2p],agreement=values[2p+1:2p+q],
                    classes=values[2p+q+1:end])
                println(log,JSON.json((;key,result,request,reply=reply*"\n")))
                counters[:physical]+=1
                result
            end
        end
        try
            run(proof)
        finally
            println(service,0)
            flush(service)
            readline(service)=="done" || error("unfinished native service")
        end
        (;versions=welcome[2:end],script=digest(script),counters)
    end
end

function proposal(history,obs,scene,worker,serial,proof,mode)
    offers=NamedTuple[]
    result=G.attach!(offers,G.Memory(),history,obs,scene,serial,worker,Set{String}();
        binding_proof=proof,binding_mode=mode)
    review=get(result,:binding_review,nothing)
    audit=(;mode,status=result.status,elapsed_ns=result.elapsed_ns,binding_review=review)
    if result.status!=:offered
        isempty(offers) || error("uncommitted candidate")
        return audit
    end
    item=only(offers)
    isnothing(item.goal) && item.common_probe==result.probe || error("unlicensed offer")
    item.probe==:coordinate && !G.measured_coordinate(item,result.command) && error("unmeasured action")
    # Record the real worker input and its selected plan. Do not manufacture
    # an adopted intervention, an arbitration result or a public receipt.
    merge(audit,(;item.reason,kind=item.probe,result.probe,result.command,result.purpose,
        result.sources,result.backend,result.plan))
end

function evaluate(source,emit,worker,proof;dispatch=proposal)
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
                    push!(arms,dispatch(history,obs,scene,worker,current.id,proof,mode))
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
        script=digest(@__FILE__),code,wire=digest(joinpath(folder,"bindings.jsonl")))
    write(joinpath(folder,"sealed.json"),JSON.json(result)*"\n")
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    SharedBindingExperiment.main(ARGS)
end
