# A bound role is a set of distinct sites and an ordered, reversible
# map of each site's public pre-value. The first address is a coordinate
# origin only. It cannot resolve a choice between two valid bindings.
const OffsetWord=Vector{Address}

function role_pattern(sites,frame)
    points=sort!(collect(Address,sites))
    !isempty(points) && allunique(points) || throw(ArgumentError("invalid member correspondence"))
    x,y=first(points)
    NTuple{3,Int}[(i-x,j-y,frame[j+1,i+1]) for (i,j) in points]
end

bound_sites(pattern,origin)=Address[(x+origin[1],y+origin[2]) for (x,y,_) in pattern]
role_geometry(pattern)=Address[(x,y) for (x,y,_) in pattern]

function role_match_cost(frame,pattern,origin)
    for (k,(x,y,v)) in pairs(pattern)
        i=x+origin[1]+1
        j=y+origin[2]+1
        checkbounds(Bool,frame,j,i) && frame[j,i]==v || return (false,k)
    end
    (true,length(pattern))
end

role_matches(frame,pattern,origin)=first(role_match_cost(frame,pattern,origin))

function send_role_group(io,group)
    !isempty(group) && allunique(group) || throw(ArgumentError("empty or repeated role"))
    println(io,length(group))
    println(io,join(Iterators.flatten(group),' '))
end

function read_points(reply,start,n)
    0<=n && start+2n<=length(reply)+1 || error("invalid role fibre length")
    points=Address[(reply[i],reply[i+1]) for i in start:2:start+2n-1]
    issorted(points) && allunique(points) || error("unordered or duplicate role alternatives")
    points
end

# Batched rebinding. Filter by the least frequent visible pigment before
# testing the remaining endpoints. The oracle checks completeness by a
# second, exhaustive enumeration kept outside the learner.
function rebind_roles(worker,patterns,frame;fixed=nothing)
    result=NamedTuple[]
    isempty(patterns) && return result
    request=IOBuffer()
    restricted=!isnothing(fixed)
    restricted && length(fixed)!=length(patterns) && throw(ArgumentError("unaligned role domains"))
    println(request,restricted ? "16 " : "15 ",length(patterns))
    println(request,size(frame,1),' ',size(frame,2))
    println(request,join((Int(v) for v in transpose(frame)),' '))
    for pattern in patterns
        !isempty(pattern) && first(pattern)[1:2]==(0,0) && allunique(role_geometry(pattern)) &&
            all(t->0<=t[3]<=255,pattern) || throw(ArgumentError("invalid role pattern"))
        send_role_group(request,pattern)
    end
    if restricted
        for origins in fixed
            issorted(origins) || throw(ArgumentError("unsorted role domain"))
            send_role_group(request,origins)
        end
    end
    reply=action_exchange(worker,request,restricted ? "restrict" : "rebind")
    at=1
    palette=zeros(Int,256)
    for v in frame
        palette[1+Int(v)]+=1
    end
    for (idx,pattern) in pairs(patterns)
        mode=0
        visited=0
        if restricted
            at+1<=length(reply) || error("truncated role scope")
            mode,visited=reply[at:at+1]
            at+=2
        end
        at+3<=length(reply) || error("truncated binding result")
        anchor,seeds,checked,n=reply[at:at+3]
        at+=4
        1<=anchor<=length(pattern) && 0<=n<=seeds &&
            seeds==palette[1+pattern[anchor][3]]==minimum(t->palette[1+t[3]],pattern) &&
            0<=checked<=seeds*(length(pattern)-1)+(restricted ? length(fixed[idx])*length(pattern) : 0) || error("invalid visibility restriction")
        origins=read_points(reply,at,n)
        at+=2n
        all(o->role_matches(frame,pattern,o),origins) || error("member correspondence not preserved")
        if restricted
            bound=filter(x->role_matches(frame,pattern,x),fixed[idx])
            if !isempty(bound)
                mode==1 && visited==0 && origins==bound || error("lost fixed role")
            else
                mode==0 && n<=2 && n<=visited<=seeds && (visited==seeds || n==2) ||
                    error("unproved role ambiguity")
            end
        end
        push!(result,(;origins,anchor,seeds,checked,visited=restricted ? visited : seeds))
    end
    at==length(reply)+1 || error("trailing role bindings")
    result
end

function verify_offset(word,sites,point)
    isempty(word) && return false
    distance=sum(abs,first(word))
    seen=0
    for site in sites
        offset=point .- site
        cost=sum(abs,offset)
        cost<distance && return false
        if cost==distance
            insorted(offset,word) || return false
            seen+=1
        end
    end
    seen==length(word)
end

# Queries have explicit geometry IDs and commands *already expressed*
# in the geometry's frame. Negative relative coordinates are legitimate.
function role_offsets(worker,geometry,queries)
    isempty(queries) && return OffsetWord[]
    all(q->1<=q[1]<=length(geometry) && (q[2]==6 || 1<=q[2]<=5 && q[3:4]==(-1,-1)),queries) ||
        throw(ArgumentError("not an ordinary command"))
    if all(q->q[2]!=6,queries)
        return [Address[] for _ in queries]
    end
    request=IOBuffer()
    println(request,"13 ",length(queries))
    println(request,length(geometry))
    for sites in geometry
        send_role_group(request,sites)
    end
    println(request,join(Iterators.flatten(queries),' '))
    reply=action_exchange(worker,request,"offsets")
    result,at=checked_role_words(reply,1,geometry,queries)
    at==length(reply)+1 || error("trailing member reading")
    result
end

function checked_role_words(reply,at,geometry,queries)
    result=OffsetWord[]
    for (i,a,x,y) in queries
        at<=length(reply) || error("missing member readout")
        n=reply[at]
        word=read_points(reply,at+1,n)
        at+=1+2n
        (a==6 ? verify_offset(word,geometry[i],(x,y)) : isempty(word)) ||
            error("lost tied nearest relation")
        push!(result,word)
    end
    result,at
end

function inverse_offsets(worker,sites,words)
    result=NamedTuple[]
    isempty(words) && return result
    request=IOBuffer()
    println(request,"14 ",length(words))
    send_role_group(request,sites)
    for word in words
        !isempty(word) && issorted(word) && allequal(sum(abs,p) for p in word) ||
            throw(ArgumentError("malformed tied relation"))
        send_role_group(request,word)
    end
    reply=action_exchange(worker,request,"inverse")
    at=1
    visible=Set(sites)
    for word in words
        at+1<=length(reply) || error("missing inverse image")
        n,probes=reply[at:at+1]
        0<=probes<=length(sites) && 0<=n<=length(sites) || error("invalid inverse count")
        points=read_points(reply,at+2,n)
        at+=2+2n
        if direct_member_offset(word)
            Set(points)==visible || error("incomplete direct role")
        else
            all(p->verify_offset(word,sites,p),points) || error("invalid inverse image")
        end
        push!(result,(;points,probes))
    end
    at==length(reply)+1 || error("trailing inverse image")
    result
end
direct_member_offset(word)=length(word)==1 && first(word)==(0,0)
