# A generated reader consumes only member coordinates and a relative
# pre-action point. Do not send commands without a pointer to this DSL.
struct RoleReader
    proof::NamedTuple
    observed::Dict{Address,Tuple}
    training::Vector{NTuple{3,Int}}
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

function checked_role_reader(fields,questions,labels)
    all(q->q[2]==6,questions) || error("Non-pointer reader")
    points=Address[q[3:4] for q in questions]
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
    allunique(policies) && policies[1].classes==length(unique(inputs)) &&
        quotient_conflict([quotient_codes(inputs)],labels)==(0,0) || error("Reader did not separate its witness")
    training=NTuple{3,Int}[(p...,y) for (p,y) in zip(points,labels)]
    RoleReader((;definitions,partitions,policies,agreement=1),observed,training)
end

# A word addresses one quotient class. Its label is reusable only if every
# program has an observed, consistent answer, including tied definitions.
function read_role_points(worker,pattern,reader,points)
    isempty(points) && return Dict{Address,NamedTuple}()
    policies=reader.proof.policies
    training=reader.training
    request=IOBuffer()
    println(request,findfirst(==("interpret"),ACTION_OPERATIONS),' ',length(points))
    println(request,"1 ",-length(policies))
    send_role_group(request,role_geometry(pattern))
    for (x,y) in points
        println(request,"1 ",x,' ',y)
    end
    println(request,length(training))
    println(request,join(Iterators.flatten((1,x,y,yvalue) for (x,y,yvalue) in training),' '))
    for policy in policies
        println(request,length(policy.code))
        println(request,join(Iterators.flatten(policy.code),' '))
    end
    fields=action_exchange(worker,request,"interpret")
    width=length(policies)
    distinct=length(union(Set(row[1:2] for row in training),points))
    length(fields)>=6+width && fields[1:3]==[1,width,distinct] &&
        fields[4]==sum(p->length(p.code),policies) && 1<=fields[5]<=fields[4] &&
        fields[6:5+width]==getproperty.(policies,:classes) || error("Changed generated reader frontier")
    at=6+width
    count=fields[at]; at+=1
    0<=count<=width*length(points) || error("Invalid evidence pools")
    pools=Vector{Int}[]
    for _ in 1:count
        n=fields[at]; at+=1
        1<=n<=length(training) && at+n<=length(fields) || error("Invalid generated support")
        roots=fields[at:at+n-1]; at+=n
        issorted(roots) && allunique(roots) && all(i->i in eachindex(training),roots) &&
            allequal(training[i][3] for i in roots) || error("Unsupported reader answer")
        push!(pools,roots)
    end
    allunique(pools) || error("Repeated generated support")
    used=BitSet()
    results=Dict{Address,NamedTuple}()
    for point in points
        code,n=fields[at:at+1]; at+=2
        n>=0 && at+n+width<=length(fields)+1 || error("Incomplete generated word")
        word=Tuple(fields[at:at+n-1]); at+=n
        refs=fields[at:at+width-1]; at+=width
        all(i->0<=i<=count,refs) || error("Unbound reader certificate")
        missing=findall(iszero,refs)
        seen=Set{Int}()
        for i in refs
            i==0 && continue
            push!(used,i)
            push!(seen,training[first(pools[i])][3])
        end
        clash=length(seen)>1
        expected=clash ? (isempty(missing) ? -1 : -2) : isempty(missing) ? only(seen) : 0
        expected==code && (n>0)==(code>0) || error("Incomplete reader agreement")
        response=(;word,code,missing,clash,refs,pools,shared=fields[5],unshared=fields[4])
        get!(results,point,response)==response || error("Contradictory reader execution")
    end
    length(used)==count && at==length(fields)+1 || error("Unconsumed generated evidence")
    results
end

function relative_read(reader,command,origin)
    isnothing(reader) && return nothing
    command[1]==6 || return nothing
    get(reader.observed,(command[2]-origin[1],command[3]-origin[2]),nothing)
end
