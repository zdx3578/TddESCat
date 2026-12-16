# Read a sealed relation operation without importing any game or private state.
using TddESCat
const T=TddESCat

function audit(file)
    raw=read(file)
    id=T.content_hash(raw)
    @assert basename(file)==id*".json"
    record=T.parse_json(String(raw))
    body=record["body"]
    @assert record["operation"]=="Join" && body["backend"]=="galley"
    input=body["join"]
    layout=body["layout"]
    keys_for(rows,side)=[Tuple(row[p[side]+1] for p in layout["shared"]) for row in rows]
    left=keys_for(input["left"],1)
    right=keys_for(input["right"],2)
    expected=Tuple{Int,Int}[Tuple(pair) for pair in input["pairs"]]
    original=T.ExactJoinPairResult(expected,body["backend"])
    @assert T.exact_join_routes(length(left),length(right))==("index","scan")
    types=input["context"]["types"]
    context=(;types=(left=Tuple(types["left"]),right=Tuple(types["right"])),layout)
    requests=NamedTuple[]
    mktempdir() do dir
        T.with_compression_run(T.RunStore(dir)) do _
            for _ in 1:4
                measured=@timed Base.invokelatest(T.execute_exact_join,left,right;
                    consumer="exact-relation-join",request_context=context)
                result=measured.value
                @assert result.pairs==expected && T.exact_join_pair_certificate(left,right,original,result)
                push!(requests,(;result.backend,seconds=measured.time,bytes=measured.bytes))
            end
        end
        receipt=T.read_json(only(readdir(joinpath(dir,"learning","compression");join=true)))
        rows=receipt["exact_joins"]["rows"]
        @assert all(r->r["backend"]!="galley",rows)
        @assert any(r->r["backend"]=="scan" && r["lane"]=="paired_alternative",rows)
        cold=only(r["counts"] for r in rows if r["lane"]=="ordinary" && r["workload"]["cold"])
        println(T.JSON.json((;operation=id,left=length(left),right=length(right),matches=length(expected),
            ordered=true,requests,cold,rows)))
    end
end
audit(only(ARGS))
