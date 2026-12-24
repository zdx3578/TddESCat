# Choose from a frozen historical menu. Issued commands and observations arrive
# after the menu. The alternative receipts never enter the learning process.
include(abspath(ARGS[1]))
using .AdjacentEffects: Command, Memory, Revision, Readout, choose,
    boundary!, observe!, concrete, julia_cover

# Emit independent Julia answers for comparison with the native CAP run.
# This file is write only and is never read by the chooser.
function logged_cover(stream,location,problems)
    answers=julia_cover(problems)
    for (index,problem) in enumerate(problems)
        println(stream,join((location[]...,index,length(problem.accepted),length(problem.rejected),
            answers[index]...),'\t'))
    end
    answers
end

function select_view(memory,frame,commands,arm)
    fibers,revisions=memory.fibers,memory.revisions
    try
        if arm=="no_frame"
            # Preserve the original alternative-command evidence in choose.
            memory.fibers=empty(fibers)
        elseif arm=="no_revision"
            memory.revisions=empty(revisions)
        elseif arm=="veto_only"
            # Keep vetoes on identical negative rows. Allow every other row
            # where the original projection would have filtered extrapolations.
            memory.revisions=copy(revisions)
            for (key,problem) in revisions
                isempty(problem.rejected) && continue
                memory.revisions[key]=Revision(problem.accepted,problem.rejected,0,
                    Set{Readout}([ntuple(_->0,7)]))
            end
        elseif arm!="full"
            error("unknown view")
        end
        route=choose(memory,frame,commands).route
        all(in(memory.seen),route.reads) || error("non-prefix source")
        route
    finally
        memory.fibers=fibers
        memory.revisions=revisions
    end
end

function run_routes(conflicts)
    println(conflicts,"capture\tstep\tquestion\tpositive\tnegative\tmask\tpairs\tunresolved")
    location=Ref(("",0))
    memory=Memory(solve=problems->logged_cover(conflicts,location,problems))
    frame=zeros(UInt8,0,0)
    before="0"
    name=""
    menu=Command[]
    arms=("full","no_revision","no_frame","veto_only")
    for line in eachline()
        parts=split(line)
        if first(parts)=="start"
            isempty(menu) || error("missing previous receipt")
            boundary!(memory)
            name=String(parts[2])
            before="0"
            frame=zeros(UInt8,0,0)
        elseif first(parts)=="choose"
            !isempty(frame) && isempty(menu) || error("unexpected menu")
            menu=Command[Tuple(parse.(Int,split(item,','))) for item in parts[3:end]]
            full=select_view(memory,frame,menu,"full")
            # Without a negative observation permits is always true, so
            # both revision controls are exactly the full view.
            unchanged=all(problem->isempty(problem.rejected),values(memory.revisions))
            for arm in arms
                route=arm=="full" || (unchanged && arm!="no_frame") ?
                    full : select_view(memory,frame,menu,arm)
                cells=join((join(row,',') for row in route.target),';')
                ranks=join((join(score,',') for score in route.scores),';')
                println(join((name,parts[2],arm,join(route.proposal,','),cells,ranks),'\t'))
            end
            flush(stdout)
        elseif first(parts)=="observe"
            _,number,aligned,action,column,row,height,width,pixels=parts
            command=(parse(Int,action),parse(Int,column),parse(Int,row))
            command[1]==0 ? isempty(menu) || error("reset during dispatch") :
                command in menu || error("receipt outside menu")
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            if aligned=="1"
                location[]=(name,parse(Int,number))
                change=concrete(String(number),before,command,frame,frames)
                observe!(memory,change,frame)
            else
                boundary!(memory)
            end
            empty!(menu)
            frame=last(frames)
            before=String(number)
        else
            error("unexpected record")
        end
    end
    isempty(menu) || error("incomplete route replay")
end
open(run_routes,ARGS[2],"w")
