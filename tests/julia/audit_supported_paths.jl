# Read-only check against a previous physical join. No modified receipt
# is written back into the audit chain; the time covers the key kernel only.
using TddESCat
const T=TddESCat

function audit(rows)
    for path in rows
        source=T.read_json(path)
        source["operation"]=="JoinFragment" || continue
        b=source["body"]
        f=b["fragment"]
        layout=b["layout"]
        keys=T.three_join_keys(f["rows"],layout["inner"],layout["outer"])
        pilot=@timed T.selective_join_plan(keys)
        material=@timed T.indexed_join_triples(keys,pilot.value)
        witness=material.value
        @assert T.response_digest(pilot.value.sizes)==T.response_digest(f["sizes_join"])
        @assert isnothing(f["triples"]) || T.response_digest(witness.triples)==T.response_digest(f["triples"])
        println(T.JSON.json((;path,support=pilot.value.support,witness.index,witness.triples,
            pilot_ns=T.compression_ns(pilot),material_ns=T.compression_ns(material),
            allocated=pilot.bytes+material.bytes)))
    end
end
audit(ARGS)
