# Compare complete training batches, preserving projection order, source identity and proof hashes.
using TddESCat
const T=TddESCat

function joint_batches(publication)
    entries=publication["entries"]
    defs=Dict(r["stable_id"]=>r["definition"] for r in entries)
    batches=NamedTuple[]
    for row in publication["evidence"]
        haskey(row,"joint_evidence") || continue
        evidence=row["joint_evidence"]
        slots=length(defs[row["stable_id"]]["parameter_sorts"])
        call=T.wire_call(row["stable_id"],T.wire_slot.(0:slots-1))
        used=T.construction_vocabulary(publication["signature"],entries,[call])
        image=(;used...,program=T.wire_text(call),role_slots=slots>1 ? slots : 0)
        cases=map(evidence["samples"]) do sample
            inputs=map(sample["inputs"]) do r
                port=(name=r["name"],rows=Tuple.(r["rows"]),complete=r["complete"])
                haskey(r,"slot") ? merge((slot=r["slot"],),port) : port
            end
            (;inputs,before=sample["before"],expected=Tuple(sample["row"]))
        end
        push!(batches,(;image,cases,id=evidence["certificate"]))
    end
    return batches
end

function evaluate_batch(batch,shared)
    compiler=shared ? T.JointCompiler() : nothing
    values=map(batch.cases) do c
        table=T.execute_joint_output(batch.image,c.inputs,c.before;compiler)
        T.singleton_output_row(table)==c.expected || error("Lost a verified joint answer")
        return table
    end
    return (;values,preparations=shared ? compiler.preparations : length(values),
        reuses=shared ? compiler.reuses : 0)
end

function compare_batch(out,name,batch,shared_first,phase,rep)
    a=@timed evaluate_batch(batch,shared_first)
    b=@timed evaluate_batch(batch,!shared_first)
    direct,prepared=shared_first ? (b,a) : (a,b)
    for (x,y) in zip(direct.value.values,prepared.value.values)
        x.scope==y.scope && T.same_relation(x,y) || error("A joint witness or role changed")
    end
    prepared.value.preparations==1 && direct.value.preparations==1+prepared.value.reuses ||
        error("Program compilation was not shared exactly once")
    result=(;name,batch.id,shared_first,phase,rep,events=[c.before for c in batch.cases],
        direct=(;ns=round(Int,direct.time*1e9),compile_ns=round(Int,direct.compile_time*1e9),gc_ns=round(Int,direct.gctime*1e9),direct.bytes,
            preparations=direct.value.preparations),
        prepared=(;ns=round(Int,prepared.time*1e9),compile_ns=round(Int,prepared.compile_time*1e9),gc_ns=round(Int,prepared.gctime*1e9),prepared.bytes,
            preparations=prepared.value.preparations,
            reuses=prepared.value.reuses))
    println(out,T.JSON.json(result))
end

function compare_publications(path,out)
    n=0
    for (name,arms) in [("TYPED_JOINT",("",)),("BOUND_JOINT",("",)),("MIXED_JOINT",("motion","pigment")),
                        ("MANY_JOINT",("three","four"))]
        fixture=T.read_json(joinpath(path,name*".json"))
        for arm in arms
            d=isempty(arm) ? fixture : fixture[arm]
            batches=joint_batches(d["publication"])
            isempty(batches) && error("Missing joint publications")
            label=isempty(arm) ? name : name*"/"*arm
            start=get(ENV,"TD_TEST_COMPILE_FIRST","baseline")=="shared"
            compare_batch(out,label,first(batches),start,:first,0)
            compare_batch(out,label,first(batches),!start,:reverse,0)
            for rep in 1:4
                for (i,batch) in enumerate(batches)
                    compare_batch(out,label,batch,xor(start,iseven(i+rep)),:paired,rep)
                end
            end
            n+=length(batches)
            flush(out)
        end
    end
    println("Verified joint publication batches ",n)
end
ispath(last(ARGS)) && error("Output already exists")
open(last(ARGS),"w") do out
    compare_publications(first(ARGS),out)
end
