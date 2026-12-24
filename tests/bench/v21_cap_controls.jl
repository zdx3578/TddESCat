# Single-query interventions. All views see the same frozen prefix, including
# its local completions. No arm learns from the other arms' verdicts.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: Memory, Readout, Revision, freeze, settle, concrete, observe!, boundary!

function control_forecasts(memory,frame,command)
    full=freeze(memory,frame,command)
    rules=memory.revisions
    all(rule->isempty(rule.rejected),values(rules)) && return (full,full,full)
    try
        memory.revisions=empty(rules)
        free=freeze(memory,frame,command)
        memory.revisions=copy(rules)
        for (key,rule) in rules
            isempty(rule.rejected) && continue
            # No interpolation when there is no support. For mixed scopes
            # veto only exact negative witnesses. The rest are admissible.
            memory.revisions[key]=Revision(rule.accepted,rule.rejected,0,
                Set{Readout}([ntuple(_->0,7)]))
        end
        veto=freeze(memory,frame,command)
        (free,veto,full)
    finally
        memory.revisions=rules
    end
end

function controls(output,decisions)
    println(decisions,"capture\tstep\tquestion\tpositive\tnegative\tmask\tpairs\tunresolved")
    println(output,"capture\tstep\taction\tchanged\tarm\texact\thits\twrong\tmissed\tadded\tadded_correct\tremoved\tremoved_correct")
    frame=zeros(UInt8,0,0)
    source=""
    step=0
    current=Memory(solve=problems->begin
        answers=AdjacentEffects.julia_cover(problems)
        for (index,problem) in enumerate(problems)
            println(decisions,join((source,step,index,length(problem.accepted),
                length(problem.rejected),answers[index]...),'\t'))
        end
        answers
    end)
    before="0"
    pending=nothing
    for line in eachline()
        tokens=split(line)
        kind=first(tokens)
        if kind=="reset"
            isnothing(pending) || error("unsettled reset")
            source=String(tokens[2])
            before="0"
            frame=zeros(UInt8,0,0)
            boundary!(current)
        elseif kind=="command"
            isnothing(pending) && !isempty(frame) || error("unexpected command")
            command=Tuple(parse.(Int,tokens[2:4]))
            pending=control_forecasts(current,frame,command)
            all(prediction->all(in(current.seen),prediction.reads),pending) || error("unknown read")
        elseif kind=="observe"
            _,number,aligned,height,width,pixels=tokens
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            if aligned=="0"
                boundary!(current)
            else
                step=parse(Int,number)
                issued=first(pending).command
                change=concrete(String(number),before,issued,frame,frames)
                truth=Set(change.endpoint)
                writes=map(prediction->Set(Base.tail(row) for row in prediction.edits if first(row)==0),pending)
                for (index,label) in enumerate(("unrestricted","veto","full"))
                    score=settle(pending[index],change)
                    added=setdiff(last(writes),writes[index])
                    removed=setdiff(writes[index],last(writes))
                    row=(source,step,first(issued),score.changed,label,Int(score.exact&&score.changed>0),
                        score.hits,score.wrong,score.missed,length(added),length(intersect(added,truth)),
                        length(removed),length(intersect(removed,truth)))
                    println(output,join(row,'\t'))
                end
                observe!(current,change,frame)
            end
            frame=last(frames)
            before=String(number)
            pending=nothing
        else
            error("invalid stream")
        end
    end
    isnothing(pending) || error("unsettled end")
end

open(joinpath(only(ARGS),"controls.tsv"),"w") do output
    open(joinpath(only(ARGS),"parallel.tsv"),"w") do decisions
        controls(output,decisions)
    end
end
