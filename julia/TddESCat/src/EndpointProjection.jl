function transition_carrier(trials)
    ids=Set{String}()
    contrast=false
    for t in trials
        push!(ids,t.key)
        contrast |= get(t,:contrast,false)
    end
    (;ids=sort!(collect(ids)),contrast)
end

"""A frozen action owns one ordered transition table. A public question can
project a few columns of this table, never a different action's evidence."""
function endpoint_postings(rows,field)
    index=Dict{String,Vector{Int}}()
    for (i,t) in enumerate(rows)
        push!(get!(Vector{Int},index,getproperty(t,field)),i)
    end
    index
end

function indexed_endpoint_reads(index,rows,keys)
    # Preserve both source order and first occurrence of every read. Multiple
    # versions and repeated definition ids must not change the old union.
    selected=Int[]
    for key in unique(keys)
        hits=get(index,key,nothing)
        isnothing(hits) || append!(selected,hits)
    end
    sort!(selected)
    reads=String[]
    seen=Set{String}()
    for i in selected, ref in rows[i].reads
        if ref ∉ seen
            push!(seen,ref)
            push!(reads,ref)
        end
    end
    (;reads,visits=length(selected))
end

# First collect only the necessary projections. Equal shape/arity does not
# authorize sharing. CAP refines by the ordered definitions and versions
# before any occurrence is joined to its sources or bound to a pixel.
function endpoint_projections(requests,projections)
    N=NativeActionCategory
    n=length(requests)
    n>0 || error("Empty endpoint projection")
    version_ids=Vector{String}[String[m.version for m in r.obligation.models] for r in requests]
    keys=N.labels([(r.reading,length(r.definitions)) for r in requests])
    values=N.labels(Vector{String}[r.definitions for r in requests])
    successors=N.labels(version_ids)
    if !isnothing(projections)
        answer=N.projection(keys,values,successors)
        return (;answer,version_ids)
    end
    # Standalone construction outside a live session has no CAP authority.
    # Preserve the original one-request-per-binding evaluation in this case.
    (;answer=(representative=collect(1:n),),version_ids)
end

function build_endpoint_offers!(offers,requests,memory,trials,measurements,context,before_ref,action,
                                supports,repetitions,projections;reading_index=nothing)
    isempty(requests) && return
    (;answer,version_ids)=endpoint_projections(requests,projections)
    postings=Dict{Bool,Dict{String,Vector{Int}}}()
    bindings=Dict{Int,Vector{String}}()
    claims=nothing
    original=visited=0
    empty_tests=NamedTuple[]
    for (i,request) in enumerate(requests)
        (;obligation,definitions,reading,separation,declared)=request
        source=reading ? measurements : trials
        original+=length(source)
        owner=answer.representative[i]
        if owner==i
            table=get!(postings,reading) do
                endpoint_postings(source,reading ? :id : :key)
            end
            selected=indexed_endpoint_reads(table,source,reading ? version_ids[i] : definitions)
            bindings[i]=selected.reads
            visited+=selected.visits
        end
        # All question-dependent data stays on the occurrence. In particular
        # predictions of two ports from the same models may disagree.
        offer=(;action,intent=:test_endpoint_transform,tests=empty_tests,separation,
               comparisons=[declared],reads=bindings[owner],obligation,transitions=trials,measurements)
        if !isnothing(before_ref)
            observation=if reading
                if isnothing(reading_index)
                    reading_index=endpoint_reading_index(measurements,before_ref,action)
                end
                endpoint_reading_observation(obligation,reading_index)
            else
                if isnothing(claims)
                    frozen=(freeze_endpoint_trial(memory,t,context,before_ref,action) for t in trials)
                    claims=endpoint_observation_index(frozen,before_ref,supports)
                end
                endpoint_question_observation(obligation,claims)
            end
            offer=merge(offer,(endpoint_ready=!isnothing(observation),endpoint_observation=observation))
            if !isnothing(observation)
                probe=repetition_offer(repetitions,obligation.models,obligation.endpoint_variable)
                isnothing(probe) || (offer=merge(offer,(endpoint_repetition=probe,)))
            end
        end
        push!(offers,offer)
    end
    if !isnothing(projections)
        indexed=sum((kind ? length(measurements) : length(trials) for kind in keys(postings));init=0)
        push!(projections,(;action=action_key(action),questions=length(requests),
            answer.blocks,answer.classes,answer.common,answer.conflicts,
            trials=length(trials),measurements=length(measurements),original,indexed,visited))
    end
end
