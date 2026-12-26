# The independent bench supplies only actual, already settled public windows.
# An unexecuted command queries a forecast and never becomes an observation.
using TddESCat, JSON, SHA
const A=TddESCat.AdjacentEffects
const N=TddESCat.NativeActionCategory

function measured!(memory,step,frame,menu,c,frames)
    N.begin_dispatch!()
    change=A.concrete(string(step),string(step-1),c,frame,frames)
    generated=memory.generated
    context=A.context_forecast(generated.archive,memory,frame,c,falses(size(frame)))
    A.remember_generated!(generated,memory,frame,change,context.prediction;menu)
    A.observe!(memory,change,frame;menu)
    length(frames)
end

function query(memory,frame,menu,c,step)
    first(c) in 1:6 && first(c) in menu || error("outside query domain")
    common=A.common_forecast(memory.history,frame,c,menu)
    result=A.generated_forecast(memory.generated,memory,frame,c,common;equalize=N.equalize)
    reading=A.control_reading(result)
    reading.command==c && all(s->parse(Int,s)<step && s in memory.generated.reads,reading.reads) || error("crossed evidence")
    generated=isempty(reading.edits) ? (reading.hold ? "hold" : "unknown") :
        join((join(item,',') for item in reading.edits),' ')
    (;command=c,generated,reading.reads,held=[(0,e...) for e in reading.held])
end

function run(invert)
    frame=menu=segment=number=nothing
    memory=A.Memory(;solve=N.solve)
    counts=zeros(Int,4)
    for line in eachline()
        fields=split(line)
        role=first(fields)
        if role in ("begin","resume")
            A.boundary!(memory;retain_level=role=="resume")
            counts[1]+=1
            segment,h,w=parse.(Int,fields[2:4])
            number=segment
            frame=permutedims(reshape(hex2bytes(fields[5]),w,h))
            menu=parse.(Int,fields[6:end])
        elseif role=="known"
            next=parse(Int,fields[2])
            c=Tuple(parse.(Int,fields[3:5]))
            number+1==next && c[1] in 1:6 && c[1] in menu || error("bad observation")
            h,w=size(frame)
            stack=reshape(hex2bytes(fields[6]),w,h,:)
            frames=[permutedims(view(stack,:,:,i)) for i in axes(stack,3)]
            counts[3]+=measured!(memory,next,frame,menu,c,frames)
            number=next
            frame=last(frames)
            menu=parse.(Int,fields[7:end])
            counts[2]+=1
        elseif role=="ask"
            N.begin_dispatch!()
            step=parse(Int,fields[2])
            number+1==step || error("missing observation")
            commands=A.Command[Tuple(Int.(item)) for item in JSON.parse(fields[3])]
            allunique(commands) || error("duplicate query")
            models=Vector{NamedTuple}(undef,length(commands))
            for i in (invert ? reverse(eachindex(commands)) : eachindex(commands))
                models[i]=query(memory,frame,menu,commands[i],step)
            end
            counts[4]+=length(commands)
            image=bytes2hex(sha256(vec(permutedims(frame))))
            println(JSON.json((;step,segment,image,models,menu,available=sort!(collect(memory.generated.reads)))))
            flush(stdout)
        else
            error("invalid request")
        end
    end
    println(stderr,"segments,observations,windows,queries=",join(counts,','))
end

contract=N.contract()
isnothing(contract) && error("native CAP is mandatory for this bench")
N.with_backend(contract) do
    run(only(ARGS)=="reverse")
end
