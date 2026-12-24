# Historical controls are loaded only in this experiment. Pass the unmodified
# AdjacentEffects.jl at a50a4c24, GAP binary, GAP root and an empty output path.
module Historical
using SHA
bytes2hex(sha256(read(ARGS[1])))=="b016fa6b9b087cd002d49dd009b9d0b3783dab37cc9c594f2b224c84ba610011" ||
    error("unrecognized historical solver")
include(abspath(ARGS[1]))
end
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Original=Historical.AdjacentEffects
const Current=AdjacentEffects


include(joinpath(@__DIR__,"../../scripts/v21_native_solver.jl"))

# The study removes views for a single frozen query, then restores them
# before any learning. No new solver can read an old verdict or future frame.
function without_views(current,frame,command;omit_revision)
    fibers,alternatives,revisions=current.fibers,current.alternatives,current.revisions
    try
        current.fibers=empty(fibers)
        current.alternatives=empty(alternatives)
        omit_revision && (current.revisions=empty(revisions))
        Current.freeze(current,frame,command)
    finally
        current.fibers=fibers
        current.alternatives=alternatives
        current.revisions=revisions
    end
end
endpoint(forecast)=Set(Base.tail(row) for row in forecast.edits if first(row)==0)
function evaluate!(solve,location,report)
    source=""
    current=Current.Memory(;solve)
    limited=Original.Memory()
    original=Original.Memory()
    frame=zeros(UInt8,0,0)
    before="0"
    active=nothing
    names=("narrow","original","separate","refined","complete")
    fields=("exact","hits","wrong","missed","covered","phase_hits","phase_claims")
    println(report,join(["capture","step","action","column","row","continuous","windows","changed",
        "previous_changed","same_input","novel_writes","novel_hits","added","added_hits","lost","lost_hits",
        "cover_edits","cover_hits_removed","cover_wrong_removed",
        [name*"_"*field for name in names for field in fields]...],'\t'))
    for line in eachline()
        tokens=split(line)
        kind=first(tokens)
        if kind=="reset"
            isnothing(active) || error("reset during pending action")
            source=String(tokens[2])
            before="0"
            frame=zeros(UInt8,0,0)
            Current.boundary!(current)
            Original.boundary!(original)
            Original.boundary!(limited)
        elseif kind=="command"
            isnothing(active) && !isempty(frame) || error("misplaced command")
            command=Tuple(parse.(Int,tokens[2:4]))
            predictions=(Original.freeze(limited,frame,command),Original.freeze(original,frame,command),
                without_views(current,frame,command;omit_revision=true),
                without_views(current,frame,command;omit_revision=false),Current.freeze(current,frame,command))
            all(read->read in current.seen,last(predictions).reads) || error("unknown source")
            command[1]==7 && !isempty(last(predictions).edits) && error("unisolated undo")
            active=(;command,predictions)
        elseif kind=="observe"
            _,number,aligned,height,width,pixels=tokens
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            step=parse(Int,number)
            if aligned=="0"
                if !isnothing(active)
                    println(report,join((source,step,active.command...,0,length(frames),
                        fill(-1,12+length(fields)*length(names))...),'\t'))
                end
                Current.boundary!(current)
                Original.boundary!(original)
                Original.boundary!(limited)
            else
                command=active.command
                location[]=(source,step)
                change=Current.concrete(String(number),before,command,frame,frames)
                previous=isnothing(current.previous) ? -1 : length(current.previous.endpoint)
                actual=Set(change.endpoint)
                scores=[Current.settle(forecast,change) for forecast in active.predictions]
                net=map(endpoint,active.predictions)
                added=setdiff(net[2],net[1])
                lost=setdiff(net[1],net[2])
                novel=setdiff(net[5],net[4])
                removed=setdiff(net[3],net[4])
                final=last(active.predictions)
                cells=[Int(getproperty(score,Symbol(field))) for score in scores for field in fields]
                println(report,join((source,step,command...,1,length(frames),length(actual),previous,
                    Int(final.recurrent),length(novel),length(intersect(novel,actual)),length(added),
                    length(intersect(added,actual)),length(lost),length(intersect(lost,actual)),
                    length(symdiff(net[3],net[4])),length(intersect(removed,actual)),
                    length(setdiff(removed,actual)),cells...),'\t'))
                # Settle before either engine learns.
                Current.observe!(current,change,frame)
                old=Original.concrete(String(number),before,command,frame,frames)
                Original.observe!(original,old,frame)
                Original.observe!(limited,old,frame)
                filter!(pair->all(command->-2 ∉ command,first(pair)),limited.rules)
                empty!(limited.examples)
            end
            active=nothing
            before=String(number)
            frame=last(frames)
        else
            error("invalid stream")
        end
    end
    isnothing(active) || error("unsettled command")
end

function run_experiment()
    _,gap,root,out=ARGS
    mkdir(out)
    with_native_solver(gap,root,out) do solve,location
        open(joinpath(out,"prefixes.tsv"),"w") do report
            evaluate!(solve,location,report)
        end
    end
end
run_experiment()
