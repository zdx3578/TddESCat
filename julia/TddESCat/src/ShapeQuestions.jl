# When colour supplies no further actionable question, look up
# stationary copies of an active footprint by row and column. One
# binary search per compatible axis; no object-pair product. A tie is
# unresolved, never resolved with a label inferred after the action.
function shape_questions!(out,history,model,frame,moving,rare,book,seen)
    fp=A.footprint.(model.members)
    lines=Dict{Tuple{Vector{Pixel},Int,Int},Vector{Tuple{Int,Int}}}()
    for (i,p) in pairs(model.sites),axis in 1:2
        line=get!(Vector{Tuple{Int,Int}},lines,(fp[i],axis,p[axis]))
        push!(line,(p[3-axis],i))
    end
    for line in values(lines)
        sort!(line)
    end
    colors=Dict{Vector{Pixel},Vector{Int}}()
    for (c,indices) in moving
        length(indices)==rare || continue
        shape=fp[first(indices)]
        all(i->fp[i]==shape,indices) || continue
        push!(get!(Vector{Int},colors,shape),c)
    end
    isempty(colors) && return
    grouped=Dict{Tuple{Vector{Pixel},Int,Symbol},Dict{Int,Vector{Pixel}}}()
    for component in color_components(frame).groups
        any(p->haskey(history.leader,p[1:2]),component) && continue
        pixels=Pixel[p[1:2] for p in component]
        p=first(pixels)
        shape=A.footprint(pixels)
        haskey(colors,shape) || continue
        distance=typemax(Int)
        matches=BitSet()
        for axis in 1:2
            line=get(lines,(shape,axis,p[axis]),nothing)
            isnothing(line) && continue
            at=searchsortedfirst(line,(p[3-axis],0))
            for k in (at-1,at)
                checkbounds(Bool,line,k) || continue
                pos,i=line[k]
                d=abs(pos-p[3-axis])
                d>distance && continue
                d<distance && empty!(matches)
                distance=d
                push!(matches,i)
            end
        end
        length(matches)==1 || continue
        site=only(matches)
        members=Set(model.members[site])
        contact=any(x->any(d->x.+d in members,A.Neighbors),pixels)
        relation=contact ? :shape_contact : :shape_alignment
        key=(shape,Int(first(component)[3]),relation)
        sites=get!(Dict{Int,Vector{Pixel}},grouped,key)
        append!(get!(Vector{Pixel},sites,site),pixels)
    end
    for ((shape,marker,relation),sites) in sort!(collect(grouped);by=first)
        targets=sort!(collect(keys(sites)))
        length(targets)==rare || continue
        for color in sort!(colors[shape])
            start=moving[color]
            key=(color,targets)
            (start==targets || haskey(seen,key)) && continue
            refs=[(;site,pixels=sort!(sites[site]),color=marker) for site in targets]
            signature=(color,model.sites[targets])
            negatives=copy(get(book.failures,signature,String[]))
            push!(out,(;color,start,targets,refs,relation,relations=[relation],
                rare=true,overlap=length(intersect(start,targets)),negatives,signature))
            seen[key]=length(out)
        end
    end
end
