# An ordered public trace reader. No selected goal, candidate positions,
# historical model, route, or trial result enters the learner.
using CodecZlib, JSON, SHA
function read_prefix(file,limit)
    rows=NamedTuple[]
    open(file) do input
        stream=GzipDecompressorStream(input)
        try
            for line in eachline(stream)
                startswith(line,"{\"kind\":\"receipt\"") || continue
                entry=JSON.parse(line)
                data=entry.value
                action=data.action_input
                command=action.id==6 ? (6,action.data.x,action.data.y) : (action.id,-1,-1)
                frames=[permutedims(reduce(hcat,Vector{UInt8}.(f))) for f in data.frame]
                push!(rows,(;frames,command,number=entry.number,level=data.levels_completed,
                    menu=Int.(data.available_actions),state=data.state,reset=data.full_reset===true))
                entry.number>=limit && break
            end
        finally
            close(stream)
        end
    end
    last(rows).number==limit || error("absent prefix")
    rows
end

function load_history(file,limit)
    rows=read_prefix(file,limit)
    history=A.CommonHistory()
    for i in 2:length(rows)
        prior,row=rows[i-1],rows[i]
        if row.level!=prior.level || row.reset || row.command[1]==7 ||
            prior.state!="NOT_FINISHED" || row.state!="NOT_FINISHED"
            history=A.CommonHistory()
            continue
        end
        frame=last(prior.frames)
        change=A.concrete(string(row.number),string(prior.number),row.command,frame,row.frames)
        A.index_change!(history,change,frame;menu=prior.menu)
    end
    frame=last(last(rows).frames)
    model=A.common_model(history,frame,last(rows).menu)
    (;history,frame,model)
end

function evaluate_repetition(prefix,key,n)
    (;history,frame,model)=prefix
    steps=A.freeze_path(history,model,frame,fill(key,n))
    board=copy(frame)
    predicted=Matrix{UInt8}[]
    for step in steps
        A.write_edits!(board,step.writes)
        push!(predicted,copy(board))
    end
    (;predicted,steps,changed=sum(step->length(step.writes),steps),
        net=length(A.edits(frame,board)),digest=bytes2hex(sha256(JSON.json(steps))))
end
