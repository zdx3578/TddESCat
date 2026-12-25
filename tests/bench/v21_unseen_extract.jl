# Build the frozen injection control from the registered development files.
include(joinpath(abspath(ARGS[1]),"julia","TddESCat","src","AdjacentEffects.jl"))
const Effects=AdjacentEffects
include("v21_unseen_rules.jl")

function extract(out)
    memory=Effects.RebindMemory()
    frame=active=nothing
    level=-1
    source=""
    seen=Set{String}()
    for line in eachline()
        fields=split(line)
        if fields[1]=="begin"
            isnothing(active) || error("pending command")
            export_segment!(out,seen,memory)
            memory=Effects.RebindMemory()
            source=String(fields[2])
            occursin(r"^[0-9a-f]{64}$",source) || error("bad source digest")
            level=-1
            frame=nothing
        elseif fields[1]=="issue"
            isnothing(active) || error("outstanding command")
            active=(parse(Int,fields[2]),Tuple(parse.(Int,fields[3:5])))
        elseif fields[1]=="receipt"
            n,command=active
            seq,aligned,h,w,current=parse.(Int,fields[2:6])
            seq==n || error("mismatched receipt")
            images=reshape(hex2bytes(fields[7]),w,h,:)
            frames=[permutedims(view(images,:,:,k)) for k in axes(images,3)]
            if current!=level
                aligned==0 || error("crossed level")
                export_segment!(out,seen,memory)
                memory=Effects.RebindMemory()
            elseif aligned==1
                Effects.rebind_learn!(memory,frame,command,frames;event="dev/$source/$n")
            else
                Effects.rebind_break!(memory)
            end
            frame=last(frames)
            level=current
            active=nothing
        else
            error("unknown command")
        end
    end
    isnothing(active) || error("pending command")
    export_segment!(out,seen,memory)
end

open(extract,ARGS[2],"w")
rules,sources=read_rules(ARGS[2])
println("exported ",length(rules)," ",length(sources))
