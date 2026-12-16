# Rebuild the immutable numeric syntax, encode it with the production writer,
# and compare the restored meaning and every sibling field to the raw check.
using TddESCat
const T=TddESCat

function record_revision(r)
    result=copy(r)
    for field in ("parent_meaning","replacement_meaning")
        m=r[field]
        function term(t)
            @assert keys(t)==Set(("code","ports","guard"))
            return (code=t["code"],ports=Tuple(t["ports"]),guard=Tuple(Tuple(pair) for pair in t["guard"]))
        end
        numeric=[[term(t) for t in column] for column in m["numeric"]]
        result[field]=(;numeric,(Symbol(k)=>v for (k,v) in m if k!="numeric")...)
    end
    return result
end

function run(path,output)
    raw=read(path)
    original=T.parse_json(String(copy(raw)))
    input=merge(original,Dict("revisions"=>map(record_revision,original["revisions"])))
    @assert T.parse_json(T.JSON.json(input))==original
    enc=T.pack_revision_terms(input)
    data=T.JSON.json(Vector{UInt8},enc)
    test=T.parse_json(String(copy(data)))
    @assert T.expand_revision_terms!(test)==original
    @assert !ispath(output)
    write(output,data)
    table=enc["revision_terms"]
    println(T.JSON.json((;name=basename(path),source_sha256=T.content_hash(raw),encoded_sha256=T.content_hash(data),
        terms=length(table.terms),positions=table.count,original=length(raw),encoded=length(data))))
end
run(ARGS...)
