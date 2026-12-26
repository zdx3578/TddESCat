# A pending probe binds one prediction already present in the task's
# catalog. Keep only the recipe while waiting. The digest addresses the
# full vocabulary, not just a program name or a mutable catalog identity.
probe_digest(family,image)=semantic_hash(("output-probe-v1",String(family),image.prediction_probe,
    image.program,image.signature,image.library))

function pending_prediction(family,image)
    keys(image)==(:signature,:library,:program,:prediction_probe) ||
        error("Unsupported pending prediction fields")
    (;image.program,image.prediction_probe,pending_prediction=probe_digest(family,image))
end

# A registry validates every definition, even ones not used by this probe.
# Hold a checked, private snapshot only for this construction slice. An
# identity hit locates a candidate. Compare the complete input before reuse,
# including concrete leaf types (e.g. true must not match integer 1).
same_prediction_input(x,y)=x===y
function same_prediction_input(x::Vector{T},y::Vector{T}) where T
    length(x)==length(y) || return false
    for i in eachindex(x)
        same_prediction_input(x[i],y[i]) || return false
    end
    return true
end
function same_prediction_input(x::Dict{String,T},y::Dict{String,T}) where T
    length(x)==length(y) || return false
    for (name,field) in x
        haskey(y,name) && same_prediction_input(field,y[name]) || return false
    end
    return true
end

function pending_prediction_registry(front,family,batch)
    key=(family,front.signature,front.library)
    source=(;front.signature,front.library)
    if !isnothing(batch)
        saved=get(batch,key,nothing)
        if !isnothing(saved) && same_prediction_input(saved.source.signature,source.signature) &&
                same_prediction_input(saved.source.library,source.library)
            count_work!("prediction_registry_reuses")
            return saved
        end
        isnothing(saved) || count_work!("prediction_registry_input_changes")
        source=deepcopy(source)
    end
    signature=copy(source.signature)
    for field in ("sorts","operators")
        signature[field]=copy(signature[field])
    end
    merge_semantic_signature!(signature,compile_relation_effect(family).signature)
    registry,defs=registry_from(signature,source.library)
    count_work!("prediction_registry_builds")
    checked=(;source,signature,registry,defs)
    isnothing(batch) || (batch[key]=checked)
    return checked
end

function expand_prediction(task,seed,batch=nothing)
    keys(seed) in ((:program,:prediction_probe,:pending_prediction),
                   (:program,:prediction_probe,:pending_prediction,:generation_paths)) ||
        error("Invalid pending prediction fields")
    front=task.front
    ref=seed.prediction_probe
    parent=wire_call(ref,[wire_slot(0)])
    wire_text(parent)==seed.program || error("Changed pending prediction call")
    (;source,signature,registry,defs)=pending_prediction_registry(front,task.family,batch)
    haskey(defs,ref) && scene_prediction_definition(defs[ref],registry) ||
        error("Missing pending prediction definition")
    # A consumed item owns its mutable data. Sibling tasks can only share
    # the unexecuted recipe and never this copy or its generation paths.
    vocabulary=deepcopy(construction_vocabulary(signature,source.library,[parent]))
    image=(;vocabulary...,seed.program,prediction_probe=ref)
    probe_digest(task.family,image)==seed.pending_prediction || error("Changed pending prediction vocabulary")
    hasproperty(seed,:generation_paths) ? merge(image,(;seed.generation_paths)) : image
end
