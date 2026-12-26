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

function expand_prediction(task,seed)
    keys(seed) in ((:program,:prediction_probe,:pending_prediction),
                   (:program,:prediction_probe,:pending_prediction,:generation_paths)) ||
        error("Invalid pending prediction fields")
    front=task.front
    ref=seed.prediction_probe
    parent=wire_call(ref,[wire_slot(0)])
    wire_text(parent)==seed.program || error("Changed pending prediction call")
    signature=copy(front.signature)
    for field in ("sorts","operators")
        signature[field]=copy(signature[field])
    end
    merge_semantic_signature!(signature,compile_relation_effect(task.family).signature)
    registry,defs=registry_from(signature,front.library)
    haskey(defs,ref) && scene_prediction_definition(defs[ref],registry) ||
        error("Missing pending prediction definition")
    # A consumed item owns its mutable data. Sibling tasks can only share
    # the unexecuted recipe and never this copy or its generation paths.
    vocabulary=deepcopy(construction_vocabulary(signature,front.library,[parent]))
    image=(;vocabulary...,seed.program,prediction_probe=ref)
    probe_digest(task.family,image)==seed.pending_prediction || error("Changed pending prediction vocabulary")
    hasproperty(seed,:generation_paths) ? merge(image,(;seed.generation_paths)) : image
end
