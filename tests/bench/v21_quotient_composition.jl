# A spectator replays the same public commands through the existing
# generation chain with and without the quotient learner. Nothing it writes
# can feed the real controller. Native CAP is required on the treatment arm.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))

function generated(memory,frame,menu,command)
    common=Effects.common_forecast(memory.history,frame,command,menu)
    result=Effects.generated_forecast(memory.generated,memory,frame,command,common)
    [Base.tail(row) for row in result.prediction.edits if first(row)==0]
end
encode(rows)="["*join(("["*join(row,",")*"]" for row in rows),",")*"]"

function learn!(memory,frame,menu,change)
    state=memory.generated
    context=Effects.context_forecast(state.archive,memory,frame,change.command,falses(size(frame)))
    Effects.remember_generated!(state,memory,frame,change,context.prediction;menu)
    Effects.observe!(memory,change,frame;menu)
end

function compare_chains(worker)
    arms=(Effects.Memory(;quotient=worker),Effects.Memory(;quotient=nothing))
    frame=zeros(UInt8,0,0)
    menu=Int[]
    pending=nothing
    println("ready")
    flush(stdout)
    for line in eachline(stdin)
        fields=split(line)
        tag=first(fields)
        if tag=="quit"
            isnothing(pending) || error("missing settlement")
            return
        elseif tag=="reset"
            isnothing(pending) || error("unfinished command")
            arms=(Effects.Memory(;quotient=worker),Effects.Memory(;quotient=nothing))
            frame=zeros(UInt8,0,0)
            continue
        elseif tag=="issue"
            isnothing(pending) || error("two commands")
            pending=Tuple(parse.(Int,fields[3:5]))
            pending[1] in menu || error("unavailable command")
            active,control=pending[1]==7 ? (Effects.Edit[],Effects.Edit[]) :
                map(memory->generated(memory,frame,menu,pending),arms)
            println("{\"active\":",encode(active),",\"control\":",encode(control),"}")
        elseif tag=="receipt"
            height,width=parse.(Int,fields[4:5])
            frames=[permutedims(part) for part in eachslice(reshape(hex2bytes(fields[7]),width,height,:),dims=3)]
            if fields[3]=="1"
                event=parse(Int,fields[2])
                !isnothing(pending) && pending[1]!=7 || error("invalid aligned command")
                change=Effects.concrete(string(event),string(event-1),pending,frame,frames)
                for memory in arms
                    learn!(memory,frame,menu,change)
                end
            else
                foreach(Effects.boundary!,arms)
            end
            pending=nothing
            menu=parse.(Int,fields[8:end])
            frame=last(frames)
            println("{}")
        else
            error("invalid spectator command")
        end
        flush(stdout)
    end
    error("incomplete spectator session")
end
with_test_kernel(compare_chains,only(ARGS))
