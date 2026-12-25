# Learn the local parameter of a contact, with history-bound foreground
# and exposed substrate. A separate clock supplies its own writes.
struct ContactSample
    row::EffectTrial
    src::NTuple{4,Int}
    dst::NTuple{4,Int}
    color::UInt8
end
mutable struct ContactIndex
    mask::BitSet
    entries::Vector{Union{Nothing,ContactSample}}
    examples::Vector{ContactSample}
end
ContactIndex()=ContactIndex(BitSet(),Union{Nothing,ContactSample}[],ContactSample[])

function contact_sample(row,mask)
    c=row.command; x,y=c[2:3]
    f,g=row.original,row.result
    h,w=size(f)
    checkbounds(Bool,g,y+1,x+1) || return nothing
    color=g[y+1,x+1]
    add=Int[]
    del=Int[]
    for i in eachindex(f)
        (i in mask || f[i]==g[i]) && continue
        if f[i]==color
            push!(del,i)
        elseif g[i]==color
            push!(add,i)
        end
    end
    length(add)==length(del)>0 || return nothing
    function component(frame,i)
        u,v=divrem(i-1,h)
        a=b=u
        j=k=v
        while a>0 && frame[v+1,a]==color; a-=1;end
        while b+1<w && frame[v+1,b+2]==color;b+=1;end
        while j>0 && frame[j,u+1]==color; j-=1;end
        while k+1<h && frame[k+2,u+1]==color;k+=1;end
        all(==(color),view(frame,j+1:k+1,a+1:b+1)) || return nothing
        (a,j,b-a+1,k-j+1)
    end
    src=component(f,first(del)); dst=component(g,first(add))
    (isnothing(src)||isnothing(dst)) && return nothing
    src[3:4]==dst[3:4] && prod(src[3:4])>1 || return nothing
    i,j,b,d=dst
    i<=x<i+b && j<=y<j+d || return nothing
    inside(k,t)=t[1]<cld(k,h)<=t[1]+b && t[2]<mod1(k,h)<=t[2]+d
    all(k->inside(k,dst),add) && all(k->inside(k,src),del) || return nothing
    ContactSample(row,src,dst,color)
end

function contact_effect(st,sweeps,frame,c,values,edits;equalize=local_equalizer)
    first(c)==6 || return edits,nothing
    checkbounds(Bool,frame,c[3]+1,c[2]+1) || return edits,nothing
    hist=sweeps.history
    length(hist)>=2 && !isempty(values) || return edits,nothing
    mask=BitSet(i for (i,v) in values if v>=0)
    isempty(mask) && return edits,nothing
    if mask!=st.mask || length(st.entries)>length(hist)
        empty!(st.entries)
        empty!(st.examples)
        st.mask=mask
    end
    for k in length(st.entries)+1:length(hist)
        row=hist[k]
        entry=first(row.command)==6 ? contact_sample(row,mask) : nothing
        push!(st.entries,entry)
        !isnothing(entry) && push!(st.examples,entry)
    end
    taken=st.examples
    length(taken)>=2 || return edits,nothing
    b,d=first(taken).src[3:4]
    ink=first(taken).color
    all(r->r.src[3:4]==(b,d) && r.color==ink,taken) || return edits,nothing
    length(unique(r.row.command for r in taken))>=2 || return edits,nothing
    h,w=size(frame)
    # Solve the two coordinates independently before combining. The
    # parameter may be clipped at either border.
    function offset(axis,extent,limit)
        lo,hi=0,extent-1
        for t in taken
            goal=t.dst[axis]
            distance=t.row.command[axis+1]-goal
            goal>0 && (hi=min(hi,distance))
            goal<limit-extent && (lo=max(lo,distance))
            hi<lo && return nothing
        end
        clamp((extent-1)÷2,lo,hi)
    end
    ox,oy=offset(1,b,w),offset(2,d,h)
    (isnothing(ox) || isnothing(oy)) && return edits,nothing
    srcs=unique(vcat([r.src[1:2] for r in taken],[r.dst[1:2] for r in taken]))
    # Restrict positions by one necessary member first. The equalizer
    # checks compatibility over the remaining shared input program.
    candidates=filter(p->frame[p[2]+1,p[1]+1]==ink,srcs)
    isempty(candidates) && return edits,nothing
    area=b*d
    pairs=Tuple{Int,Int}[(frame[y+v,x+u],ink) for (x,y) in candidates for u in 1:b for v in 1:d]
    shared=equalize(pairs)
    length(shared)==length(pairs) || error("incomplete contact equalizer")
    anchors=[p for (k,p) in enumerate(candidates) if all(view(shared,(k-1)*area+1:k*area))]
    length(anchors)==1 || return edits,nothing
    u,v=only(anchors); x,y=c[2:3]
    denied=x*h+y+1 in mask
    near=EffectTrial[]
    if !denied
        near=filter(t->t.command[1]==6 && max(abs(x-t.command[2]),abs(y-t.command[3]))<=max(b,d) &&
            t.original[y+1,x+1]==frame[y+1,x+1],hist)
        !isempty(near) && all(t->t.original==t.result,near) && (denied=true)
    end
    dis(a,b,k)=(a+ox-k[2])^2+(b+oy-k[3])^2
    maxpos=maximum(r->dis(r.src[1],r.src[2],r.row.command),taken)
    neg=typemax(Int)
    failure=nothing
    for (k,t) in enumerate(hist)
        (isnothing(st.entries[k]) && t.command[1]==6) || continue
        i,j=t.command[2:3]
        i*h+j+1 in mask && continue
        for (a,z) in srcs
            all(==(ink),view(t.original,z+1:z+d,a+1:a+b)) || continue
            sq=dis(a,z,t.command)
            if maxpos<sq<neg
                neg=sq
                failure=t.event
            end
            break
        end
    end
    # Tentative extrapolation: shrink the gap to the closest known
    # refusal by the support area. The farthest actual arrival takes
    # priority as soon as another positive example arrives.
    threshold=neg==typemax(Int) ? area*maxpos : min(area*maxpos,maxpos+cld(neg-maxpos,area))
    dist=dis(u,v,c)
    i,j=clamp(x-ox,0,w-b),clamp(y-oy,0,h-d)
    mode=denied ? :idle : dist>threshold ? :far : :placed
    proof=(;mode,src=(u,v),dst=(i,j),w=b,h=d,offset=(ox,oy),ink,threshold,maxpos,
            failure,negative=neg==typemax(Int) ? nothing : neg,
            sources=[r.row.event for r in taken],near=[r.event for r in near])
    mode==:idle && return Edit[],proof
    mode==:far && return Edit[],proof
    image=copy(frame)
    for (a,z,old,new) in edits
        old!=ink && new!=ink && (image[z+1,a+1]=new)
    end
    for a in u:u+b-1, z in v:v+d-1
        i<=a<i+b && j<=z<j+d && continue
        # Reading after a confirmed displacement tests whether a temporary
        # marker was removed by movement. Count neither pauses nor repeated
        # copies of the marker as additional displacement observations.
        restored=false
        for r in Iterators.reverse(taken)
            data=r.row.result[z+1,a+1]
            data==ink && continue
            image[z+1,a+1]=data
            restored=true
            break
        end
        restored && continue
        # A partially overlapping sequence can conceal a site in every
        # output even though its prior value was visible in the first input.
        for t in Iterators.reverse(hist)
            data=t.result[z+1,a+1]
            data==ink && (data=t.original[z+1,a+1])
            data==ink && continue
            image[z+1,a+1]=data
            break
        end
    end
    image[j+1:j+d,i+1:i+b].=ink
    AdjacentEffects.edits(frame,image),proof
end
