# Supplemental same-prefix claims for the already chosen historical preimages.
# One isolated public stream drives all memories. A queried command never learns.
using JSON, SHA
include("v21_generated_freeze.jl")
isdefined(Effects,:ControlReading) ||
    Base.include(Effects,joinpath(abspath(ARGS[2]),"julia","TddESCat","src","ControlComparisons.jl"))

function supplemental(io,name,step,action,frame,menu,memory,state,overlap,payload,raw)
    queries=Effects.Command[Tuple(Int.(c)) for c in JSON.parse(String(raw))]
    all(c->first(c) in menu && 1<=first(c)<=6,queries) || error("out-of-scope query")
    length(unique(queries))==length(queries) || error("repeated query")
    models=Vector{NamedTuple}(undef,length(queries))
    order=ARGS[6]=="reverse" ? reverse(eachindex(queries)) : eachindex(queries)
    for i in order
        c=queries[i]
        generated=if c==action
            payload.generated
        else
            common=Effects.common_forecast(memory.history,frame,c,menu)
            Effects.generated_forecast(state,memory,frame,c,common;equalize=overlap)
        end
        reading=Effects.control_reading(generated)
        reading.command==c && all(s->parse(Int,s)<step,reading.reads) || error("wrong temporal source")
        models[i]=(;command=c,generated=encode(generated.prediction),reading.reads,
                    held=[(0,e...) for e in reading.held])
    end
    println(io,JSON.json((;game=name,step,action,image=bytes2hex(sha256(vec(permutedims(frame)))),models)))
    flush(io)
end

function issue_variants()
    ARGS[6] in ("direct","reverse") || error("unrecognized order")
    out=ARGS[5]
    with_native_solver(ARGS[3],ARGS[4],out;dispatch=true) do solve,location,overlap
        open(joinpath(out,"programs.tsv"),"w") do programs
            open(joinpath(out,"extra.jsonl"),"w") do signed
                compare=(a...)->supplemental(signed,a...)
                drive(solve,location,overlap,programs,out;compare)
            end
        end
    end
end
issue_variants()
