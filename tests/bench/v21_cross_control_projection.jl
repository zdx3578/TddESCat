# Preserve the old six-dimensional OrderTransfer projection. It cannot
# synthesize a new pigment. Only a retained role can imply a held target.
using TddESCat, SHA
const T=TddESCat
const RoleKey=Tuple{String,Union{Nothing,Tuple{Int,Int}}}
const Cost=Dict{String,Int}
add!(stats,key,n=1)=(stats[key]=get(stats,key,0)+n)
function take_frame(row)
    h,w=Int(row["height"]),Int(row["width"])
    return permutedims(reshape(hex2bytes(row["image"]),w,h))
end
function stream_visit(ask,settle,path)
    open(path) do raw
        io=T.CodecZlib.GzipDecompressorStream(raw)
        info=T.JSON.parse(readline(io))
        family=T.order_game(info["game"])
        state=T.RebindingHistory(info["game"],"")
        prior=nothing
        frame=nothing
        floor=0
        while !eof(io)
            issue=T.JSON.parse(readline(io))
            issue["kind"]=="issue" || error("missing public issue")
            code=Int(issue["command"][1])
            current=(;state,info,prior,frame,floor,family,code,step=Int(issue["step"]),issue)
            pending=ask(current)
            reply=T.JSON.parse(readline(io))
            reply["kind"]=="reply" && reply["step"]==current.step || error("misaligned receipt")
            after=take_frame(reply)
            if reply["continuous"]
                T.guard_command(code) && !isnothing(prior) || error("nonordinary projection source")
                settle(current,pending,after)
                push!(state.commands,code)
                push!(state.events,string(current.step))
            else
                empty!(state.commands)
                empty!(state.events)
                empty!(state.readings)
                floor=current.step
            end
            frame=after
            prior=reply
        end
        close(io)
    end
end

function key_for(role,command)
    point=command[1]==6 ? (Int(command[2]),Int(command[3])) .- role.origin : nothing
    return (role.key,point)
end

function unresolved_roles(scene,query)
    w=size(scene.labels,2)
    select(p)=scene.labels[div(p,w)+1,mod(p,w)+1]
    cmd=query["command"]
    clicked=first(cmd)==6 ? scene.labels[cmd[3]+1,cmd[2]+1] : nothing
    veto=Set(select(p) for p in query["written"])
    byrole=Dict{Int,Vector{Int}}()
    for p in query["sites"]
        index=select(p)
        !isnothing(clicked) && index!=clicked && continue
        index in veto && continue
        push!(get!(Vector{Int},byrole,index),p)
    end
    return sort!(collect(byrole);by=first)
end

function demand(files,stats)
    # This is a lossless lookup index, not a training frequency. Each query
    # uses only its own exact template, never the set or order of other keys.
    wanted=Dict{RoleKey,Set{String}}()
    function ask(current)
        trials=current.issue["queries"]
        isempty(trials) && return
        scene=T.rebind_scene(current.frame)
        for trial in trials
            cmd=trial["command"]
            for (index,pixels) in unresolved_roles(scene,trial)
                key=key_for(scene.roles[index],cmd)
                push!(get!(Set{String},wanted,key),current.family)
                add!(stats,"role_queries")
                add!(stats,"target_cells",length(pixels))
            end
        end
    end
    for file in files
        stream_visit(ask,(_,_,_)->nothing,file)
    end
    stats["keys"]=length(wanted)
    return wanted
end

function command_roles(scene,cmd)
    return first(cmd)==6 ? (scene.labels[cmd[3]+1,cmd[2]+1]:scene.labels[cmd[3]+1,cmd[2]+1]) :
        eachindex(scene.roles)
end

function views(current,code)
    symbols=[T.relative_command(id,code) for id in Iterators.reverse(current.state.commands)]
    temporal=T.order_value(T.REBINDING_VIEWS.time,T.REBINDING_SCHEMA*"time",symbols)
    menu=[id==6 ? "point" : id==7 ? "isolated" : "button" for id in current.prior["menu"]]
    ports=T.order_value(T.REBINDING_VIEWS.condition,T.REBINDING_SCHEMA*"condition",menu)
    return temporal,ports
end

function action_dict(cmd)
    id=Int(cmd[1])
    return id==6 ? Dict("id"=>id,"x"=>Int(cmd[2]),"y"=>Int(cmd[3])) : Dict("id"=>id)
end

# Witness membership and history labels use only settled, ordinary measurements.
function admit!(state,key,code,step,value)
    records=get!(Vector{NamedTuple},state.readings,(key,code))
    event=string(step)
    any(r->r.event==event && r.value==value,records) || push!(records,(;event,value))
end

function role_id(key)
    return T.semantic_hash((isnothing(key[2]) ? "button" : "point",key[1],key[2]))
end

function address(row)
    return (;row.game,row.stream,row.step,row.root,row.role.site,row.value)
end

function detect!(index,blocks,row,key,targets)
    axes=row.role.axes
    shape=Tuple(axes[k].known for k in (:set,:attribute,:condition,:object,:time))
    mechanism=axes.mechanism
    group=get!(Vector{NamedTuple},get!(Dict{Any,Vector{NamedTuple}},index,key),shape)
    for other in group
        other.value==row.value && continue
        known=other.role.axes.mechanism
        if T.order_finite(mechanism) && T.order_finite(known) && mechanism.known!=known.known
            continue
        end
        for target in targets
            row.family!=target && other.family!=target || continue
            haskey(blocks,(key,target)) || (blocks[key,target]=(other,row))
        end
    end
    # Other examples with the same source family, label and all readings
    # are redundant for finding a conflicting pair. They remain in training.
    any(r->r.value==row.value && r.family==row.family &&
        r.role.axes.mechanism.known==mechanism.known,group) || push!(group,row)
end

function teach(files,wanted,stats)
    rows=Dict{RoleKey,Vector{NamedTuple}}()
    blocked=Dict{Tuple{RoleKey,String},Tuple{NamedTuple,NamedTuple}}()
    index=Dict{RoleKey,Dict{Any,Vector{NamedTuple}}}()
    function ask(current)
        T.guard_command(current.code) || return nothing
        scene=T.rebind_scene(current.frame)
        cmd=current.issue["command"]
        action=action_dict(cmd)
        pending=NamedTuple[]
        temporal=ports=nothing
        for i in command_roles(scene,cmd)
            key=key_for(scene.roles[i],cmd)
            add!(stats,"source_raw")
            targets=get(wanted,key,nothing)
            isnothing(targets) && continue
            any(!=(current.family),targets) || continue
            add!(stats,"source_rows")
            any(t->t!=current.family && !haskey(blocked,(key,t)),targets) || continue
            if isnothing(ports)
                temporal,ports=views(current,current.code)
            end
            role=T.before_role_orders(current.state,action,scene,i,temporal,ports)
            # Store the contiguous range once with the event. The dependency
            # list can be recovered exactly from (floor,step).
            length(role.history)==current.step-current.floor-1 || error("history range changed")
            compact=merge(role,(;history=String[]))
            push!(pending,(;key,role=compact,cells=scene.roles[i].cells))
            add!(stats,"computed_roles")
        end
        return pending
    end
    function settle(current,pending,after)
        root=bytes2hex(sha256(current.family*current.issue["root"]))
        for item in pending
            key=item.key
            role=item.role
            value=T.role_change(current.frame,after,item.cells)
            row=(;game=String(current.info["game"]),stream=Int(current.info["stream"]),current.step,
                 current.floor,current.family,event=string(current.step),before=string(current.step-1),
                 role,value,root)
            admit!(current.state,role.key,current.code,current.step,value)
            targets=wanted[key]
            if all(t->haskey(blocked,(key,t)),targets)
                continue
            end
            detect!(index,blocked,row,key,targets)
            if all(t->haskey(blocked,(key,t)),targets)
                delete!(rows,key)
                delete!(index,key)
            else
                push!(get!(Vector{NamedTuple},rows,key),row)
            end
        end
    end
    for (i,path) in pairs(files)
        stream_visit(ask,settle,path)
        if i%10==0
            println("train ",i," ",length(rows)," ",length(blocked)," ",T.JSON.json(stats))
            flush(stdout)
        end
    end
    stats["early_conflicts"]=length(blocked)
    stats["live_keys"]=length(rows)
    return (;rows,blocked)
end

function library_for(pool,key,game,write,stats)
    family=T.order_game(game)
    blocked=get(pool.blocked,(key,family),nothing)
    target=role_id(key)
    if !isnothing(blocked)
        trial=T.order_transfer_library(game,blocked)
        isempty(T.transfer_plan(trial,target).selected) || error("early rejection did not reproduce")
        write((;game,key=target,kind="obstruction",rows=address.(blocked)))
        add!(stats,"verified_obstructions")
        return nothing
    end
    sources=get(pool.rows,key,())
    library=T.order_transfer_library(game,(r for r in sources if r.family!=family))
    plan=T.transfer_plan(library,target)
    records=get(library.rows,target,())
    all(r->r.family!=family,records) || error("target leaked into training")
    write((;game,key=target,kind="projection",status=plan.result.status,plan.selected,
           rows=address.(records)))
    add!(stats,"library_queries")
    add!(stats,"suppliers",length(records))
    return library
end

function apply_projection(path,pool,emit,register,stats)
    libraries=Dict{RoleKey,Union{Nothing,T.OrderTransferLibrary}}()
    known=Set{RoleKey}()
    function ask(current)
        T.guard_command(current.code) || current.code==7 || return nothing
        game=String(current.info["game"])
        trials=current.issue["queries"]
        scene=T.rebind_scene(current.frame)
        pending=NamedTuple[]
        results=NamedTuple[]
        for query in trials
            cmd=query["command"]
            action=action_dict(cmd)
            code=action["id"]
            temporal=ports=nothing
            for (index,pixels) in unresolved_roles(scene,query)
                key=key_for(scene.roles[index],cmd)
                push!(known,key)
                library=get!(libraries,key) do
                    library_for(pool,key,game,register,stats)
                end
                attr=(;index=Int(query["index"]),key=role_id(key),pixels)
                if isnothing(library)
                    push!(results,(;attr...,status="obstruction"))
                    add!(stats,"status_obstruction")
                    continue
                end
                if isnothing(ports)
                    temporal,ports=views(current,code)
                end
                role=T.before_role_orders(current.state,action,scene,index,temporal,ports)
                role.key==attr.key || error("role lookup changed")
                statement=T.transfer_proposal(library,role,code)
                votes=[(;v.key,v.address,v.value,v.withdrawn,v.hits) for v in statement.hypotheses]
                push!(results,(;attr...,role.site,role.reads,statement.status,statement.expected,votes))
                add!(stats,"status_"*String(statement.status))
                if !isnothing(statement.expected)
                    add!(stats,"roles_"*String(statement.expected))
                    add!(stats,"pixels_"*String(statement.expected),length(pixels))
                end
                if cmd==current.issue["command"]
                    push!(pending,(;library,statement,cells=scene.roles[index].cells))
                end
            end
        end
        emit((;game,stream=current.info["stream"],current.step,current.floor,results))
        return (;pending,scene)
    end
    function settle(current,before,after)
        cmd=current.issue["command"]
        for j in command_roles(before.scene,cmd)
            role=before.scene.roles[j]
            key=key_for(role,cmd)
            # Earlier occurrences of a key can predate the first control
            # question using it. Keep actual port history, not hypothetical probes.
            value=T.role_change(current.frame,after,role.cells)
            admit!(current.state,role_id(key),current.code,current.step,value)
        end
        for item in before.pending
            value=T.role_change(current.frame,after,item.cells)
            for v in item.statement.hypotheses
                if isempty(v.withdrawn) && v.value!=value
                    push!(get!(Set{String},item.library.revoked,v.address),string(current.step))
                    add!(stats,"withdrawn")
                end
            end
        end
    end
    stream_visit(ask,settle,path)
    return length(known)
end

function write_rows(body,filename)
    !ispath(filename) || error("file exists")
    open(filename,"w") do raw
        io=T.CodecZlib.GzipCompressorStream(raw)
        try
            body(row->println(io,T.JSON.json(row)))
        finally
            close(io)
        end
    end
end

function run_projection(root,output)
    stats=Cost()
    db=T.JSON.parsefile(joinpath(root,"inputs.json"))
    files=String[]
    targets=String[]
    for i in 1:length(db["files"])
        name=string(i)*".jsonl.gz"
        file=joinpath(root,name)
        bytes2hex(sha256(read(file)))==db["files"][name] || error("different source stream")
        push!(files,file)
        open(file) do raw
            stream=T.CodecZlib.GzipDecompressorStream(raw)
            info=T.JSON.parse(readline(stream))
            info["batch"]=="joint" && push!(targets,file)
            close(stream)
        end
    end
    wanted=demand(targets,stats)
    println("needed ",T.JSON.json(stats)); flush(stdout)
    pool=teach(files,wanted,stats)
    mkdir(output)
    write_rows(joinpath(output,"evidence.jsonl.gz")) do emit
        write_rows(joinpath(output,"projection.jsonl.gz")) do record
            for (i,file) in pairs(targets)
                count=apply_projection(file,pool,record,emit,stats)
                println("apply ",i," ",count," ",T.JSON.json(stats)); flush(stdout)
            end
        end
    end
    open(joinpath(output,"projection.json"),"w") do io
        println(io,T.JSON.json((;stats,inputs=bytes2hex(sha256(read(joinpath(root,"inputs.json")))),
            source=bytes2hex(sha256(read(@__FILE__))))))
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && run_projection(ARGS...)
