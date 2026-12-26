# Run on an isolated copy of the public input and the worker's own output.
# The checker reconstructs the input DAG and replays every submitted proof.
using TddESCat
const T=TddESCat
root=abspath(only(ARGS))
ids=sort!(collect(keys(T.read_json(joinpath(root,"cases.json")))))
for id in ids
    basename(id)==id && !startswith(id,".") || error("Invalid job directory")
    job=joinpath(root,id)
    result=T.read_stitch_rounds(joinpath(job,"input"),joinpath(job,"output"))
    summary=result.summary
    !isnothing(summary) && !isempty(result.verified) &&
        summary["search_rounds"]==length(result.verified) &&
        last(result.verified)["round_outcome"]=="no_positive_gain" ||
        error("Unfinished search for $id")
    summary["fixed_point"]===result.manifest["input_scope_complete"] ||
        error("Wrong input scope for $id")
    println(id,'\t',result.input_sha,'\t',length(result.verified),'\t',summary["accepted_definitions"],
        '\t',summary["last_checkpoint"]["sha256"])
    flush(stdout)
end
