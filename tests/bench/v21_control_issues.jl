# Pre-dispatch interventions for every member of the recorded action menu.
using JSON, SHA
include("v21_generated_freeze.jl")
isdefined(Effects,:ControlReading) ||
    Base.include(Effects,joinpath(abspath(ARGS[7]),"ControlComparisons.jl"))

function issue_controls(io,name,step,action,frame,menu,memory,state,overlap,payload,raw)
    issue=JSON.parse(String(raw))
    commands=Effects.Command[Tuple(Int.(c)) for c in issue["commands"]]
    baseline=Tuple(Int.(issue["baseline"]))
    target=Effects.Edit[Tuple(Int.(e[2:end])) for e in issue["target"]]
    all(c->first(c) in menu,commands) && all(e->e[1]==0,issue["target"]) ||
        error("unavailable command or intermediate goal")
    all(e->frame[e[2]+1,e[1]+1]==e[3],target) || error("unbound target")
    signed=(;capture=name,step,input=bytes2hex(sha256(vec(permutedims(frame)))),action,
            baseline,commands,target=issue["target"])
    if isempty(target)
        proposal=merge(signed,(;reason=first(action)==7 ? :isolated : :no_goal,
                                selected=nothing,forecasts=[]))
    else
        forecasts=Vector{NamedTuple}(undef,length(commands))
        values=Vector{Effects.ControlReading}(undef,length(commands))
        order=ARGS[6]=="reverse" ? reverse(eachindex(commands)) : eachindex(commands)
        internal=matches=compared=0
        function equalize(queries)
            internal+=length(queries)
            overlap(queries)
        end
        function compare(queries)
            compared+=length(queries)
            hit=overlap(queries)
            matches+=count(hit)
            hit
        end
        for i in order
            c=commands[i]
            generated=if c==action
                internal+=payload.questions
                payload.generated
            else
                common=Effects.common_forecast(memory.history,frame,c,menu)
                Effects.generated_forecast(state,memory,frame,c,common;equalize)
            end
            reading=Effects.control_reading(generated)
            values[i]=reading
            all(ref->parse(Int,ref)<step,reading.reads) || error("future candidate source")
            forecasts[i]=(;command=c,generated=encode(generated.prediction),reading.reads,
                          held=[(0,e...) for e in reading.held])
        end
        choice=Effects.compare_controls(target,values,action,baseline;equalize=compare)
        proposal=merge(signed,choice,(;forecasts,compared,matches,internal))
    end
    println(io,JSON.json(proposal))
    flush(io)
end

function recorded_controls()
    _,_,gap,root,output=ARGS
    ARGS[6] in ("direct","reverse") || error("unknown candidate order")
    with_native_solver(gap,root,output;dispatch=true) do solve,location,overlap
        open(joinpath(output,"programs.tsv"),"w") do programs
            open(joinpath(output,"signed.jsonl"),"w") do issues
                compare=(args...)->issue_controls(issues,args...)
                drive(solve,location,overlap,programs,output;compare)
            end
        end
    end
end
recorded_controls()
