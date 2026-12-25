# Use exactly the same prediction, mutation, boundary and native CAP route
# as the ordinary frozen driver. Each variant lives in its own process.
include("v21_generated_freeze.jl")
include("v21_unseen_rules.jl")

const MODE=ARGS[6]
MODE in ("route","marker","masked","injected","main") || error("unknown arm")
if MODE=="masked"
    # The marker implementation has unspecialized entry points. Mask all
    # three at their call sites, leaving the other candidate families intact.
    @eval Effects begin
        marker_archive!(m::RebindMemory)=nothing
        marker_check!(m::RebindMemory,frame,command,roles,after,event)=nothing
        marker_predict!(taken,m::RebindMemory,frame,command,roles,trace,held,requested,clock)=nothing
    end
elseif MODE=="injected"
    # Only the frozen descriptions can fill choices. Re-read every current
    # pose from the new prefix and permit local refutation as usual.
    @eval Effects marker_basis(layer::RebindLayer)=nothing
end

function additional_arm()
    MODE=="injected" || return (identity,Set{String}())
    rules,development=read_rules(ARGS[7])
    function prepare(state)
        stored=state.rebindings.markers.prior
        isempty(stored) && append!(stored,rules)
        length(stored)==length(rules) && all(p->p[1]===p[2],zip(stored,rules)) ||
            error("live rule entered the injected control")
        nothing
    end
    prepare,development
end

function record_binding(io,development,name,step,command,frame,payload)
    generated=payload.generated
    groups=generated.trace.programs.bindings
    for row in groups
        if row.kind==:marker && MODE in ("route","masked")
            error("disabled marker appeared in $MODE")
        end
        for e in Iterators.flatten((row.support,row.counterexamples))
            if !(e in row.reads)
                MODE=="injected" && row.kind==:marker && e in development ||
                    error("observation outside the arm")
            end
        end
        if MODE=="injected" && row.kind==:marker && row.status==:issued
            any(in(development),row.support) || error("missing frozen rule support")
        end
    end
    labels=sort!(collect(generated.prediction.reads))
    input=bytes2hex(sha256(vec(permutedims(frame))))
    entry=(;name,step,command,input,reads=labels,
        proposed=generated.trace.proposed,removed=generated.trace.removed,bindings=groups)
    println(io,JSON.json(entry))
    flush(io)
end

function run_unseen()
    _,_,gap,root,output=ARGS
    prepare,development=additional_arm()
    with_native_solver(gap,root,output;dispatch=true) do solve,location,overlap
        open(joinpath(output,"programs.tsv"),"w") do programs
            open(joinpath(output,"members.jsonl"),"w") do members
                commit=(args...)->record_binding(members,development,args...)
                drive(solve,location,overlap,programs,output;prepare,commit,development)
            end
        end
    end
end

run_unseen()
