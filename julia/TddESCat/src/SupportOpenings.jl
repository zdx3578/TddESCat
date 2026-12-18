# Count transverse offsets whose entire rigid support avoids a given visible
# pigment in the *before* frame. Only windows overlapping the current cross
# section are queried. A static intersection is not a traversal or a wall.
function opening_counts(frame,cells,unit,steps)
    isnothing(cells) && return nothing
    abs(unit[1])+abs(unit[2])==1 && 1<=steps<=maximum(size(frame)) || return nothing
    cross=unit[1]==0 ? 1 : 2
    lo,hi=extrema(p[cross] for p in cells)
    radius=hi-lo
    radius>0 || return nothing
    # All offsets are part of one declared scope. Missing extent invalidates
    # the count instead of silently shrinking its comparison domain.
    lo-radius>=0 && hi+radius<size(frame,3-cross) || return nothing
    along=3-cross
    low,high=extrema(p[along] for p in cells)
    0<=low+unit[along]*steps && high+unit[along]*steps<size(frame,cross) || return nothing
    landing=fill(2radius+1,16)
    corridor=copy(landing)
    # Reduce each offset to a 16-bit contact set. Keep the same offset
    # across every section and preserve holes in non-rectangular supports.
    for offset in -radius:radius
        touched=UInt16(0)
        for step in 1:steps
            mask=UInt16(0)
            dx,dy=unit .* step .+ (cross==1 ? (offset,0) : (0,offset))
            for (x,y) in cells
                point=(x+dx,y+dy)
                point in cells && continue
                c=frame[point[2]+1,point[1]+1]
                c<=15 || return nothing
                mask |= UInt16(1)<<c
            end
            touched |= mask
            if step==steps
                while !iszero(mask)
                    landing[trailing_zeros(mask)+1]-=1
                    mask &= mask-UInt16(1)
                end
            end
        end
        while !iszero(touched)
            corridor[trailing_zeros(touched)+1]-=1
            touched &= touched-UInt16(1)
        end
    end
    return (;landing,corridor)
end

# Refine only collisions left by cheaper reads. Avoid enumerating pairs
# of observations and do not impute a value for a missing section.
function opening_contrasts!(accept,samples,cells,positive,partition,direction,distance)
    abs(direction[1])+abs(direction[2])==1 || return
    unresolved=Set(partition[positive]) ∩ Set(partition[.!positive])
    isempty(unresolved) && return
    count_work!("opening_profiles",length(samples))
    profiles=[opening_counts(row.before,s,direction,distance) for (row,s) in zip(samples,cells)]
    for (op,field) in ((:landing_offsets,:landing),(:corridor_offsets,:corridor))
        distance==1 && op==:corridor_offsets && continue
        for k in 1:16
            counts=[isnothing(p) ? nothing : getproperty(p,field)[k] for p in profiles]
            # Do not open new branches for a duplicated old distinction.
            seen=Dict{Int,Int}()
            relevant=false
            for i in eachindex(samples)
                c=counts[i]
                (isnothing(c) || partition[i] ∉ unresolved) && continue
                if get!(seen,partition[i],c)!=c
                    relevant=true
                    break
                end
            end
            relevant && contrast_cuts!(accept,op,direction,distance,k-1,counts,positive)
        end
    end
end
