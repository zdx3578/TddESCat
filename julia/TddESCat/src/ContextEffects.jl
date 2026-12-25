# A level remembers independent observations across breaks. Neither a clock
# nor a predecessor relation is stored here. A shape is a query on a concrete
# change, not a segmentation of the screen or an assertion of object identity.
function spatial_support(change,frame,timed)
    changed=Set((column,row) for (column,row,_,_) in change.endpoint if (column,row) ∉ timed)
    support=filter(change.endpoint) do edit
        column,row=edit
        (column,row) in timed && return false
        any((horizontal,vertical)!=(column,row) && (horizontal,vertical) in changed
            for horizontal in column-1:column+1 for vertical in row-1:row+1)
    end
    isempty(support) && return support
    counts=zeros(Int,256)
    for value in frame
        counts[Int(value)+1]+=1
    end
    # Rarity only changes search order. Every address and pre-value must match.
    sort!(support;by=edit->(counts[edit[3]+1],edit))
end

function bind_support(support,frame,locations)
    isempty(support) && return nothing
    origin_column,origin_row,prior=first(support)
    sites=get!(locations,prior) do
        findall(==(prior),frame)
    end
    offset=nothing
    for index in sites
        horizontal=index[2]-1-origin_column
        vertical=index[1]-1-origin_row
        fits=true
        for (column,row,value,_) in support
            target_row=row+vertical+1
            target_column=column+horizontal+1
            if !checkbounds(Bool,frame,target_row,target_column) || frame[target_row,target_column]!=value
                fits=false
                break
            end
        end
        fits || continue
        isnothing(offset) || return nothing
        offset=(horizontal,vertical)
    end
    isnothing(offset) && return nothing
    horizontal,vertical=offset
    edits=sort!(Edit[(column+horizontal,row+vertical,value,result) for (column,row,value,result) in support])
    (;horizontal,vertical,edits)
end

# Inspect every observed outcome at the proposed location, including silent
# commands. Choose separating readings without consulting the pending frame.
# Prefer minimum distance to the proposed effect. Preserve ties, even when they
# disagree on the pending input. No separating reading means unresolved.
function separate_context(edits,positive,negative)
    guards=NTuple{3,Int}[]
    (isempty(positive) || isempty(negative)) && return guards
    reference=first(positive).frame
    best=typemax(Int)
    for index in CartesianIndices(reference)
        value=reference[index]
        all(source->source.frame[index]==value,positive) || continue
        all(source->source.frame[index]!=value,negative) || continue
        column,row=index[2]-1,index[1]-1
        distance=minimum((column-horizontal)^2+(row-vertical)^2 for (horizontal,vertical,_,_) in edits)
        distance>best && continue
        if distance<best
            empty!(guards)
            best=distance
        end
        push!(guards,(column,row,Int(value)))
    end
    guards
end

# A condition must already have separated earlier successes and failures
# before the last successful observation. Validate on that withheld action
# and reject any later negative agreeing with the condition.
function validated_guards(edits,positive,negative,order)
    length(positive)>1 && !isempty(negative) || return NTuple{3,Int}[]
    withheld=last(positive)
    prefix=filter(prior->order[prior.event]<order[withheld.event],negative)
    isempty(prefix) && return NTuple{3,Int}[]
    training=@view positive[1:end-1]
    guards=separate_context(edits,training,prefix)
    for (column,row,value) in guards
        if withheld.frame[row+1,column+1]!=value ||
           any(prior->prior.frame[row+1,column+1]==value,negative)
            return NTuple{3,Int}[]
        end
    end
    guards
end

function spatial_forecast(pool,frame,occupied)
    order=Dict(source.event=>index for (index,source) in enumerate(pool))
    locations=Dict{Int,Vector{CartesianIndex{2}}}()
    visited=Set{Vector{Edit}}()
    agreed=Set{Edit}()
    proposed=Set{Tuple{Int,Int}}()
    sources=String[]
    choice=(;source="",offset=(0,0),positive=String[],negative=String[],guards=NTuple{3,Int}[])
    opposed=0
    mixed=0
    separated=0
    recovered=0
    span=0
    for candidate in pool
        match=bind_support(candidate.support,frame,locations)
        isnothing(match) && continue
        edits=match.edits
        edits in visited && continue
        push!(visited,edits)
        positive=EffectCase[]
        negative=EffectCase[]
        for prior in pool
            all(prior.frame[row+1,column+1]==value for (column,row,value,_) in edits) || continue
            any((column,row) in prior.timed for (column,row,_,_) in edits) && continue
            success=all(prior.outcome[row+1,column+1]==value for (column,row,_,value) in edits)
            push!(success ? positive : negative,prior)
        end
        guards=validated_guards(edits,positive,negative,order)
        if !isempty(negative)
            opposed+=1
            mixed+=!isempty(positive)
            isempty(guards) && continue
            separated+=1
            all(frame[row+1,column+1]==value for (column,row,value) in guards) || continue
            recovered+=1
        end
        length(edits)>=span || continue
        if length(edits)==span
            intersect!(agreed,edits)
            union!(proposed,((edit[1],edit[2]) for edit in edits))
            push!(sources,candidate.event)
            continue
        end
        span=length(edits)
        empty!(sources)
        push!(sources,candidate.event)
        empty!(agreed)
        union!(agreed,edits)
        empty!(proposed)
        union!(proposed,((edit[1],edit[2]) for edit in edits))
        choice=(;source=candidate.event,offset=(match.horizontal,match.vertical),
                 positive=[source.event for source in positive],negative=[source.event for source in negative],guards)
    end
    # Only the intersection of equally extensive predictions may be written.
    # Silence at a disputed address also prevents a local write there.
    for (column,row,_,_) in agreed
        delete!(proposed,(column,row))
    end
    ambiguous=sort!(collect(proposed))
    added=sort!(Edit[edit for edit in agreed if (edit[1],edit[2]) ∉ occupied])
    (;tested=length(visited),opposed,mixed,separated,recovered,choice,sources,ambiguous,added)
end

function context_forecast(archive,memory,frame,command,unchanged)
    contested=Set{Tuple{Int,Int}}()
    base=freeze(memory,frame,command;unchanged,contested)
    original,transfer=extend_effect(archive,memory,frame,base,unchanged,contested)
    action=first(command)
    occupied=Set((edit[2],edit[3]) for edit in original.edits if first(edit)==0)
    union!(occupied,contested)
    temporal=get(memory.fibers,TemporalKey,nothing)
    isnothing(temporal) || union!(occupied,keys(temporal.sequence.forecast))
    eligible=!original.recurrent && action!=7 && haskey(archive.cases,action)
    pool=eligible ? filter(source->binding_agrees(source,frame,command),archive.cases[action]) : EffectCase[]
    spatial=spatial_forecast(pool,frame,occupied)
    union!(occupied,spatial.ambiguous)
    local_edits=Edit[]
    conflicts=0
    retained=Dict((column,row)=>value for (column,row,_,value) in spatial.added)
    if eligible
        values=patch_scan!(archive.local_index[action],frame,nothing,nothing,command;require_repeated=true)
        for index in CartesianIndices(frame)
            value=values[index]
            prior=Int(frame[index])
            (value<0 || value==prior) && continue
            column,row=index[2]-1,index[1]-1
            site=(column,row)
            site in occupied && continue
            if haskey(retained,site)
                conflicts+=retained[site]!=value
            else
                push!(local_edits,(column,row,prior,value))
            end
        end
    end
    # Whole-pattern support takes precedence over a partial readout.
    insertions=vcat(spatial.added,local_edits)
    edits=copy(original.edits)
    disputed=0
    for (column,row,prior,value) in insertions
        disputed+=unchanged[row+1,column+1]
        unchanged[row+1,column+1]=false
        push!(edits,(0,column,row,prior,value))
    end
    count_added=length(insertions)
    prediction=merge(original,(;edits=sort!(edits),predicted=original.predicted+count_added,
           added=original.added+count_added,expects_empty=original.expects_empty && isempty(insertions)))
    context=(;spatial,local_edits,conflicts,disputed)
    (;original,prediction,transfer,context)
end
