# Recompute every recorded digest on the two sides of one public receipt.
# No current solver state or access to a running session is needed.
using TddESCat, Test, SHA
const T=TddESCat

function public_sides(path)
    raw=read(path)
    check=T.expand_revision_terms!(T.parse_json(String(copy(raw))))
    rows=NamedTuple[]
    for revision in check["revisions"], side in ("parent","replacement")
        item=revision[side*"_meaning"]
        numeric=[[(code=t["code"],ports=Tuple(t["ports"]),guard=Tuple(Tuple.(t["guard"])))
                  for t in column] for column in item["numeric"]]
        meaning=(;effect=item["effect"],numeric,conditions=item["conditions"],
                 feasible=item["feasible"],measurement_scopes=item["measurement_scopes"])
        @test T.parse_json(T.JSON.json(meaning))==item
        push!(rows,(;meaning,digest=revision[side*"_semantics"]))
    end
    @test !isempty(rows)
    (;rows,event=check["event_ref"],sha256=bytes2hex(sha256(raw)))
end

function compare(rows,share)
    syntax=T.RevisionSyntax()
    conditions=share ? Dict{String,T.RevisionConditionBytes}() : nothing
    for row in rows
        result=T.revision_evidence!(syntax,row.meaning,conditions)
        result.digest==row.digest || error("different semantic receipt")
        result.meaning.conditions===row.meaning.conditions || error("condition alias")
    end
    (;conditions=share ? length(conditions) : length(rows),terms=length(syntax.terms))
end

function timed(rows,share)
    GC.gc()
    r=@timed compare(rows,share)
    return (;r.time,r.bytes,r.gctime,r.compile_time,r.value.conditions,r.value.terms)
end

function main(source,output)
    ispath(output) && error("Existing measurement")
    (;rows,event,sha256)=public_sides(source)
    for flag in (false,true)
        compare(rows[1:1],flag)
    end
    before,after=NamedTuple[],NamedTuple[]
    for order in ((false,true),(true,false),(false,true))
        for share in order
            sample=timed(rows,share)
            push!(share ? after : before,sample)
            @show share sample
            flush(stdout)
        end
    end
    @test all(row.terms==first(before).terms for row in after)
    @test all(row.conditions<=length(rows) for row in after)
    T.atomic_json(output,(;event,sha256,sides=length(rows),before,after))
end
@testset "公开回执的机制修订原始摘要逐行复算" begin
    main(ARGS...)
end
