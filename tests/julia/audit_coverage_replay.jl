# Measure only building and encoding the coverage value, with every real verdict.
include("audit_meter_projection.jl")
function verdicts(store,step)
    file=joinpath(store.public_dir,"checks",T.command_id(step+2)*".json")
    raw=T.read_json(file)
    viewed=raw["coverage"]["queries"]
    # Exercise the same identity, qualification and semantic checks as settlement.
    keys=(T.VERDICT_INPUTS...,:status)
    check=[NamedTuple{keys}(Tuple(String(c[string(k)]) for k in keys)) for c in raw["effect_query_checks"]]
    @assert length(viewed)==length(check)
    return check,length(viewed)
end
function compare_view(store,row)
    fs=frozen_forecasts(store,row)
    step=row["step"]
    current=T.read_json(joinpath(store.public_dir,"commands",T.command_id(step+2)*".json"))
    sha=current["dispatch"]["decision_sha256"]
    @assert T.content_hash_file(joinpath(store.public_dir,"decisions",T.command_id(step+2)*".json"))==sha
    outcomes,entries=verdicts(store,step)
    function encode(mode)
        table=T.coverage_queries(fs,outcomes,mode ? sha : nothing)
        return length(T.JSON.json(Vector{UInt8},table))
    end
    for (i,mode) in enumerate((false,true,true,false,false,true))
        result=@timed encode(mode)
        println(T.JSON.json((;step,entries,mode,warm=i>2,bytes=result.value,allocated=result.bytes,result.time)))
        flush(stdout)
    end
end
for line in eachline(ARGS[2])
    compare_view(T.RunStore(ARGS[1]),T.parse_json(line))
end
