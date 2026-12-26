# A generated reader consumes only member coordinates and a relative
# pre-action point. Do not send commands without a pointer to this DSL.
struct RoleReader
    proof::NamedTuple
    observed::Dict{Address,Tuple}
end

function reader_values(fields,at,points)
    values=Dict{Address,Tuple}()
    for point in points
        n=fields[at]
        n>0 && at+n<=length(fields) || error("Invalid generated word")
        word=Tuple(fields[at+1:at+n])
        get!(values,point,word)==word || error("Nonfunctional generated reader")
        at+=n+1
    end
    at==length(fields)+1 || error("Trailing generated word")
    values
end

function grow_role_reader(worker,pattern,questions,labels)
    all(q->q[2]==6,questions) || return nothing
    points=Address[q[3:4] for q in questions]
    # Even the full pointed relation cannot distinguish two equal inputs.
    quotient_conflict([quotient_codes(points)],labels)==(0,0) || return nothing
    request=IOBuffer()
    println(request,findfirst(==("reader_policy"),ACTION_OPERATIONS),' ',length(points))
    send_role_group(request,role_geometry(pattern))
    for point in points
        println(request,join(point,' '))
    end
    println(request,join(labels,' '))
    fields=action_exchange(worker,request,"reader_policy")
    definitions,partitions,solutions=fields[1:3]
    1<=partitions<=definitions && 0<=solutions<=definitions || error("Invalid reader count")
    if solutions==0
        length(fields)==3 || error("Unjustified reader")
        return nothing
    end
    at=4
    policies=NamedTuple[]
    for _ in 1:solutions
        classes,n=fields[at:at+1]
        at+=2
        0<n<=length(fields)÷3 && 1<=classes<=length(points) || error("Invalid reader size")
        code=NTuple{3,Int}[Tuple(fields[i:i+2]) for i in at:3:at+3n-1]
        all(1<=op<=17 && 0<=a<i && 0<=b<i for (i,(op,a,b)) in pairs(code)) || error("Invalid reader graph")
        push!(policies,(;classes,code))
        at+=3n
    end
    observed=reader_values(fields,at,points)
    inputs=[observed[p] for p in points]
    first(policies).classes==length(unique(inputs)) &&
        quotient_conflict([quotient_codes(inputs)],labels)==(0,0) || error("Reader did not separate its witness")
    RoleReader((;definitions,partitions,policies),observed)
end

function read_role_points(worker,pattern,reader,points)
    isempty(points) && return Dict{Address,Tuple}()
    code=first(reader.proof.policies).code
    request=IOBuffer()
    println(request,findfirst(==("interpret"),ACTION_OPERATIONS),' ',length(points))
    println(request,"1 ",length(code))
    send_role_group(request,role_geometry(pattern))
    for (x,y) in points
        println(request,"1 ",x,' ',y)
    end
    for instruction in code
        println(request,join(instruction,' '))
    end
    reader_values(action_exchange(worker,request,"interpret"),1,points)
end

function relative_read(reader,command,origin)
    isnothing(reader) && return nothing
    command[1]==6 || return nothing
    get(reader.observed,(command[2]-origin[1],command[3]-origin[2]),nothing)
end
