# Isolate applied quotient readers on a fixed public command sequence.
# No generated command or other producer is credited by this replay.
using JSON
include(abspath(ARGS[1],"julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
const E=Effects
include(abspath(ARGS[1],"tests/bench/v22_test_kernel.jl"))

function run(worker)
    m=E.Memory(;quotient=worker)
    frame=zeros(UInt8,0,0)
    game=""
    menu=Int[]
    pending=nothing
    for line in eachline(stdin)
        f=split(line)
        if f[1]=="reset"
            m=E.Memory(;quotient=worker)
            game=f[2]
        elseif f[1]=="issue"
            pending=Tuple(parse.(Int,f[3:5]))
            @assert pending[1] in menu
            output=NTuple{5,Int}[]
            reads=Set{String}()
            q=E.integrate_quotient!(m,frame,pending,output,reads,falses(size(frame)),
                Set{Tuple{Int,Int}}(),false,false)
            forecast=(;command=pending,quotient=q)
            groups=E.paid_quotient_bindings(m,forecast;diagrams=true)
            println(JSON.json((;game,sequence=parse(Int,f[2]),groups)))
            flush(stdout)
        else
            @assert f[1]=="receipt"
            h,w=parse.(Int,f[4:5])
            frames=[permutedims(part) for part in eachslice(reshape(hex2bytes(f[7]),w,h,:),dims=3)]
            if f[3]=="1"
                event=parse(Int,f[2])
                change=E.concrete(string(event),string(event-1),pending,frame,frames)
                E.learn_quotient!(m,change,frame;menu,index_response=false)
                m.previous=change
            else
                E.boundary!(m)
            end
            pending=nothing
            menu=parse.(Int,f[8:end])
            frame=last(frames)
        end
    end
end
with_test_kernel(run,ARGS[2])
