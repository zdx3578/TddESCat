# Pass the experimental source root and a new output directory as arguments.
include(joinpath(abspath(ARGS[1]),"julia","TddESCat","src","AdjacentEffects.jl"))
const Effects=AdjacentEffects
function nextframe()
    height,width,bytes=split(readline())
    permutedims(reshape(hex2bytes(bytes),parse(Int,width),parse(Int,height)))
end
function pending(memory,frame,command,menu)
    base=Effects.freeze(memory,frame,command)
    common=Effects.common_forecast(memory.history,frame,command,menu)
    kind=Effects.joint_prediction(base,common)
    merged=Effects.apply_common(base,common;decision=kind)
    additions=filter(edit->first(edit)==0,setdiff(merged.edits,base.edits))
    witnesses=String[]
    if !isempty(additions)
        history=memory.history
        rule=history.rules[command]
        for record in rule.sources
            row=history.events[record]
            same=all(site->Effects.pixel(row.frame,site)==Effects.pixel(frame,site),rule.sites)
            push!(witnesses,row.change.event*(same ? "+" : "-"))
        end
    end
    (;base,merged,common,kind,additions,witnesses)
end
function inspect_members(io,game,step,frame,images,history)
    checked=split_count=affected=0
    if length(images)>1
        groups=sort!([g for g in values(history.pieces) if length(g)>1];by=first)
        if !isempty(groups)
            println(io,game," ",step," ",length(groups))
            for group in groups
                checked+=1
                words=Dict{String,Int}()
                signature=Int[]
                for point in group
                    word=String(UInt8[Effects.pixel(image,point) for image in images])
                    push!(signature,get!(() -> length(words)+1,words,word))
                    Effects.pixel(frame,point)==Effects.pixel(frame,first(group)) || error("before split")
                    Effects.pixel(last(images),point)==Effects.pixel(last(images),first(group)) || error("after split")
                end
                if length(words)>1
                    split_count+=1
                    affected+=length(group)
                end
                println(io,join((point[2]*size(frame,2)+point[1] for point in group),",")," ",join(signature," "))
            end
        end
    end
    (checked,split_count,affected)
end
function run(out,table,receipt)
    name=""
    memory=Effects.Memory()
    before=nothing
    menu=Int[]
    level=0
    number=-1
    action=(0,-1,-1)
    forecast=nothing
    println(out,"game,step,command,windows,changes,base_hits,base_wrong,base_exact,hits,wrong,exact,route,groups,split_groups,affected_members")
    while !eof(stdin)
        fields=split(readline())
        if fields[1]=="game"
            name=fields[2]
            memory=Effects.Memory()
            before=nothing
        elseif fields[1]=="send"
            number=parse(Int,fields[2])
            action=Tuple(parse.(Int,fields[3:5]))
            if action[1]==0
                Effects.boundary!(memory)
                before=nothing
                continue
            end
            action[1] in menu || error("menu")
            forecast=pending(memory,before,action,menu)
            if !isempty(forecast.additions)
                println(receipt,name," ",number," ",join(action,",")," ",join(forecast.witnesses,","),
                        " ",join((join(edit[2:end],",") for edit in forecast.additions)," "))
                flush(receipt)
            end
        elseif fields[1]=="reply"
            progress=parse(Int,fields[2])
            status=fields[3]
            images=[nextframe() for _ in 1:parse(Int,fields[4])]
            boundary=isnothing(before) ? :reset : progress!=level ? :level_boundary :
                     status!="NOT_FINISHED" ? :terminal : :continuous
            prior=isnothing(before) ? nothing : string(number-1)
            pattern=Effects.action_frame_diff(string(number),prior,action,before,images;boundary,menu,progress=(level,progress))
            Effects.replay(pattern;visit=(index,image)->image==images[index] || error("frame"))
            if pattern.boundary==:continuous
                change=Effects.change_view(pattern)
                old=Effects.settle(forecast.base,change)
                new=Effects.settle(forecast.merged,change)
                Effects.observe!(memory,change,before;menu)
                stats=inspect_members(table,name,number,before,images,memory.history)
                println(out,join((name,number,action[1],length(images),old.changed,old.hits,old.wrong,Int(old.exact),
                                  new.hits,new.wrong,Int(new.exact),forecast.kind,stats...),","))
            else
                Effects.boundary!(memory)
            end
            level=progress
            before=last(images)
            menu=parse.(Int,fields[5:end])
        else
            error("protocol")
        end
    end
end
directory=mkdir(ARGS[2])
open(joinpath(directory,"continuous.csv"),"w") do out
    open(joinpath(directory,"blocks.txt"),"w") do table
        open(joinpath(directory,"added.txt"),"w") do receipt
            run(out,table,receipt)
        end
    end
end
