# Force the same root as the published single-step and path experiments.
include(abspath(ARGS[6]))
include("v21_advance_clock.jl")
if length(ARGS)>=7
    include(abspath(ARGS[7]))
end

function phase_signature(d)
    join((d.axis...,d.mode,d.q,d.delta,d.stride,d.distinct),',')
end

function program_signature(p)
    encode_list(points)=join(points,':')
    join((p.gate,encode_list(p.schedule),encode_list(p.support)),',')
end

function with_sweeps(state,sweeps)
    copyfield(name)=name==:sweeps ? sweeps : getproperty(state,name)
    ids=fieldnames(typeof(state))
    NamedTuple{ids}(map(copyfield,ids))
end

function signed_projection(io,name,step,depth,command,reason,frame,result,payload,context)
    row=IOBuffer()
    path_record(row,name,step,depth,command,reason,frame,result,payload)
    bytes=take!(row)
    last(bytes)==0x0a || error("truncated path")
    write(io,view(bytes,1:length(bytes)-1))
    defs=payload.generated.trace.programs.sweeps
    axes=join(phase_signature.(defs),'|')
    schedule=depth==1 && !isnothing(context) ?
        join((program_signature(r.program) for r in context.clock.runs),'|') : ""
    notes=depth>1 ? clock_notes(context.clock) : ""
    detail=isnothing(context) || isnothing(context.extra) || depth==1 ? "" : state_note(context.extra)
    println(io,'\t',join((axes,schedule,notes,detail),'\t'))
end

function conditional_query(io,name,step,command,frame,menu,memory,state,overlap,payload,tail)
    commands=Effects.Command[command]
    if tail!="-"
        for entry in split(tail,'|')
            row=Tuple(parse.(Int,split(entry,',')))
            1<=first(row)<=7 || error("invalid future command")
            push!(commands,row)
        end
    end
    length(commands)<=5 || error("excess commands")
    context=cursor=branch=nothing
    for (i,cmd) in pairs(commands)
        trace=payload.generated.trace
        defs=trace.programs.sweeps
        result=path_image(frame,cmd,payload.generated.prediction,trace.ordered)
        reason=path_next(result,cmd,commands,i,menu)
        if i==1 && reason==:continue
            cursor,isolated=path_cursor(memory,state)
            clock=clock_cursor(state,isolated,frame,defs,length(commands))
            branch=with_sweeps(isolated,clock)
            extra=length(ARGS)>=7 ? state_cursor(memory,state,branch,frame) : nothing
            context=(;clock,extra)
        end
        signed_projection(io,name,step,i,cmd,reason,frame,result,payload,context)
        reason==:continue || break
        body=Effects.Edit[Base.tail(e) for e in payload.generated.combined.edits if first(e)==0]
        charge_clock!(context.clock,frame,cmd,body,defs,result)
        cursor.previous=Effects.Change(string(-i),i==1 ? string(step-1) : string(1-i),
            cmd,size(frame),trace.ordered.windows,Effects.edits(frame,result))
        branch.ordered.previous=first(cmd)
        if !isnothing(context.extra)
            state_step!(context.extra,cursor,branch,frame,result,payload)
        end
        frame=result
        payload=predict(cursor,branch,frame,commands[i+1],menu,overlap)
    end
    flush(io)
end

function freeze_conditionals()
    _,_,gap,root,output=ARGS[1:5]
    with_native_solver(gap,root,output;dispatch=true) do solve,location,overlap
        open(joinpath(output,"programs.tsv"),"w") do programs
            open(joinpath(output,"paths.tsv"),"w") do io
                println(io,join((PATH_FIELDS...,"axes","clocks","advances","state"),'\t'))
                compare=(args...)->conditional_query(io,args...)
                drive(solve,location,overlap,programs,output;compare)
            end
        end
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    freeze_conditionals()
end
