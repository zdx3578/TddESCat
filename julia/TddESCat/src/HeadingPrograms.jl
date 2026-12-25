# A displacement may set the internal colours independently of its input pose.
struct HeadingRecord
    event::String
    command::Command
    bg::UInt8
    src::RebindPoint
    dst::RebindPoint
    input::Vector{RebindCell}
    output::Vector{RebindCell}
    passage::Vector{RebindCell}
end

function heading_passage(f,a,b,form)
    w=maximum(first,form)+1
    h=maximum(z->z[2],form)+1
    dx,dy=b.-a
    xs=dx==0 ? (0:w-1) : (min(0,dx)+w:max(0,dx)-1)
    ys=dy==0 ? (0:h-1) : (min(0,dy)+h:max(0,dy)-1)
    RebindCell[(i,j,f[a[2]+j+1,a[1]+i+1]) for i in xs for j in ys]
end

function heading_record(r,mask)
    f,g=r.original,r.result
    first(r.command) in 1:5 || return nothing
    h=size(f,1)
    sites=Int[]
    firstold=firstnew=-1
    for i in eachindex(f)
        (f[i]==g[i] || i in mask) && continue
        if isempty(sites)
            firstold,firstnew=f[i],g[i]
        else
            if firstold!=f[i] && firstold!=g[i]; firstold=-1; end
            if firstnew!=f[i] && firstnew!=g[i]; firstnew=-1; end
            max(firstold,firstnew)<0 && return nothing
        end
        push!(sites,i)
    end
    (firstold<0)!=(firstnew<0) || return nothing
    bg=UInt8(max(firstold,firstnew))
    src=RebindCell[]
    dst=RebindCell[]
    for i in sites
        x,y=divrem(i-1,h)
        f[i]==bg ? push!(dst,(x,y,g[i])) : push!(src,(x,y,f[i]))
    end
    length(src)==length(dst)>1 || return nothing
    origin(t)=(minimum(first,t),minimum(z->z[2],t))
    a,b=origin(src),origin(dst)
    (a[1]==b[1])!=(a[2]==b[2]) || return nothing
    normalize(t,p)=[(x-p[1],y-p[2],v) for (x,y,v) in t]
    start=normalize(src,a)
    stop=normalize(dst,b)
    all(t->first(t)[1:2]==last(t)[1:2],zip(start,stop)) || return nothing
    palette(t)=sort(last.(t))
    palette(start)==palette(stop) && length(unique(last.(start)))>1 || return nothing
    HeadingRecord(r.event,r.command,bg,a,b,start,stop,heading_passage(f,a,b,start))
end

mutable struct HeadingMemory
    mask::BitSet
    through::Int
    records::Vector{HeadingRecord}
end
HeadingMemory()=HeadingMemory(BitSet(),0,HeadingRecord[])

function heading_effect(memory,hist,f,c,values,base;equalize=local_equalizer,section=nothing,bank=nothing)
    first(c) in 1:5 && !isempty(values) || return base,nothing
    mask=BitSet(i for (i,v) in values if v>=0)
    isempty(mask) && return base,nothing
    if !isempty(hist)
        size(first(hist).original)==size(f)==size(last(hist).result) || return base,nothing
    end
    if memory.mask!=mask || memory.through>length(hist)
        memory.mask=mask
        memory.through=0
        empty!(memory.records)
    end
    for k in memory.through+1:length(hist)
        t=heading_record(hist[k],mask)
        !isnothing(t) && push!(memory.records,t)
    end
    memory.through=length(hist)
    isempty(memory.records) && return base,nothing
    # Try the largest still-readable form first, including previously seen
    # partial views. A new reading of the independent phase resets the index.
    groups=Dict{Tuple{Int,UInt8},HeadingRecord}()
    for t in memory.records
        t.command==c && (groups[(length(t.input),t.bg)]=t)
    end
    isempty(groups) && return base,nothing
    counts=zeros(Int,256)
    for v in f; counts[Int(v)+1]+=1; end
    for k in sort!(collect(keys(groups));rev=true)
        t=groups[k]
        body,proof=heading_match(t,memory,hist,f,c,counts,base,section,equalize,bank)
        isnothing(proof) || return body,proof
    end
    base,nothing
end

function heading_match(t,memory,hist,f,c,counts,base,section,equalize,bank)
    step=t.dst.-t.src
    width=maximum(first,t.input)+1
    height=maximum(z->z[2],t.input)+1
    h,w=size(f)
    forms=Vector{RebindCell}[]
    support=String[]
    paths=Vector{RebindCell}[]
    for r in memory.records
        r.bg==t.bg && length(r.input)==length(t.input) || continue
        all(z->z[1][1:2]==z[2][1:2],zip(r.input,t.input)) || continue
        if r.command==c
            (r.dst.-r.src==step && r.output==t.output) || return base,nothing
            r.passage in paths || push!(paths,r.passage)
        end
        push!(support,r.event)
        r.input in forms || push!(forms,r.input)
        r.output in forms || push!(forms,r.output)
    end
    if length(forms)==1
        parent=findlast(r->r.command==c && r.bg==t.bg && length(r.input)>length(t.input) &&
            r.dst.-r.src==step && issubset(t.output,r.output),memory.records)
        isnothing(parent) && return base,nothing
        push!(support,memory.records[parent].event)
    end
    palette=sort(last.(t.input))
    all(q->sort(last.(q))==palette,forms) || return base,nothing
    # Check a rare shared member first. Filter exact relative forms on that anchor.
    key=argmin(z->counts[Int(z[3])+1],t.input)
    found=nothing
    for form in forms
        anchor=first(z for z in form if z[3]==key[3])
        for i in eachindex(f)
            f[i]==key[3] || continue
            x,y=divrem(i-1,h).-anchor[1:2]
            0<=x<=w-width && 0<=y<=h-height || continue
            all(z->f[y+z[2]+1,x+z[1]+1]==z[3],form) || continue
            isnothing(found) || return base,nothing
            found=(form,x,y)
        end
    end
    isnothing(found) && return base,nothing
    form,x,y=found
    u,v=(x,y).+step
    pairs=Tuple{Int,Int}[(f[y+j+1,x+i+1],z) for (i,j,z) in form]
    answers=equalize(pairs)
    length(answers)==length(pairs) || error("incomplete heading equalizer")
    all(answers) || return base,nothing
    allowed=0<=u<=w-width && 0<=v<=h-height && all(z->f[v+z[2]+1,u+z[1]+1]==t.bg,t.output)
    passage=allowed ? heading_passage(f,(x,y),(u,v),form) : RebindCell[]
    if allowed && !isempty(passage)
        mask=equalize(Tuple{Int,Int}[(a[3],b[3]) for path in paths for (a,b) in zip(passage,path)])
        n=length(passage)
        length(mask)==n*length(paths) || error("incomplete passage equalizer")
        allowed=any(k->all(@view mask[k-n+1:k]),n:n:length(mask))
    end
    if !isnothing(section) && section.mode in (:retained,:unresolved)
        return base,nothing
    end
    proof=(;source=t.event,support,mode=allowed ? :step : :held,origin=(x,y),step,form,
        output=t.output,background=t.bg,passage,paths)
    if !isnothing(section) && !isnothing(bank) && section.mode==:bound && section.axis==(step[1]!=0 ? 1 : 2)
        result=heading_crossing(bank,hist,f,section,proof,equalize)
        isnothing(result) || return result
    end
    # An action fixes the pose on its own rail; discard an incomplete
    # transfer to a different site along that rail. Consider wider
    # exterior motion only when enough cells support a separate program.
    rail=step[1]!=0 ? (e->y<=e[2]<y+height) : (e->x<=e[1]<x+width)
    body=Edit[e for e in base if !rail(e)]
    if length(base)>2length(form) && (isnothing(section) || section.mode!=:waiting)
        crossed=count(e->rail(e),base)
        crossed>2length(form) && return base,nothing
    end
    if !isnothing(section) && section.mode==:waiting && length(base)<length(f)÷5
        empty!(body)
    end
    if !isempty(body)
        sizepose=length(form)
        if length(body)<sizepose
            empty!(body)
        else
            total=0
            best=0
            for r in hist
                r.changed>2sizepose+1 || continue
                hit=0
                for (i,j,a,b) in body
                    hit+=r.original[j+1,i+1]==a && r.result[j+1,i+1]==b
                end
                if hit>best
                    total=r.changed-1-2sizepose
                    best=hit
                end
            end
            2length(body)<total && empty!(body)
        end
    end
    if allowed
        for (i,j,z) in form
            push!(body,(x+i,y+j,z,t.bg))
        end
        for (i,j,z) in t.output
            push!(body,(u+i,v+j,t.bg,z))
        end
    end
    body,proof
end

# Translate each witnessed cross-section into coordinates of the advancing front.
function heading_crossing(bank,hist,f,section,proof,equalize)
    (;axis,value,source,offset)=section
    (;origin,step,form,output,background,mode)=proof
    crossings=bank.crossings[(axis,value)]
    idx=findfirst(s->hist[s.sample].event==source,crossings)
    isnothing(idx) && return nothing
    chosen=crossings[idx]
    anchor=chosen.leading+offset
    h=size(f,1)
    limit=size(f,axis)
    width=size(f,3-axis)
    key(a,b)=axis==1 ? (b-1)*h+a : (a-1)*h+b
    raw=copy(f)
    if mode==:step
        dest=origin.+step
        for (i,j,z) in form; raw[origin[2]+j+1,origin[1]+i+1]=background; end
        for (i,j,z) in output; raw[dest[2]+j+1,dest[1]+i+1]=z; end
    end
    before=minimum(s->s.lo-s.leading,crossings)
    after=chosen.hi-chosen.leading
    1<=anchor+before<=anchor+after<=limit || return nothing
    lane=origin[axis==1 ? 2 : 1]+1
    span=maximum(z->z[axis==1 ? 2 : 1],form)
    inlane(y)=lane<=y<=lane+span
    binds=String[]
    lines=Int[]
    diffs=Tuple{Int,Int}[]
    restore=Int[]
    moved=Int[]
    for d in before:after
        target=anchor+d
        best=nothing
        cost=typemax(Int)
        for s in crossings
            s.lo<=s.leading+d<=s.hi || continue
            r=hist[s.sample]
            line=s.leading+d
            score=count(b->r.original[key(line,b)]!=raw[key(target,b)],1:width)
            inlane(target) && inlane(line) && (score+=width+1)
            if score<cost
                cost=score
                best=(r,line)
            end
        end
        isnothing(best) && return nothing
        r,line=best
        push!(binds,r.event)
        push!(lines,line-1)
        for b in 1:width
            pos=key(target,b)
            old=key(line,b)
            a,z=r.original[old],r.result[old]
            if d<0 && raw[pos]!=a && a==background
                push!(moved,pos)
                push!(restore,raw[pos])
                push!(diffs,(Int(a),Int(z)))
            end
            raw[pos]=z
        end
    end
    # Retain the provisional underlying value only where the historical
    # front preserved the substrate. Test each distinct value pair once.
    kept=RebindPoint[]
    if !isempty(diffs)
        classes=unique(diffs)
        accepted=equalize(classes)
        length(accepted)==length(classes) || error("incomplete transparency equalizer")
        transparent=Set(classes[accepted])
        for (i,k) in enumerate(moved)
            diffs[i] in transparent || continue
            raw[k]=restore[i]
            push!(kept,divrem(k-1,h))
        end
    end
    front=(;binds,lines,before,after,anchor=anchor-1,kept)
    edits(f,raw),merge(proof,(;front))
end
