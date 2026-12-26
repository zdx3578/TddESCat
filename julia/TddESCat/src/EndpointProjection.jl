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

# A proposal only needs entries addressed by this action's obligations.
# Keep the original traversal and last-writer semantics for coincident
# ports. The full selected trial is independently bound at commitment.
function requested_endpoint_claims(memory,trials,requests,before_ref,action,context,supports)
    demand=Dict{Tuple,Set{Tuple}}()
    for r in requests
        r.reading && continue
        for m in r.obligation.models
            push!(get!(Set{Tuple},demand,(m.definition,m.version)),r.obligation.endpoint_variable)
        end
    end
    claims=Dict{Tuple,Tuple}()
    for trial in trials
        variables=get(demand,(trial.key,trial.version),nothing)
        isnothing(variables) && continue
        candidate=transition_candidate(memory,trial)
        phase=candidate.phase==0 ? -1 : candidate.phase-1
        window=candidate.phase==0 ? :final : :indexed
        function consider(p,w,i)
            prediction=endpoint_port_prediction(trial,p,w,i)
            support=isempty(supports) || !p.independent || w==:recovery ? nothing :
                support_observation(p.operand,p.expected,i)
            selected=!isnothing(prediction) && prediction.variable in variables
            retained=!isnothing(support) && support.variable in supports && support.variable in variables
            selected || retained || return
            query_ref=endpoint_query_ref(trial,p,before_ref,action,context,w,i)
            if selected
                claims[(prediction.variable,trial.key,trial.version)]=(merge(prediction,(;query_ref)),trial)
            end
            if retained
                claims[(support.variable,trial.key,trial.version)]=(merge(support,(;query_ref)),trial)
            end
        end
        for p in endpoint_ports(candidate.rule,trial.expected)
            consider(p,window,phase)
        end
        for p in get(trial.expected,:recovery,())
            consider(p,:recovery,-1)
        end
    end
    claims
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
                    claims=requested_endpoint_claims(memory,trials,requests,before_ref,action,context,supports)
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
