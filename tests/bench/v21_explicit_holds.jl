# Pipe v21_cap_stream.py into this script, passing the same archive directory.
# Reuse only the issued menu, never an archived prediction, later choice or score.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: Command, Memory, concrete, freeze, observe!, boundary!, time_explains, TemporalKey
include(joinpath(@__DIR__,"../../scripts/v21_progress.jl"))

const read_menus = raw"""
import gzip, json, sys
from pathlib import Path
for path in sorted(Path(sys.argv[1]).glob("*.jsonl.gz")):
    with gzip.open(path) as stream:
        for event in map(json.loads,stream):
            value=event["value"]
            if event["kind"]=="receipt":
                legal=value["available_actions"]
            if event["kind"]=="dispatch":
                choices=value["route"]["commands"]
                if value["action"] not in choices or any(choice[0] not in legal for choice in choices):
                    raise ValueError("invalid archived menu")
                print(path.name.removesuffix(".jsonl.gz"),event["number"],*value["action"],
                      *(",".join(map(str,choice)) for choice in choices))
"""

equal_pairs(pairs)=[left==right for (left,right) in pairs]

function check_menu(memory,frame,commands,issued)
    index=only(findall(==(issued),commands))
    unchanged=[trues(size(frame)) for _ in commands] # require clearing on every early return
    forecasts=[freeze(memory,frame,command;unchanged=unchanged[position])
               for (position,command) in enumerate(commands)]
    reference=freeze(memory,frame,issued)
    forecasts[index]==reference || error("mask changed forecast")
    temporal=get(memory.fibers,TemporalKey,nothing)
    timed(edit)=!isnothing(temporal) && time_explains(temporal.sequence,edit)
    for (position,prediction) in enumerate(forecasts)
        all(in(memory.seen),prediction.reads) || error("non-prefix witness")
        if first(prediction.command)==7 || isnothing(temporal)
            !any(unchanged[position]) || error("hold at a boundary")
        end
        for (phase,column,row,_,_) in prediction.edits
            phase==0 && unchanged[position][row+1,column+1] && error("write and hold")
        end
    end
    common,targets,rivals,_=distinguish(forecasts,unchanged,equal_pairs,timed)
    # Remove just the local holds. Leave recurrent evidence and all writes intact.
    restricted=[prediction.recurrent ? unchanged[position] : falses(size(frame))
                for (position,prediction) in enumerate(forecasts)]
    _,previous,_,_=distinguish(forecasts,restricted,equal_pairs,timed)
    for (position,target) in enumerate(targets)
        length(target)>=length(previous[position]) || error("lost an available contrast")
        rival=rivals[position]
        (rival==position)==isempty(target) || error("unpaired target")
        for edit in target
            _,column,row,prior,value=edit
            !timed(edit) && edit ∉ common[position] || error("clock or common target")
            all(other->other==position || edit ∉ forecasts[other].edits,
                eachindex(forecasts)) || error("another proposal predicts this target")
            differs(candidate)=candidate[1:3]==edit[1:3] && candidate[5]!=value && !timed(candidate)
            unchanged[rival][row+1,column+1] || any(differs,forecasts[rival].edits) ||
                error("unknown treated as a hold")
        end
    end
    # Check the action actually received. Count holds only where a rival predicts
    # a change, once per address. Quiet background cannot inflate this measure.
    disputed=Set((column,row) for (other,prediction) in enumerate(forecasts) if other!=index
                 for edit in prediction.edits for (phase,column,row,_,_) in (edit,)
                 if phase==0 && !timed(edit) && unchanged[index][row+1,column+1])
    (;issued,disputed,local_hold=!reference.recurrent,target=targets[index],old=previous[index])
end

function audit(menus)
    memory=Memory()
    capture=""
    frame=zeros(UInt8,0,0)
    before="0"
    pending=nothing
    totals=Dict{Symbol,Int}()
    add(key,value)=totals[key]=get(totals,key,0)+value
    for line in eachline()
        fields=split(line)
        if fields[1]=="reset"
            isnothing(pending) || error("dispatch interrupted")
            capture=fields[2]
            boundary!(memory)
            add(:captures,1)
        elseif fields[1]=="command"
            isnothing(pending) || error("overlapping dispatch")
            issued=Tuple(parse.(Int,fields[2:end]))
            menu=split(readline(menus))
            menu[1]==capture && parse(Int,menu[2])==parse(Int,before)+1 &&
                Tuple(parse.(Int,menu[3:5]))==issued || error("menu stream mismatch")
            commands=Command[Tuple(parse.(Int,split(token,','))) for token in menu[6:end]]
            pending=check_menu(memory,frame,commands,issued)
            add(:issued,1)
        elseif fields[1]=="observe"
            _,number,aligned,height,width,pixels=fields
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            if aligned=="0"
                boundary!(memory)
            else
                change=concrete(String(number),String(before),pending.issued,frame,frames)
                actual=Set(change.endpoint)
                add(:comparable,1)
                for (label,target) in ((:paired,pending.target),(:restricted,pending.old))
                    isempty(target) && continue
                    add(label,1)
                    add(Symbol(label,:_all_hit),all(edit->Base.tail(edit) in actual,target))
                    add(Symbol(label,:_sites),length(target))
                end
                if pending.local_hold
                    add(:local_disputed,length(pending.disputed))
                    add(:local_correct,count(pending.disputed) do (column,row)
                        frame[row+1,column+1]==last(frames)[row+1,column+1]
                    end)
                end
                observe!(memory,change,frame)
            end
            pending=nothing
            before=number
            frame=last(frames)
        else
            error("unexpected event")
        end
    end
    isnothing(pending) && eof(menus) && get(totals,:local_disputed,0)>0 || error("incomplete audit")
    for key in sort!(collect(keys(totals)))
        println(key,'\t',totals[key])
    end
end

open(audit,`python3 -B -c $read_menus $(only(ARGS))`)
