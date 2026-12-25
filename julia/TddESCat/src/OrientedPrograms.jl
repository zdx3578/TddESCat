# The object can change its visible area and internal orientation between
# poses. Preserve both readings, not a single rigidly transformed template.
const PoseAxis=Tuple{Int,Int}
struct PoseExample
    source::RebindBody
    dest::RebindBody
    bg::UInt8
    dir::PoseAxis
    ref::Int
end
function orientation_example(row,index,clock)
    before,after=row.original,row.result
    count=0
    for i in eachindex(before)
        before[i]!=after[i] && !(i in clock) && (count+=1)
    end
    count==0 && return :idle
    count>2 || return nothing
    function candidate(a,b)
        choice=nothing
        for t in rebind_bodies(a)
            t.mixed || continue
            any(z->b[t.row+z[2]+1,t.column+z[1]+1]!=z[3],t.form) || continue
            isnothing(choice) || return nothing
            choice=t
        end
        choice
    end
    a=candidate(before,after)
    isnothing(a) && return nothing
    b=candidate(after,before)
    isnothing(b) && return nothing
    a.primary==b.primary && length(a.form)!=length(b.form) || return nothing
    dx=2*(b.column-a.column)+b.width-a.width
    dy=2*(b.row-a.row)+b.height-a.height
    abs(dx)!=abs(dy) || return nothing
    dir=abs(dx)>abs(dy) ? (sign(dx),0) : (0,sign(dy))
    colors=sort!(unique([v for (x,y,v) in a.form]))
    colors==sort!(unique([v for (x,y,v) in b.form])) || return nothing
    bg=nothing
    for t in (a,b)
        for (x,y,v) in t.form
            i,j=x+t.column+1,y+t.row+1
            p=t===a ? after[j,i] : before[j,i]
            (p==v || p in colors) && continue
            isnothing(bg) && (bg=p)
            p==bg || return nothing
        end
    end
    isnothing(bg) && return nothing
    image=copy(before)
    for (x,y,v) in a.form
        image[a.row+1+y,a.column+1+x]=bg
    end
    for (x,y,v) in b.form
        image[b.row+1+y,b.column+1+x]=v
    end
    all(i->i in clock || after[i]==image[i],eachindex(before)) || return nothing
    PoseExample(a,b,bg,dir,index)
end

function orient_point(x,y,m)
    a,b,c=m
    c ? (a*y,b*x) : (a*x,b*y)
end

const POSE_MAPS=Tuple((a,b,s) for a in (1,-1) for b in (1,-1) for s in (false,true))
function matches_pose(old,site,m)
    lo,top=orient_point(old.width-1,old.height-1,m)
    abs(lo)+1==site.width && abs(top)+1==site.height || return false
    points=RebindCell[]
    for (x,y,v) in old.form
        i,j=orient_point(x,y,m)
        push!(points,(i-min(0,lo),j-min(0,top),v))
    end
    sort!(points)==site.form
end

function orientation_step(old,new,site,m,bg,frame,equalize)
    length(site.form)==length(old.form) || return nothing
    lo,top=orient_point(old.width-1,old.height-1,m)
    abs(lo)+1==site.width && abs(top)+1==site.height || return nothing
    ox=site.column-min(0,lo)
    oy=site.row-min(0,top)
    h,w=size(frame)
    pairs=Tuple{Int,Int}[]
    for (x,y,v) in old.form
        i,j=orient_point(x,y,m)
        push!(pairs,(frame[oy+j+1,ox+i+1],v))
    end
    shared=equalize(pairs)
    length(shared)==length(pairs) || error("incomplete pose equalizer")
    all(shared) || return nothing
    result=copy(frame)
    for (x,y,v) in site.form
        result[site.row+1+y,site.column+1+x]=bg
    end
    for (x,y,v) in new.form
        i,j=orient_point(x+new.column-old.column,y+new.row-old.row,m)
        (0<=ox+i<w && 0<=oy+j<h && result[oy+j+1,ox+i+1]==bg) || return nothing
        result[oy+j+1,ox+i+1]=v
    end
    result
end

mutable struct OrientationBank
    rows::Vector{Union{Symbol,PoseExample,Nothing}}
    moving::Vector{Int}
    mask::BitSet
end
OrientationBank()=OrientationBank(Union{Symbol,PoseExample,Nothing}[],Int[],BitSet())
function orientation_effect(bank,hist,frame,c,values,base;equalize=local_equalizer)
    first(c) in 1:5 && !isempty(hist) && !isempty(values) || return base,nothing
    mask=BitSet(i for (i,v) in values if v>=0)
    isempty(mask) && return base,nothing
    if mask!=bank.mask || length(bank.rows)>length(hist)
        empty!(bank.rows)
        empty!(bank.moving)
        bank.mask=mask
    end
    for k in length(bank.rows)+1:length(hist)
        r=hist[k]
        z=r.command[1]!=6 ? orientation_example(r,k,mask) : nothing
        push!(bank.rows,z)
        z isa PoseExample && push!(bank.moving,k)
    end
    isempty(bank.moving) && return base,nothing
    direct=source=nothing
    for (k,r) in pairs(hist)
        r.command==c || continue
        b=bank.rows[k]
        b===:idle && continue
        isnothing(b) && return base,nothing
        !isnothing(direct) && direct!=b.dir && return base,nothing
        direct=b.dir
        source=r.event
    end
    isnothing(direct) && return base,nothing
    z=bank.rows[first(bank.moving)]
    sites=[a for a in rebind_bodies(frame) if a.mixed && a.primary==z.source.primary && length(a.form) in (length(z.source.form),length(z.dest.form))]
    length(sites)==1 || return base,nothing
    site=only(sites)
    result=reading=nothing
    same_pose(a,b)=a.column==b.column && a.row==b.row && a.form==b.form
    visited=Tuple{RebindBody,RebindBody,UInt8}[]
    support=String[]
    # Check both orientations of a witnessed correspondence. A reverse
    # reading still needs a legal command with an observed direction.
    for k in bank.moving
        t=bank.rows[k]
        # Distinct form vectors are equal by content only after the
        # endpoints and both internal colour assignments agree.
        key=(t.source,t.dest,t.bg)
        any(p->p[3]==t.bg && same_pose(p[1],t.source) && same_pose(p[2],t.dest),visited) && continue
        push!(visited,key)
        push!(support,hist[k].event)
        for (a,b,step) in ((t.source,t.dest,t.dir),(t.dest,t.source,(-t.dir[1],-t.dir[2])))
            length(site.form)==length(a.form) || continue
            for m in POSE_MAPS
                orient_point(step...,m)==direct || continue
                g=orientation_step(a,b,site,m,t.bg,frame,equalize)
                isnothing(g) && continue
                !isnothing(result) && result!=g && return base,nothing
                result=g
                reading=(;event=hist[k].event,inverse=a===t.dest,transform=m,background=t.bg,
                    offset=(b.column-a.column,b.row-a.row),input=a.form,output=b.form)
            end
        end
    end
    if isnothing(result)
        # A compatible shape is necessary to infer a stationary endpoint.
        any(p->any(a->length(a.form)==length(site.form) && any(m->matches_pose(a,site,m),POSE_MAPS),
                   (p[1],p[2])),visited) || return base,nothing
        # Do not force a hold over an observed successful transition at
        # this very same pose when the new substrate does not fit.
        any(k->hist[k].command==c && same_pose(bank.rows[k].source,site),bank.moving) && return base,nothing
    end
    proof=(;direction=direct,source,support,reading,origin=(site.column,site.row),
            extent=(site.width,site.height),mode=isnothing(result) ? :held : :step)
    isnothing(result) ? (Edit[],proof) : (edits(frame,result),proof)
end
