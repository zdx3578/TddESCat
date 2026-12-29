# Read-only checks using the same Julia decision, payment and verdict readers as replay.
using TddESCat
const T = TddESCat

function archived_row(store, name)
    event = T.read_json(T.store_path(store, "events", name))
    event["event_id"] * ".json" == name || error("Receipt name changed")
    T.read_blob(store, event["response_blob"])
    iszero(event["action"]["id"]) && return nothing
    command = event["command_ref"]
    filename = command * ".json"
    decision_sha256 = T.content_hash_file(T.store_path(store, "decisions", filename))
    prediction = T.content_hash_file(T.store_path(store, "predictions", filename))
    prediction == event["dispatch"]["prediction_sha256"] || error("Forecast bytes changed")
    decision = T.read_public_decision(store, filename)
    decision["command_id"] == command && decision["action"] == event["action"] || error("Wrong decision")
    ticket = (; decision_record=decision, decision_sha256)
    paid = T.paid_check(store, event, ticket)
    !isnothing(paid) && !paid.staged || error("Missing public payment")
    declarations = get(decision, "effect_declarations", ())
    check = paid.row
    T.expand_stored_verdicts!(store, filename, check, declarations)
    check["event_ref"] == event["event_id"] || error("Wrong check event")
    claims = get(check, "effect_query_checks", ())
    keys = [q["query_ref"] for q in declarations]
    keys == [c["query_ref"] for c in claims] || error("Claim order changed")
    revisions = get(check, "revisions", ())
    lineage = join(row[key] for row in revisions for key in ("parent_semantics", "replacement_semantics"))
    return (; command, decision=decision_sha256, prediction, check=paid.digest,
            declarations=length(keys), queries=T.content_hash(join(keys)),
            revisions=length(revisions), lineage=T.content_hash(lineage))
end

function archive_readers(root)
    store = T.RunStore(abspath(root))
    events = sort!(readdir(T.store_path(store, "events")); by=n -> split(n, "-c")[end])
    paid = filter(!isnothing, [archived_row(store, name) for name in events if endswith(name, ".json")])
    isempty(paid) && error("No paid evidence")
    println(T.JSON.json((; paid, formal_acceptance=false)))
end

abspath(PROGRAM_FILE) == (@__FILE__) && archive_readers(only(ARGS))
