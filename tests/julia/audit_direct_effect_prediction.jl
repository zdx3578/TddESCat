using TddESCat

const T = TddESCat

function same_json_value(left,right)
    if left isa AbstractDict
        return right isa AbstractDict && keys(left)==keys(right) &&
            all(key->same_json_value(left[key],right[key]),keys(left))
    elseif left isa AbstractVector
        return right isa AbstractVector && length(left)==length(right) &&
            all(same_json_value(a,b) for (a,b) in zip(left,right))
    end
    return typeof(left)===typeof(right) && isequal(left,right)
end

function sealed_forecast(store,file,command,predecessor,frame)
    raw=read(T.store_path(store,"predictions",file),String)
    prediction_digest=T.content_hash(codeunits(raw))
    decision_digest=T.content_hash_file(T.store_path(store,"decisions",file))
    dispatch=Dict("format"=>"public-action-dispatch/v1","decision_sha256"=>decision_digest,
        "prediction_sha256"=>prediction_digest,"before_response"=>predecessor["response_blob"],
        "before_frame_sha256"=>T.frame_key(frame))
    command["dispatch"]==dispatch || error("Original public dispatch seal differs")
    forecast=T.parse_json(raw)
    forecast["created_before_command"]==Dict("command_id"=>command["command_id"],"sequence"=>command["sequence"]) &&
        forecast["action"]==T.action_from_request(command) || error("Original prediction changed its command")
    return (;forecast,decision_digest,prediction_digest,prediction_bytes=sizeof(raw))
end

function packed_inventory(store,file,command,physical,original)
    # Only the thin header and one chunk of declarations are opened at a time.
    decision=T.read_json(T.store_path(store,"decisions",file))
    storage=T.check_effect_claim_source(physical.forecast,command,decision,physical.decision_digest)
    values=original.forecast["predicted_values"]
    rows=NamedTuple{(:query_ref,),Tuple{String}}[]
    sizehint!(rows,storage["count"])
    for chunk in storage["chunks"]
        bytes=transcode(T.CodecZlib.ZlibDecompressor,T.read_blob(store,chunk["sha256"]))
        length(bytes)==chunk["bytes"] || error("Effect declaration chunk size changed")
        declarations=T.decode_declarations(bytes,chunk)
        length(declarations)==chunk["count"] || error("Effect declaration chunk count changed")
        for q in declarations
            ref=q["query_ref"]
            previous=pop!(values,"claim-"*ref)
            projection=Dict(string(k)=>v for (k,v) in pairs(T.effect_claim_prediction(q,Any[])))
            same_json_value(previous,projection) || error("Original inline effect forecast differs at $ref")
            push!(rows,(;query_ref=ref))
        end
    end
    length(rows)==storage["count"] && !any(T.effect_claim_key,keys(values)) ||
        error("Original inline prediction lost or added a declaration")
    return rows
end

function audit_direct_effect_prediction(original_root,packed_root,id)
    occursin(r"^c[0-9]{9}$",id) || error("A complete public command reference is required")
    file=id*".json"
    original_store,packed_store=T.RunStore(original_root),T.RunStore(packed_root)
    command=T.read_json(T.store_path(original_store,"commands",file))
    packed_command=T.read_json(T.store_path(packed_store,"commands",file))
    command["command_id"]==command["prediction_ref"]==id && command["completion"]=="confirmed" &&
        command["kind"]=="action" && T.content_hash(command["request_body"])==command["request_sha256"] ||
        error("Original command identity or request changed")
    Dict(k=>v for (k,v) in command if k!="dispatch")==
        Dict(k=>v for (k,v) in packed_command if k!="dispatch") || error("Packed source changed the recorded command")
    predecessor=T.read_json(T.store_path(original_store,"events",command["before_ref"]*".json"))
    source_command=T.read_json(T.store_path(original_store,"commands",predecessor["command_ref"]*".json"))
    source=T.checked_receipt(original_store,source_command)
    T.event_record(source_command,source)==predecessor || error("Original predecessor changed")
    event=T.read_json(T.store_path(original_store,"events",command["event_id"]*".json"))
    T.event_record(command,T.checked_receipt(original_store,command))==event ||
        error("Original action receipt changed")
    frame=last(source.frames)
    original=sealed_forecast(original_store,file,command,predecessor,frame)
    packed=sealed_forecast(packed_store,file,packed_command,predecessor,frame)
    haskey(original.forecast,"effect_claim_view") && error("The original forecast must carry inline claim values")
    original.forecast["query_scope"]==packed.forecast["query_scope"] || error("Packed source changed the complete query scope")

    rows=packed_inventory(packed_store,file,packed_command,packed,original)
    inline=original.forecast["predicted_values"]
    live=(before_ref=predecessor["event_id"],payload=merge(original.forecast,Dict("query_scope"=>sort!(collect(keys(inline))))))
    built=@timed begin
        claim_keys=T.prospective_effect_claim_keys(inline,rows)
        !isnothing(claim_keys) || error("The original forecast is not eligible for the direct view")
        T.compact_effect_prediction(live,rows,packed.decision_digest;claim_keys)
    end
    direct=built.value.payload
    same_json_value(direct,packed.forecast) || error("Direct forecast differs from the independently sealed packed reference")
    return (;command=id,source=event["event_id"],source_response=event["response_blob"],dispatches=0,
        original_decision_sha256=original.decision_digest,original_prediction_sha256=original.prediction_digest,
        packed_decision_sha256=packed.decision_digest,packed_prediction_sha256=packed.prediction_digest,
        predicted_claims=length(rows),other_prediction_values=length(inline),query_scope_keys=length(direct["query_scope"]),
        original_prediction_bytes=original.prediction_bytes,packed_prediction_bytes=packed.prediction_bytes,
        logical_fields_exact=true,builder=(seconds=built.time,gc_seconds=built.gctime,bytes=built.bytes))
end

length(ARGS)==3 || error("Usage: ORIGINAL_PUBLIC PACKED_PUBLIC COMMAND")
println(T.JSON.json(audit_direct_effect_prediction(abspath(ARGS[1]),abspath(ARGS[2]),ARGS[3])))
