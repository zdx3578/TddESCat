# A proposed contact is a question for the predictor, never evidence that
# the contact will work. Only already observed command effects supply anchors.
const ContactAxes = NTuple{4,Int}[
    flip ? (0,a,b,0) : (a,0,0,b)
    for flip in (false,true) for a in (1,-1) for b in (1,-1)]
contact_rotate((a,b,c,d),(x,y))=(a*x+b*y,c*x+d*y)
contact_inside(frame,p)=checkbounds(Bool,frame,p[2]+1,p[1]+1)
contact_key(p)=(p[2],p[1])

function contact_groups(edits)
    bycolor=Dict{NTuple{2,Int},Vector{Pixel}}()
    for (p,pair) in edits
        push!(get!(Vector{Pixel},bycolor,pair),p)
    end
    bycolor
end

function contact_witness(frame,example,edits,goal,tag,offset,renaming)
    old=example.frame
    p=example.change.command[2:3]
    a,b,c,d=axis=ContactAxes[tag]
    q=contact_rotate(axis,p).+offset
    u=A.pixel(old,p)
    v=A.pixel(frame,q)
    !renaming && u!=v && return nothing
    for delta in Direction8
        i=p.+delta
        contact_inside(old,i) || continue
        j=q.+contact_rotate(axis,delta)
        contact_inside(frame,j) && (A.pixel(old,i)==u)==(A.pixel(frame,j)==v) || return nothing
    end
    # The same injective pigment map must explain the trigger and every
    # required input AND output. Its domain never includes a future reading.
    f=Dict(u=>v)
    g=Dict(v=>u)
    for (site,pair) in goal
        i=contact_rotate((a,c,b,d),site.-offset)
        haskey(edits,i) || return nothing
        for (x,y) in zip(edits[i],pair)
            (renaming || x==y) && get!(f,x,y)==y && get!(g,y,x)==x || return nothing
        end
    end
    palette=sort!([(x,y) for (x,y) in f if x!=y])
    (;source=example.change.event,basis=tag-1,offset,palette)
end

function contact_transports!(add,frame,example,goal,groups,excluded,budget)
    edits=Dict(e[1:2]=>e[3:4] for e in example.change.endpoint)
    length(edits)>=length(goal) || return true
    origin=example.change.command[2:3]
    rename=haskey(edits,origin)
    table=contact_groups(edits)
    size_at(k)=length(get(table,k,()))
    if !rename && any(size_at(k)<length(g) for (k,g) in groups)
        return true
    end
    key=argmin(k->(rename ? -length(groups[k]) : size_at(k),k),keys(groups))
    target=argmin(contact_key,groups[key])
    for pair in sort!(collect(keys(table)))
        (rename ? length(table[pair])>=length(groups[key]) : key==pair) || continue
        for p in sort!(table[pair];by=contact_key), (tag,axis) in pairs(ContactAxes)
            budget[]==0 && return false
            budget[]-=1
            offset=target.-contact_rotate(axis,p)
            q=contact_rotate(axis,origin).+offset
            cmd=(6,q...)
            contact_inside(frame,q) && cmd ∉ excluded || continue
            proof=contact_witness(frame,example,edits,goal,tag,offset,rename)
            isnothing(proof) || add(cmd,proof)
        end
    end
    true
end

function contact_points(history,frame,menu,target,excluded;work=1<<18)
    goal=Dict(e[1:2]=>e[3:4] for e in target)
    groups=contact_groups(goal)
    points=Dict{Command,NamedTuple}()
    bucket(c)=get!(() -> (;command=c,direct=String[],aligned=NamedTuple[]),points,c)
    add(c,r)=push!(bucket(c).aligned,r)
    agenda=sort(menu)
    budget=Ref(work)
    for row in history.events
        (;command,endpoint,event)=row.change
        first(command)==6 && !isempty(endpoint) && sort(row.menu)==agenda || continue
        p=command[2:3]
        if command ∉ excluded && A.pixel(frame,p)==A.pixel(row.frame,p)
            push!(bucket(command).direct,event)
        end
        contact_transports!(add,frame,row,goal,groups,excluded,budget) ||
            return (;complete=false,anchors=work,rows=NamedTuple[])
    end
    (;complete=true,anchors=work-budget[],rows=sort!(collect(values(points));by=r->r.command))
end

function contact_nearest(examples,frame,target)
    distances=BitSet[]
    eligible=A.EvidenceRow[]
    for row in examples
        p=row.change.command[2:3]
        A.pixel(row.frame,p)==A.pixel(frame,p) || continue
        all(e->A.pixel(row.frame,e[1:2])==e[3],target) || continue
        dist=BitSet(i for i in eachindex(frame) if row.frame[i]!=frame[i])
        any(d->length(d)<length(dist) && issubset(d,dist),distances) && continue
        removed=findall(d->length(dist)<length(d) && issubset(dist,d),distances)
        deleteat!(distances,removed)
        deleteat!(eligible,removed)
        push!(eligible,row)
        push!(distances,dist)
    end
    missed=String[]
    for e in eligible
        net=Dict(a[1:2]=>a[4] for a in e.change.endpoint)
        all(t->get(net,t[1:2],t[3])==t[4],target) || push!(missed,e.change.event)
    end
    (;nearest=[e.change.event for e in eligible],counterexamples=missed)
end

# Eliminate unbalanced source and image classes together, as in CommonActions.
# A single extension numbers the pullback only. Each result below is required
# to agree over *every* donor with the same sequence of earlier readings.
function contact_diagram(rows,frame,target)
    scope=Set{Pixel}(e[1:2] for row in rows for e in row.change.endpoint)
    all(e->e[1:2] in scope,target) || return nothing
    sites=sort!(collect(scope);by=contact_key)
    input=ones(Int,length(sites))
    output=copy(input)
    for row in rows
        written=Dict(e[1:2]=>e[4] for e in row.change.endpoint)
        prior=[A.pixel(row.frame,p) for p in sites]
        later=[get(written,p,a) for (p,a) in zip(sites,prior)]
        A.refine_signatures!(input,output,prior,later)
    end
    keep=A.balanced_support(input,output)
    isempty(keep) && return nothing
    domain=sites[keep]
    n=length(domain)
    move=zeros(Int,n)
    left=zeros(Int,n)
    right=zeros(Int,n)
    values=Dict{Pixel,Int}()
    disputed=Int[]
    for (i,block) in pairs(A.signature_blocks(input[keep],output[keep]))
        left[block.sources].=i
        right[block.targets].=i
        move[block.sources]=block.targets
        value=A.pixel(frame,domain[first(block.sources)])
        if !all(j->A.pixel(frame,domain[j])==value,block.sources)
            push!(disputed,i)
            continue
        end
        for j in block.targets
            values[domain[j]]=value
        end
    end
    all(e->get(values,e[1:2],nothing)==e[4],target) || return nothing
    (;values,domain,move,left,right,disputed)
end

function contact_origin(rows,frame,target,prediction,binding_proof,work)
    length(rows)>=2 || return (;status=:unsampled)
    diagram=contact_diagram(rows,frame,target)
    isnothing(diagram) && return (;status=:incomplete)
    (;values,domain,move,left,right,disputed)=diagram
    # A relabelled projection is never allowed to erase an issued hold or
    # to overwrite an explicit reading, even outside the requested relation.
    if prediction.hold || any(e->get(values,e[1:2],e[4])!=e[4],
                               Iterators.flatten((prediction.edits,prediction.held)))
        return (;status=:incompatible)
    end
    isnothing(binding_proof) && return (;status=:no_proof)
    length(domain)^2<=work[] || return (;status=:proof_budget)
    work[]-=length(domain)^2
    answer=binding_proof(copy(move),copy(left),copy(right))
    A.binding_commutes(answer,(;left,right)) || return (;status=:proof_conflict)
    for e in Iterators.flatten((prediction.edits,prediction.held))
        values[e[1:2]]=e[4]
    end
    edits=A.Edit[]
    held=A.Edit[]
    for p in sort!(collect(keys(values)))
        a=A.pixel(frame,p)
        b=values[p]
        push!(a==b ? held : edits,(p...,a,b))
    end
    sources=[r.change.event for r in rows]
    proof=(;sources,domain,move,left,right,disputed,edges=length(answer.left))
    reads=sort!(unique!(vcat(prediction.reads,sources,[r.change.before for r in rows])))
    (;status=:verified,proof,forecast=A.ControlReading(prediction.command,edits,held,false,reads))
end
