
# A shift saves only those discrepancies in the *same overlap* relative
# to the stationary explanation. The newly visible strip is not a gain.
function alignment_candidate(initial,observed,shift,unmoved,floor)
    dx,dy=shift
    h,w=size(initial)
    x0,x1=1+max(0,dx),w+min(0,dx)
    y0,y1=1+max(0,dy),h+min(0,dy)
    unmoved<floor && return nothing
    errors=0
    @inbounds for x in x0:x1
        for y in y0:y1
            errors+=initial[y-dy,x-dx]!=observed[y,x]
        end
        unmoved-errors<floor && return nothing
    end
    overlap=(x1-x0+1)*(y1-y0+1)
    (;shift,gain=unmoved-errors,overlap,fixed=overlap-unmoved,matched=overlap-errors)
end

"""Strongest positive integer registration. Ties retain ambiguity."""
function estimate_registration(initial::PublicImage,observed::PublicImage;directions=nothing)
    size(initial)==size(observed) || return nothing
    h,w=size(initial)
    columns=zeros(Int,w+1)
    rows=zeros(Int,h+1)
    @inbounds for x in 1:w, y in 1:h
        if initial[y,x]!=observed[y,x]
            columns[x+1]+=1
            rows[y+1]+=1
        end
    end
    cumsum!(columns,columns)
    iszero(last(columns)) && return nothing
    cumsum!(rows,rows)
    if isnothing(directions)
        shifts=Iterators.flatten((((0,i),(0,-i)) for i in 1:h-1))
        shifts=Iterators.flatten((shifts,Iterators.flatten((((i,0),(-i,0)) for i in 1:w-1))))
    else
        shifts=unique(directions)
    end
    best=nothing
    tie=false
    for (dx,dy) in shifts
        -h<dy<h && -w<dx<w && (dx!=0 || dy!=0) || continue
        cost=if dx==0
            rows[h+1+min(0,dy)]-rows[1+max(0,dy)]
        elseif dy==0
            columns[w+1+min(0,dx)]-columns[1+max(0,dx)]
        else
            sum(initial[y,x]!=observed[y,x] for x in 1+max(0,dx):w+min(0,dx), y in 1+max(0,dy):h+min(0,dy))
        end
        proposal=alignment_candidate(initial,observed,(dx,dy),cost,isnothing(best) ? 1 : best.gain)
        isnothing(proposal) && continue
        tie=!isnothing(best) && best.gain==proposal.gain
        best=proposal
    end
    tie ? nothing : best
end

function registered_runs(initial,frames,net=estimate_registration(initial,last(frames)))
    isnothing(net) && return NamedTuple[]
    prior=initial
    runs=NamedTuple[]
    for (k,frame) in pairs(frames)
        next=estimate_registration(prior,frame)
        prior=frame
        isnothing(next) && continue
        if !isempty(runs) && last(runs).shift==next.shift && last(runs).stop==k-1
            runs[end]=merge(last(runs),(;stop=k))
        else
            push!(runs,(;start=k,stop=k,shift=next.shift))
        end
    end
    filter(r->r.start<r.stop && (r.stop-r.start+1).*r.shift==net.shift,runs)
end

relative_displacement(member,reference)=member.-reference
