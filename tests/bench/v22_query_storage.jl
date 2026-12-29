# Rebuild the public numeric alternatives and then compare the full logical
# decision. Never rewrite the source or issue a command from this benchmark.
using TddESCat

const T=TddESCat

function query_cases(record)
    batch=record["query_batch"]
    cases=IdDict{Any,NamedTuple}()
    for a in batch["attempts"], b in a["bindings"], r in b["rejections"]
        isnothing(r["evidence"]) && continue
        for port in r["evidence"]["effects"]
            haskey(port,"search") || continue
            rows=port["branches"]
            isempty(rows) && continue
            scope=port["contract"]
            state=scope["state"]
            if state isa AbstractString
                state=batch["role_library"]["states"][state]
            end
            images=NamedTuple[]
            for row in rows
                x=row["expression"]
                expression=(;code=x["code"],ports=Tuple(String.(x["ports"])),guard=x["guard"])
                push!(images,(;expression,applicable=row["applicable"],value=row["value"],
                    reads=String.(row["reads"]),definitions=String.(row["definitions"])))
            end
            cases[rows]=(;instance=scope["instance"],basis=scope["before"],
                numeric_state=(slots=state["slots"],),images)
        end
    end
    cases
end

function compare_query_routes(record,cases,shared)
    library=shared ? T.query_role_library() : nothing
    generated=T.map_query_branches(record) do rows
        haskey(cases,rows) || return rows
        T.query_scalar_branches!(library,cases[rows])
    end
    public_row=shared ? T.pack_query_branches(generated) : generated
    packed=T.JSON.json(Vector{UInt8},public_row)
    materialized=isnothing(library) ? length(cases) :
        length(library.branches)+count(r->length(r)<4,keys(cases))
    return (;materialized,packed)
end

function measure_query_route(source,cases,shared)
    GC.gc()
    encoding=@timed compare_query_routes(source,cases,shared)
    (;materialized,packed)=encoding.value
    decoding=@timed T.expand_query_branches(T.parse_json(packed))
    isequal(decoding.value,source) || error("Changed decision")
    result=(;shared,materialized,bytes=length(packed),raw_sha256=T.content_hash(packed),
        write=encoding.time,write_gc=encoding.gctime,write_allocated=encoding.bytes,
        read=decoding.time,read_gc=decoding.gctime,read_allocated=decoding.bytes)
    println(T.JSON.json(result))
    flush(stdout)
    packed
end

function query_benchmark(path,output)
    ispath(output) && error("Refusing to overwrite an existing file")
    raw=endswith(path,".gz") ? transcode(T.CodecZlib.GzipDecompressor,read(path)) : read(path)
    source=T.expand_query_branches(T.parse_json(raw))
    cases=query_cases(source)
    isempty(cases) && error("No numeric branches to measure")
    println(T.JSON.json((;source=T.content_hash(raw),calls=length(cases),branches=sum(length,keys(cases)))))
    flush(stdout)
    for (i,shared) in enumerate((false,true,true,false,false,true))
        packed=measure_query_route(source,cases,shared)
        i==6 && write(output,packed)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    query_benchmark(ARGS...)
end
