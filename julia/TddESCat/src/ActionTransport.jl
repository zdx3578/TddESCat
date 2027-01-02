# One sealed worker for the entire learner. Only integers and a closed set of
# reply tags cross the wire. Keep the lock through validation and accounting.
# BEGIN generated from gap/ActionCognition/protocol.tsv
const ACTION_PROTOCOL=27
const ACTION_OPERATIONS=("matches","cover","binding","visible","preimage","projection","factor","finite","minima","partitions","incidence","rebuild","offsets","inverse","rebind","restrict","trial_order","obligations","synthesize","interpret","derive","consume","retire","constructions","squares","glue","scope_train","scope_apply","leaders","service_plan","service_order","service_front","deadline","round","duties","comparison","preserve_scope","preserve","tied_probes","transfer","gain_program","modify_generator","authority","gain_select","reader_policy","information_orders","role_review","history_paths","history_feedback","projection_review","role_witnesses","revision_roots","revision_trial","concepts","rational_rank","joint_search","join_support","integer_expressions","wire_schedule","producer_nodes","window_order","window_demand","unclaimed","observation_agenda","anti_unify","order_bounds","order_covers","measure_intervals","occupied_gap","numeric_roles","role_pushout","window_review","construction_slice","fit_role","public_domain","finite_terms","search_inventory","member_quotients","predicate_regions",)
const ACTION_SHAPES=((1,0,0,2),(1,0,0,8),(1,0,1,0),(1,64,0,1),(1,0,0,1),(1,0,1,0),(1,0,1,0),(0,0,1,0),(1,0,0,1),(1,0,0,1),(1,0,0,4),(1,0,1,0),(1,0,0,1),(1,0,0,1),(1,0,0,2),(1,0,0,2),(1,0,0,10),(1,0,0,1),(1,0,0,2),(1,0,0,2),(1,0,0,1),(1,0,0,3),(1,0,0,1),(1,2,0,-1),(1,0,0,1),(1,0,1,0),(1,0,0,4),(1,0,0,4),(1,0,0,2),(1,0,0,1),(1,0,6,0),(1,0,0,7),(1,0,0,3),(1,0,3,0),(1,0,0,2),(1,0,0,2),(1,0,0,2),(1,0,0,2),(1,0,0,1),(1,0,0,1),(1,0,0,2),(1,0,0,1),(1,0,0,1),(1,0,0,1),(1,0,0,1),(1,0,6,0),(1,0,0,2),(1,0,0,3),(1,0,0,1),(1,0,0,2),(1,0,0,2),(1,0,0,2),(1,0,2,0),(1,0,0,3),(1,0,0,1),(1,0,0,6),(1,0,0,1),(1,0,1,0),(1,0,0,3),(1,0,1,0),(1,0,0,6),(1,0,0,1),(1,0,0,9),(1,0,0,5),(1,0,0,2),(1,0,0,2),(1,0,1,1),(1,0,0,10),(1,0,0,2),(1,0,1,0),(1,0,0,3),(1,1,0,8),(1,0,0,2),(1,0,0,2),(1,7,0,7),(1,0,0,6),(1,1,0,-1),(1,0,0,3),(1,0,0,1),)
const ACTION_AUTHORITY_WIDTHS=(11,14,7,8,11,10,7,4,5,3,2,9,13,9,3,9,3,17,6,8,9,14,7,3,10,11,13,6,4,3,5,)
# END generated protocol
const ACTION_PACKAGE=normpath(joinpath(@__DIR__,"../../../gap/ActionCognition"))
const ACTION_PROGRAM=joinpath(ACTION_PACKAGE,"bin","serve.g")
const QuotientProof = @NamedTuple{classes::Vector{Int},table::Vector{Int},witness::Tuple{Int,Int}}

mutable struct ActionKernel
    process::Base.Process
    versions::Vector{String}
    session::Int
    sequence::Int
    sent::Int
    received::Int
    cache::Dict{Tuple{Vector{Int},Vector{Int}},QuotientProof}
    cache_bytes::Int
    native_calls::Int
    cache_hits::Int
    failures::Int
    search_windows::Dict{Tuple{UInt,Symbol},NamedTuple}
    gain_windows::Dict{Tuple{UInt,Symbol,Symbol,Int},NamedTuple}
    gain_active::Bool
    # Completed protocol exchanges, without any bindings or model identity.
    traffic::Vector{NTuple{4,Int}}
    authority_traffic::Dict{Int,NTuple{4,Int}}
    guard::ReentrantLock
end

function action_reply(fields,tag,id,sequence,::Type{T}=Int;max_width=nothing) where T<:Integer
    # A minima reply can contain millions of fields. Keep only the typed
    # result, without building a token vector and a second slice of its body.
    invalid()=error("Wrong action session, sequence, operation or width for $tag")
    expected=(ACTION_PROTOCOL,id,sequence)
    values=T[]
    width=-1
    count=0
    for field in fields
        count+=1
        if count==1
            field==tag || invalid()
        elseif count<5
            parse(Int,field)==expected[count-1] || invalid()
        elseif count==5
            width=parse(Int,field)
            width>=0 || invalid()
            if !isnothing(max_width)
                width<=max_width || invalid()
                sizehint!(values,width)
            end
        else
            count-5<=width || invalid()
            push!(values,parse(T,field))
        end
    end
    count>=5 && count-5==width || invalid()
    return values
end

# Each integer in the body needs at least one digit and a separator.
# Bound the reservation by the bytes actually received.
action_line(line,tag,id,sequence,::Type{T}=Int) where T<:Integer =
    action_reply(eachsplit(line),tag,id,sequence,T;max_width=sizeof(line)÷2)

# Callers serialize the count and body only. Derive the wire number and
# the reply tag from the same symbol, before reserving a session sequence.
function action_number(tag)
    op=findfirst(==(tag),ACTION_OPERATIONS)
    isnothing(op) && error("Undeclared native operation $tag")
    op
end

# Domain counters include the operation and space but exclude the envelope.
action_payload_bytes(tag,request)=position(request)+ndigits(action_number(tag))+1

function action_header(payload,tag)
    op=action_number(tag)
    stop=findfirst(==(0x0a),payload)
    !isnothing(stop) && 2<=stop<=20 && last(payload)==0x0a ||
        error("Truncated native question for $tag")
    n=tryparse(Int,String(copy(@view payload[1:stop-1])))
    low,high,scale,offset=ACTION_SHAPES[op]
    !isnothing(n) && low<=n && (high==0 || n<=high) ||
        error("Invalid native size for $tag")
    if offset<0
        stop==length(payload) || error("Unexpected body for $tag")
    else
        lastfield=findnext(==(0x0a),payload,stop+1)
        isnothing(lastfield) && error("Missing native body for $tag")
        # Match GAP SplitString. Several packed producers leave a final
        # delimiter, which must not introduce a phantom integer.
        width=0
        space=true
        @inbounds for k in stop+1:lastfield-1
            current=payload[k] in (0x20,0x09,0x0d)
            width+=space & !current
            space=current
        end
        width==Base.checked_add(Base.checked_mul(scale,n),offset) ||
            error("Wrong initial native width for $tag")
    end
    op
end

function action_exchange(w::ActionKernel,request,tag,::Type{T}=Int) where T<:Integer
    lock(w.guard) do
        payload=take!(request)
        operation=action_header(payload,tag)
        w.sequence+=1
        started=time_ns()
        frame=IOBuffer()
        write(frame,"$ACTION_PROTOCOL $(w.session) $(w.sequence) $operation ",payload)
        bytes=take!(frame)
        write(w.process,bytes)==length(bytes) || error("Truncated native question")
        w.sent+=length(bytes)
        flush(w.process)
        line=readline(w.process;keep=true)
        endswith(line,'\n') || error("Truncated native action reply")
        w.received+=sizeof(line)
        answer=action_line(line,tag,w.session,w.sequence,T)
        requests,sent,received,elapsed=w.traffic[operation]
        w.traffic[operation]=(requests+1,sent+length(bytes),received+sizeof(line),
                              elapsed+Int(time_ns()-started))
        answer
    end
end

function operation_traffic(w::ActionKernel)
    lock(w.guard) do
        [(;operation=ACTION_OPERATIONS[i],requests=row[1],sent=row[2],received=row[3],wall_ns=row[4])
         for (i,row) in enumerate(w.traffic) if row[1]>0]
    end
end

function with_action_kernel(f,gap,roots,versions)
    realpath(last(split(roots,';')))==dirname(realpath(gap)) ||
        error("Invalid GAP root order: executable root must be last")
    process=open(`$gap -l $roots -b -q -r -A --quitonbreak --alwaystrace $ACTION_PROGRAM`,"r+")
    try
        session=Int(time_ns() % (typemax(Int)-1))+1
        write(process,"$ACTION_PROTOCOL $session 0 0 0\n")
        flush(process)
        ready=split(readline(process))
        expected=["ready",string(ACTION_PROTOCOL),string(session),"0",versions...,join(ACTION_OPERATIONS,',')]
        ready==expected || error("Native CAP identity mismatch: expected $expected, loaded $ready")
        kernel=ActionKernel(process,copy(versions),session,0,0,0,Dict(),0,0,0,0,Dict(),Dict(),true,
                            fill((0,0,0,0),length(ACTION_OPERATIONS)),Dict(),ReentrantLock())
        result=f(kernel)
        lock(kernel.guard) do
            write(process,"$ACTION_PROTOCOL $session $(kernel.sequence+1) 0 0\n")
            close(process.in)
            totals=split(readline(process))
            length(totals)==6 && totals[1]=="finished" &&
                parse.(Int,totals[2:4])==[ACTION_PROTOCOL,session,kernel.sequence+1] ||
                error("Incomplete native action session")
            blocks,shapes=parse.(Int,totals[5:6])
            0<=shapes<=min(blocks,254) || error("Invalid finite quotient count")
            isempty(read(process,String)) || error("Duplicate native reply")
            wait(process)
            success(process) || error("Native action session failed")
            authority=kernel.traffic[findfirst(==("authority"),ACTION_OPERATIONS)]
            total=(0,0,0,0)
            for mode in sort!(collect(keys(kernel.authority_traffic)))
                row=kernel.authority_traffic[mode]
                total=total .+ row
                println(stderr,"action_cap_authority session=",session," mode=",mode,
                        " requests=",row[1]," sent=",row[2]," received=",row[3]," wall_ns=",row[4])
            end
            total==authority || error("Unattributed native authority traffic")
            for row in operation_traffic(kernel)
                println(stderr,"action_cap_work session=",session," operation=",row.operation,
                        " requests=",row.requests," sent=",row.sent," received=",row.received," wall_ns=",row.wall_ns)
            end
            println(stderr,"action_cap session=",session," requests=",kernel.sequence,
                " sent=",kernel.sent," received=",kernel.received," quotient_blocks=",blocks,
                " native_quotients=",shapes," factors=",kernel.native_calls," hits=",kernel.cache_hits)
        end
        return result
    finally
        process_running(process) && kill(process)
        isopen(process.in) && close(process.in)
        wait(process)
        close(process)
    end
end

function quotient_stats(worker::ActionKernel)
    lock(worker.guard) do
        (;worker.native_calls,worker.cache_hits,worker.failures)
    end
end

function dense_quotient_column(column,count)
    count>0 && length(column)==count && minimum(column)==1 && maximum(column)<=count &&
        length(BitSet(column))==maximum(column)
end

# Canonicalize on read, never by the outcome. Unlike command bindings,
# numeric diagrams admit renaming of every atom and reordering of input axes.
function joint_column(columns,n)
    joint=ones(Int,n)
    for column in columns
        dense_quotient_column(column,n) || throw(ArgumentError("Expected aligned dense quotient readings"))
        seen=Dict{Tuple{Int,Int},Int}()
        for i in 1:n
            joint[i]=get!(seen,(joint[i],column[i]),length(seen)+1)
        end
    end
    joint
end

function checked_quotient(numbers,key,answers)::QuotientProof
    n=length(answers)
    length(numbers)>=3+n || error("Incomplete quotient answer")
    groups,left,right=numbers[1:3]
    classes=numbers[4:3+n]
    table=numbers[4+n:end]
    classes==key && maximum(classes)==groups || error("Invalid quotient projection")
    if (left,right)==(0,0)
        length(table)==groups && table[classes]==answers || error("Invalid quotient action")
    else
        isempty(table) && 1<=left<right<=n &&
            classes[left]==classes[right] && answers[left]!=answers[right] ||
            error("Invalid quotient conflict witness")
    end
    (;classes,table,witness=(left,right))
end

function quotient_factor!(worker::ActionKernel,columns::Vector{Vector{Int}},answers::Vector{Int})
    n=length(answers)
    dense_quotient_column(answers,n) || throw(ArgumentError("Expected nonempty dense answers"))
    key=joint_column(columns,n)
    # Cache only a numeric diagram. Rebind concrete answers on every read.
    target=quotient_codes(answers)
    labels=zeros(Int,maximum(target))
    for i in eachindex(target)
        labels[target[i]]=answers[i]
    end
    lock(worker.guard) do
        isopen(worker.process.in) || error("Closed quotient session")
        proof=get(worker.cache,(key,target),nothing)
        if isnothing(proof)
            request=IOBuffer()
            println(request,n)
            println(request,join(key,' '))
            println(request,join(target,' '))
            proof=checked_quotient(action_exchange(worker,request,"factor"),key,target)
            worker.native_calls+=1
            worker.failures+=Int(proof.witness!=(0,0))
            payload=sizeof(key)+sizeof(target)+sizeof(proof.classes)+sizeof(proof.table)
            if payload<=8*1024^2
                if length(worker.cache)>=2048 || worker.cache_bytes+payload>8*1024^2
                    empty!(worker.cache)
                    worker.cache_bytes=0
                end
                worker.cache[(key,target)]=proof
                worker.cache_bytes+=payload
            end
        else
            worker.cache_hits+=1
        end
        (;classes=copy(proof.classes),table=labels[proof.table],witness=proof.witness)
    end
end
