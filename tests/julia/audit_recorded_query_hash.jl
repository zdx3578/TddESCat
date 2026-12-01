# Recompute the original scientific and comparison-scope identities with both
# SHA-256 input representations. Source decisions and SDK receipts are read-only.
using TddESCat
const T=TddESCat

function elapsed_hash(f)
    timed=@timed f()
    return (;value=timed.value,seconds=timed.time,bytes=timed.bytes)
end

function check_compute_reads(public,cutoff)
    records=String[]
    field_count=0
    for path in readdir(joinpath(public,"learning","operations");join=true)
        entry=T.read_json(path)
        entry["family"]=="compute" && haskey(entry,"body") || continue
        event=T.read_json(joinpath(public,"events",entry["cutoff"]*".json"))
        event["sequence"]<=cutoff || continue
        body=entry["body"]; scope=body["response"]["requested_scope"]
        @assert T.compute_digest(body["input"])==scope["input_digest"]
        for read in body["response"]["read_dependencies"]
            @assert T.compute_digest(body["input"][read["field"]])==read["sha256"]
            field_count+=1
        end
        push!(records,basename(path))
    end
    return (;records,field_count)
end

function audit_arbitrator_hash(public,ordinal)
    store=T.RunStore(public); file=T.command_id(ordinal)*".json"
    path=joinpath(public,"decisions",file)
    d=T.read_json(path)
    event=T.read_json(joinpath(public,"events",d["before_ref"]*".json"))
    cmd=T.read_json(joinpath(public,"commands",event["command_ref"]*".json"))
    obs=T.checked_receipt(store,cmd)
    @assert event==T.event_record(cmd,obs)
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    source=T.read_json(joinpath(public,"arc-source.json"))
    pin=catalog["games"][obs.game_id]
    @assert source["game_source_sha256"]==pin["source_sha256"] && source["metadata_sha256"]==pin["metadata_sha256"] &&
        source["catalog_sha256"]==catalog["catalog_sha256"] && source["environment"]=="official_offline_http"
    selected=filter(o->o["source"]=="effect_discrimination",d["task_arbitration"]["candidates"])
    !isempty(selected) || error("No original discrimination offer on this cutoff")
    rows=map(selected) do o
        ids=o["subject"]; domain=o["comparison_domain"]
        @assert ids==sort!(unique(ids)) && domain["target"]==ids
        material=[o["source"],ids]
        json=T.JSON.json(material)
        @assert T.JSON.json(Vector{UInt8},material)==codeunits(json)
        @assert T.content_hash(json)==o["question"] && T.compute_digest(domain)==o["comparison_scope"]
        legacy=elapsed_hash(()->bytes2hex(T.sha256(json)))
        current=elapsed_hash(()->T.content_hash(json))
        old_scope=elapsed_hash(()->bytes2hex(T.sha256(sprint(T.compute_wire,domain))))
        new_scope=elapsed_hash(()->T.compute_digest(domain))
        @assert legacy.value==current.value==o["question"] && old_scope.value==new_scope.value==o["comparison_scope"]
        println(stderr,"verified ",o["action"]," ",length(ids)," identities");flush(stderr)
        (;action=o["action"],identities=length(ids),bytes=ncodeunits(json),legacy,current,old_scope,new_scope)
    end
    raw=read(path)
    digest=T.content_hash(raw)
    @assert digest==T.content_hash(String(copy(raw)))==T.content_hash(codeunits(String(copy(raw))))
    compute_reads=check_compute_reads(public,event["sequence"])
    return (;public,ordinal,before=d["before_ref"],response=event["response_blob"],decision=digest,compute_reads,
        decision_bytes=length(raw),recorded_timing=d["timing_seconds"],rows)
end
if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=2 || error("Usage: PUBLIC COMMAND...")
    for n in ARGS[2:end]
        println(T.JSON.json(audit_arbitrator_hash(ARGS[1],parse(Int,n))));flush(stdout)
    end
end
