# A transported support may select contents without transporting them.
# Rebind the reading to the support's new origin. Learn content changes
# separately from the movement of that origin.
struct IndexedPatchCase
    event::String
    command::Command
    source::RebindPoint
    target::RebindPoint
    before::Vector{UInt8}
    after::Vector{UInt8}
    outside::Vector{Int}
end
struct IndexedPatch
    size::RebindPoint
    marker::UInt8
    ground::UInt8
    mask::Vector{RebindPoint}
    field::Vector{RebindPoint}
    history::Vector{IndexedPatchCase}
end

function patch_origin(image,marker)
    h=size(image,1)
    points=RebindPoint[]
    for i in eachindex(image)
        image[i]==marker && push!(points,(div(i-1,h),rem(i-1,h)))
    end
    isempty(points) && return nothing
    origin=(minimum(first,points),minimum(last,points))
    (;origin,mask=RebindPoint[p.-origin for p in points])
end

function patch_find(record)
    before,after=record.before,record.after
    sizes=zeros(Int,256)
    changed=Dict{Tuple{UInt8,UInt8},Int}()
    for i in eachindex(before)
        a,b=before[i],after[i]
        sizes[Int(a)+1]+=1
        a==b && continue
        changed[(a,b)]=get(changed,(a,b),0)+1
    end
    candidate=nothing
    for ((a,b),n) in changed
        n>1 && sizes[Int(a)+1]==n && get(changed,(b,a),0)==n || continue
        old=patch_origin(before,a)
        new=patch_origin(after,a)
        isnothing(new) && continue
        old.mask==new.mask || continue
        w,h=maximum(first,old.mask),maximum(last,old.mask)
        support=Set(old.mask)
        field=RebindPoint[(x,y) for x in 0:w for y in 0:h if !((x,y) in support)]
        isempty(field) && continue
        isnothing(candidate) || return nothing
        candidate=IndexedPatch(size(before),a,b,old.mask,field,IndexedPatchCase[])
    end
    candidate
end

patch_read(frame,origin,field)=UInt8[frame[origin[2]+y+1,origin[1]+x+1] for (x,y) in field]

function patch_case!(patch,record)
    before,after=record.before,record.after
    size(before)==size(after)==patch.size || return false
    new=patch_origin(after,patch.marker)
    (isnothing(new) || new.mask!=patch.mask) && return false
    target=new.origin
    # No persistent pose. Both origins must be read independently,
    # including in the first example after a break.
    old=patch_origin(before,patch.marker)
    (isnothing(old) || old.mask!=patch.mask) && return false
    source=old.origin
    src=patch_read(before,source,patch.field)
    dst=patch_read(after,target,patch.field)
    h=size(after,1)
    covered=BitSet()
    if source!=target
        for p in patch.mask
            x,y=source.+p
            u,v=target.+p
            after[y+1,x+1]==before[v+1,u+1]==patch.ground || return false
            push!(covered,x*h+y+1,u*h+v+1)
        end
    else
        for (x,y) in patch.field
            push!(covered,(source[1]+x)*h+source[2]+y+1)
        end
    end
    outside=Int[i for i in eachindex(before) if before[i]!=after[i] && !(i in covered)]
    # Require the residual to be spatially separate from the local action.
    outside_set=Set(outside)
    any(i->i+h in outside_set || (rem(i,h)!=0 && i+1 in outside_set),outside) && return false
    push!(patch.history,IndexedPatchCase(record.event,record.command,source,target,src,dst,outside))
    true
end

function patch_remember!(mem,record)
    patch=mem.patch
    if !isnothing(patch)
        patch_case!(patch,record) && return
        mem.patch=nothing
    end
    record.command[1]==6 && return
    candidate=patch_find(record)
    isnothing(candidate) && return
    # Recover earlier readings only from the current contiguous segment.
    i=length(mem.records)
    while i>1 && mem.records[i].continuous
        i-=1
    end
    for k in i:length(mem.records)
        if !patch_case!(candidate,mem.records[k])
            empty!(candidate.history)
            k==length(mem.records) && return
        end
    end
    mem.patch=candidate
    nothing
end

function patch_cycle(moves,command,origin)
    # Infer the period from opposed observed strides. A command must have
    # demonstrated both an ordinary step and a wrap in the same order.
    axis=findfirst(i->all(r->r.source[3-i]==r.target[3-i] && r.source[i]!=r.target[i],moves),1:2)
    isnothing(axis) && return nothing
    lengths=unique!(sort!(Int[abs(r.target[axis]-r.source[axis]) for r in moves]))
    length(lengths)==2 || return nothing
    step,span=lengths
    span%step==0 || return nothing
    lo=minimum(r->min(r.source[axis],r.target[axis]),moves)
    hi=maximum(r->max(r.source[axis],r.target[axis]),moves)
    hi-lo==span || return nothing
    phases=Dict{Command,Int}()
    signs=Dict{Command,Int}()
    wrapped=false
    for r in moves
        delta=r.target[axis]-r.source[axis]
        stride=mod(delta,span+step)
        get(phases,r.command,stride)==stride || return nothing
        phases[r.command]=stride
        get(signs,r.command,sign(delta))==sign(delta) || (wrapped=true)
        signs[r.command]=sign(delta)
    end
    wrapped && haskey(phases,command) || return nothing
    x=lo+mod(origin[axis]-lo+phases[command],span+step)
    Base.setindex(origin,x,axis)
end

# Restrict the change of basis to the variable subfield. Keep the
# original field indices, including any constant material outside it.
function patch_rotations(patch,edits)
    indices=Set{Int}()
    for r in edits, i in eachindex(r.before)
        r.before[i]==r.after[i] || push!(indices,i)
    end
    points=RebindPoint[patch.field[i] for i in indices]
    x0,x1=extrema(first,points)
    y0,y1=extrema(last,points)
    w,h=x1-x0,y1-y0
    positions=Dict(p=>i for (i,p) in pairs(patch.field))
    result=Vector{Int}[collect(eachindex(patch.field))]
    for quarter in 1:3
        isodd(quarter) && w!=h && continue
        perm=copy(first(result))
        valid=true
        for x in 0:w, y in 0:h
            u,v=quarter==1 ? (h-y,x) : quarter==2 ? (w-x,h-y) : (y,w-x)
            i=get(positions,(x+x0,y+y0),0)
            j=get(positions,(u+x0,v+y0),0)
            if (i==0)!=(j==0)
                valid=false
                break
            end
            j==0 || (perm[j]=i)
        end
        valid && push!(result,perm)
    end
    unique!(result)
end

# Accept an inverse only if both directions have been seen in the
# same binding. All previous shared inputs must agree on that reversal.
function patch_inverse(edits,command)
    forward=Dict{Tuple{RebindPoint,Vector{UInt8}},Vector{UInt8}}()
    backward=Dict{Tuple{RebindPoint,Vector{UInt8}},Vector{UInt8}}()
    for r in edits
        r.command==command || continue
        a,b=(r.source,r.before),(r.source,r.after)
        forward[a]=get(forward,a,r.after)==r.after ? r.after : UInt8[]
        backward[b]=get(backward,b,r.before)==r.before ? r.before : UInt8[]
    end
    witnessed=Set{Command}()
    refuted=Set{Command}()
    for row in edits
        row.command==command && continue
        left=get(forward,(row.source,row.after),nothing)
        right=get(backward,(row.source,row.before),nothing)
        isnothing(left) && isnothing(right) && continue
        if left==row.before && right==row.after
            push!(witnessed,row.command)
        else
            push!(refuted,row.command)
        end
    end
    setdiff!(witnessed,refuted)
end


function patch_rewrite(patch,edits,command,origin,current)
    inverse=patch_inverse(edits,command)
    states=Dict{RebindPoint,Set{Vector{UInt8}}}()
    edges=Dict{RebindPoint,Dict{Vector{UInt8},Vector{UInt8}}}()
    for r in patch.history
        push!(get!(Set{Vector{UInt8}},states,r.source),r.before)
        push!(get!(Set{Vector{UInt8}},states,r.target),r.after)
    end
    # A projected selector may land on an origin with no public field readings.
    # It cannot vote for any rewrite until a real transition binds it.
    haskey(states,origin) || return nothing
    for r in edits
        (r.command==command || r.command in inverse) || continue
        a,b=r.command==command ? (r.before,r.after) : (r.after,r.before)
        changes=get!(Dict{Vector{UInt8},Vector{UInt8}},edges,r.source)
        changes[a]=get(changes,a,b)==b ? b : UInt8[]
    end
    local_edges=get(edges,origin,Dict{Vector{UInt8},Vector{UInt8}}())
    if haskey(local_edges,current)
        direct=local_edges[current]
        return isempty(direct) ? nothing : direct
    end
    transformations=patch_rotations(patch,edits)
    best=(-1,-1)
    predictions=Set{Vector{UInt8}}()
    for (source,changes) in edges
        source==origin && continue
        for perm in transformations
            agree=0
            refused=false
            value=nothing
            for (left,right) in changes
                isempty(right) && continue
                input=left[perm]
                if input==current
                    value=right[perm]
                end
                if haskey(local_edges,input)
                    if local_edges[input]!=right[perm]
                        refused=true
                        break
                    end
                    agree+=1
                end
            end
            refused && continue
            common=count(q->q[perm] in states[origin],states[source])
            score=(agree,common)
            if score>best
                best=score
                empty!(predictions)
            end
            if score==best && !isnothing(value)
                push!(predictions,value)
            end
        end
    end
    length(predictions)==1 ? only(predictions) : nothing
end


function patch_predict!(taken,mem,frame,command,trace,held,requested,clock)
    patch=mem.patch
    (isnothing(patch) || command[1]==6) && return
    history=patch.history
    moves=filter(r->r.source!=r.target,history)
    edits=filter(r->r.source==r.target,history)
    isempty(moves) && return
    any(r->r.before!=r.after,edits) || return
    edit_actions=Set(r.command for r in edits)
    any(a->a.command in edit_actions,moves) && return
    reading=patch_origin(frame,patch.marker)
    (isnothing(reading) || reading.mask!=patch.mask) && return
    now=reading.origin
    rows=@view mem.records[end-length(history)+1:end]
    dst=Dict{RebindPoint,UInt8}()
    if any(r->r.command==command,moves)
        tested=filter(r->r.command==command && r.source==now,moves)
        if !isempty(tested)
            conflict=filter(r->r.target!=first(tested).target,tested)
            if !isempty(conflict)
                rebind_note!(trace,:indexed,:counterexample,rows;support=(first(tested),),conflict)
                return
            end
        end
        target=isempty(tested) ? patch_cycle(moves,command,now) : first(tested).target
        isnothing(target) && return
        for p in patch.mask
            x,y=now.+p
            u,v=target.+p
            checkbounds(Bool,frame,v+1,u+1) && frame[v+1,u+1]==patch.ground || return
            dst[(x,y)]=patch.ground
            dst[(u,v)]=patch.marker
        end
    else
        current=patch_read(frame,now,patch.field)
        tested=filter(r->r.source==now && r.command==command && r.before==current,edits)
        if !isempty(tested)
            conflict=filter(r->r.after!=first(tested).after,tested)
            if !isempty(conflict)
                rebind_note!(trace,:indexed,:counterexample,rows;support=(first(tested),),conflict)
                return
            end
        end
        content=patch_rewrite(patch,edits,command,now,current)
        if isnothing(content)
            rebind_note!(trace,:indexed,:unconfirmed,rows;support=history)
            return
        end
        for (p,v) in zip(patch.field,content)
            dst[now.+p]=v
        end
    end
    h=size(frame,1)
    outside=Int[i for row in history for i in row.outside]
    xs=Set(div(i-1,h) for i in outside)
    ys=Set(rem(i-1,h) for i in outside)
    horizontal=length(xs)>1 && length(ys)==1
    vertical=length(xs)==1 && length(ys)>1
    for (x,y,a,b) in requested
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==a || continue
        i=x*h+y+1
        (haskey(dst,(x,y)) || haskey(clock,i)) && continue
        ((!horizontal && x in xs) || (!vertical && y in ys)) && continue
        any(r->r.before[i]==r.after[i]==a,rows) && (dst[(x,y)]=a)
    end
    rebind_commit!(taken,dst,trace,:indexed,frame,rows;held,support=history)
end
