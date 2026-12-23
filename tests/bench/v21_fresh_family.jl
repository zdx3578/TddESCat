# This decision is made on a command, before its receipt becomes visible.
# An excluded response can invalidate the next history, never the preceding
# two-hop or temporal question. A write already offered is still scored.
const FRESH_REGISTRATION="3b4f5f70ec7d8810593b8fefe566a364f4a058915797bca095b6ab379828f043"
const FRESH_BUILD="e4941de4da0ed3ebf919b33fdada6649e9ff4e74"

function family_charge(trial,fresh)
    basic=(;ns=T.compression_ns(trial),trial.bytes)
    return fresh ? merge(basic,(;gc_ns=round(Int,trial.gctime*1e9),compilation_ns=round(Int,trial.compile_time*1e9))) : basic
end

function fresh_registration()
    path=joinpath(@__DIR__,"v21_fresh_sources.json")
    T.content_hash_file(path)==FRESH_REGISTRATION || error("Unregistered fresh experiment")
    spec=T.read_json(path)
    spec["language"]=="open" && spec["limit"]==FAMILY_LIMIT && Tuple(spec["arms"])==FAMILY_ARMS &&
        spec["baseline"]==FAMILY_SEAL || error("Changed expansion or budget")
    return spec
end

function fresh_phase_id(frame)
    h,w=size(frame)
    bytes=collect(codeunits("$(h)x$(w)/"))
    sizehint!(bytes,length(bytes)+length(frame))
    for y in axes(frame,1),x in axes(frame,2)
        push!(bytes,UInt8(frame[y,x]))
    end
    return T.content_hash(bytes)
end

function fresh_issue(action,ordinal,history,exclude)
    action==7 && return "isolated"
    action in 1:6 || error("Unknown fresh action")
    ordinal<=exclude && return "prefix"
    isempty(history) && return "needs_start"
    return nothing
end

function fresh_endpoint(frames,ordinal,action,policy,root)
    if !(action in 1:6) || ordinal<=policy.exclude
        return (;ordinal,endpoint="unused",phases=String[])
    end
    isempty(frames) && error("Missing public phases")
    phases=map(fresh_phase_id,frames)
    old=any(in(policy.old),phases)
    if !old
        for key in phases
            get!(policy.owners,key,root)==root || error("Fresh observation shared across games")
        end
    end
    return (;ordinal,endpoint=old ? "excluded" : "fresh",phases)
end

function fresh_scope(spec)
    return (;exclude=spec["exclude_through"],old=Set{String}(spec["old_phases"]),owners=Dict{String,String}())
end

function fresh_experiment(base,path)
    spec=fresh_registration()
    signed=T.read_json(path)
    parent=dirname(base)
    normpath(path)==normpath(joinpath(parent,"sources.json")) && basename(base)=="cases" ||
        error("Changed source closure")
    launch=joinpath(parent,"batch.json")
    stop=joinpath(parent,"status.json")
    signed["registration"]==FRESH_REGISTRATION && signed["sha"]==FRESH_BUILD &&
        signed["batch"]==T.content_hash_file(launch) && signed["status"]==T.content_hash_file(stop) &&
        isempty(signed["pending"]) || error("Unfinished or changed campaign")
    header=T.read_json(launch)
    header["build"]["sha"]==FRESH_BUILD && header["registration"]==FRESH_REGISTRATION &&
        header["slots"]==1 && header["build"]["inputs"]["config/v14_public25.toml"]==spec["agent_sha256"] ||
        error("Changed collection inputs")
    expected=[(s["stage"],g) for s in spec["groups"] for g in s["games"]]
    groups=signed["groups"]
    expected==[(e["stage"],e["game"]) for e in groups]==[(e["stage"],e["game"]) for e in header["jobs"]] ||
        error("Changed registered game order")
    base_path=joinpath(@__DIR__,"v21_cross_family_sources.json")
    T.content_hash_file(base_path)==FAMILY_SEAL || error("Different parent sources")
    origins=Dict(row["game"]=>row["source"] for row in T.read_json(base_path)["groups"])
    statuses=T.read_json(stop)["games"]
    length(statuses)==length(expected) || error("Changed terminal denominator")
    for (e,j) in zip(groups,header["jobs"])
        game=e["game"]
        directory=joinpath(base,game)
        logs=joinpath(parent,"logs",game)
        file=joinpath(directory,"identity.json")
        identity=T.read_json(file)
        result=T.read_json(joinpath(logs,"result.json"))
        statuses[game]===true && result["build"]===true &&
            Set(keys(result["exit_codes"]))==Set(["capture","verified","audit","invention","membership","checkpoints"]) &&
            all(x->x===0,values(result["exit_codes"])) || error("Unverified acquisition")
        identity["game"]==game && identity["git_commit"]==FRESH_BUILD && identity["agent_template"]==spec["agent_sha256"] &&
            identity["ordinary_action_budget"]==e["budget"]==spec["ordinary_budget"]==j["budget"] &&
            e["source"]==j["source"]==origins[game] && e["build"]==T.content_hash_file(file) &&
            e["checks"]==T.content_hash_file(joinpath(logs,"result.json")) &&
            e["validation"]==T.content_hash_file(joinpath(logs,"verified.json")) || error("Different launch")
        check_family_source(joinpath(directory,game,"public"),e)
    end
    return fresh_scope(spec)
end
