# Same public prefixes, same issued command, two sets of eligible rules.
# A separate memory prevents the broad rules' verdicts leaking into the narrow study.
include(joinpath(@__DIR__,"..","..","julia","TddESCat","src","AdjacentEffects.jl"))
using .AdjacentEffects: Memory, boundary!, concrete, observe!, freeze, settle

function writes(prediction)
    Set(Base.tail(row) for row in prediction.edits if first(row)==0)
end

function audit()
    full=Memory()
    limited=Memory()
    frame=zeros(UInt8,0,0)
    before="0"
    active=nothing
    for line in eachline()
        fields=split(line)
        if first(fields)=="command"
            isnothing(active) || error("duplicate command")
            command=Tuple(parse.(Int,fields[2:end]))
            active=(;command,full=freeze(full,frame,command),limited=freeze(limited,frame,command))
            continue
        end
        kind,number,aligned,height,width,pixels=fields
        kind=="observe" || error("unknown observation")
        images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
        frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
        if aligned=="0"
            boundary!(full)
            boundary!(limited)
        else
            change=concrete(String(number),before,active.command,frame,frames)
            raw=settle(active.limited,change)
            lifted=settle(active.full,change)
            gained=setdiff(writes(active.full),writes(active.limited))
            lost=setdiff(writes(active.limited),writes(active.full))
            actual=Set(change.endpoint)
            detail=observe!(full,change,frame)
            observe!(limited,change,frame)
            filter!(pair->all(command->-2 ∉ command,first(pair)),limited.rules)
            empty!(limited.examples)
            emitted=(raw.changed,raw.covered,raw.exact,raw.predicted,raw.hits,
                lifted.covered,lifted.exact,lifted.predicted,lifted.hits,
                length(gained),length(intersect(gained,actual)),length(lost),length(intersect(lost,actual)),
                length(detail.promotions))
            println(join(Int.(emitted)," "))
        end
        before=String(number)
        frame=last(frames)
        active=nothing
    end
    isnothing(active) || error("unsettled command")
end
audit()
