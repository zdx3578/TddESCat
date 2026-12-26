# The upstream drive dispatches the ordinary forecast before the suffix
# query. Only the latter uses a private continuation cursor.
include(abspath(ARGS[8]))
include("v21_persist_guards.jl")
include("v21_persist_cycle.jl")
include("v21_persist_basis.jl")

function persistent_query(cap,io,name,step,command,frame,menu,memory,state,overlap,payload,tail)
    commands=Effects.Command[command]
    if tail!="-"
        for entry in split(tail,'|')
            row=Tuple(parse.(Int,split(entry,',')))
            1<=first(row)<=7 || error("invalid conditional command")
            push!(commands,row)
        end
    end
    length(commands)<=5 || error("excess commands")
    context=cursor=branch=guards=nothing
    for (i,cmd) in pairs(commands)
        basis=cycles=""
        trace=payload.generated.trace
        defs=trace.programs.sweeps
        result=path_image(frame,cmd,payload.generated.prediction,trace.ordered)
        reason=path_next(result,cmd,commands,i,menu)
        if i==1 && reason==:continue
            cursor,isolated=path_cursor(memory,state)
            clock=clock_cursor(state,isolated,frame,defs,length(commands))
            branch=with_sweeps(isolated,clock)
            extra=state_cursor(memory,state,branch,frame)
            context=(;clock,extra)
            guards=condition_cursor(extra,cap)
            basis=basis_log(guards)
            cycles=extend_cycles!(guards,clock,state,length(commands))
        end
        packet=IOBuffer()
        signed_projection(packet,name,step,i,cmd,reason,frame,result,payload,context)
        bytes=take!(packet)
        last(bytes)==0x0a || error("truncated packet")
        write(io,view(bytes,1:length(bytes)-1))
        println(io,'\t',i==1 ? "" : join(guards.notes,'|'),'\t',
            isnothing(guards) ? "" : join(guards.diagrams,'|'),'\t',basis,'\t',cycles)
        reason==:continue || break
        body=Effects.Edit[Base.tail(e) for e in payload.generated.combined.edits if first(e)==0]
        charge_clock!(context.clock,frame,cmd,body,defs,result)
        cursor.previous=Effects.Change(string(-i),i==1 ? string(step-1) : string(1-i),
            cmd,size(frame),trace.ordered.windows,Effects.edits(frame,result))
        branch.ordered.previous=first(cmd)
        state_step!(context.extra,cursor,branch,frame,result,payload)
        conditioned=refresh_conditions!(guards,branch,frame,cmd,result)
        frame=result
        payload=predict(cursor,conditioned,frame,commands[i+1],menu,overlap)
    end
    flush(io)
end

function issue_persistence()
    _,_,gap,root,output=ARGS[1:5]
    with_native_solver(gap,root,output;dispatch=true) do solve,location,overlap
        open(joinpath(output,"programs.tsv"),"w") do programs
            open(joinpath(output,"paths.tsv"),"w") do io
                fields=(PATH_FIELDS...,"axes","clocks","advances","state","conditions","diagrams","basis","cycles")
                println(io,join(fields,'\t'))
                with_condition_cap(gap,root) do cap
                    compare=(args...)->persistent_query(cap,io,args...)
                    drive(solve,location,overlap,programs,output;compare)
                end
            end
        end
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    issue_persistence()
end
