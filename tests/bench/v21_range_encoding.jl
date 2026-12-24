# Additional read-only range questions on confirmed subjects of actual paid
# calls. They are neither new observations nor evidence of an online choice.
include("v21_member_terms.jl")

function measured_ranges(public)
    store=MT.RunStore(public)
    _,pairs=member_terms(public)
    seen=Set{Tuple}()
    frames=Dict{Tuple,MT.RelationEvaluation}()
    tasks=NamedTuple[]
    for (j,record) in enumerate(pairs)
        src=record["input"]
        scope=Tuple(src["scope"])
        frame=get!(frames,scope) do
            term_context(store,src)
        end
        for name in src["rights"]
            table=frame.atoms[name]
            table.scope==frame.scope && table.enumerated && table.domain_complete &&
                table.witnesses_complete && !isnothing(table.completion_ref) || error("Uncertified range")
            for role in (nothing,src["target"])
                key=(scope,name,role)
                key in seen && continue
                push!(seen,key)
                pattern=(role,nothing)
                input=collect(MT.relation_matching_rows(frame,table,pattern;indexed=false))
                push!(tasks,(;j,name,pattern,input,table))
            end
        end
    end
    return tasks
end

function structured_range(table,input,materialize)
    rows=Tuple{Tuple,String}[(row,ref) for (row,ref) in input]
    sort!(rows;by=MT.canonical_bytes)
    return (;digest=MT.relation_sorted_range_digest(table,rows),rows=materialize ? rows : nothing)
end

function range_receipt(task)
    (;table,input)=task
    # Counter instrumentation lives outside both timed arms.
    calls=Ref(0)
    keyed=Ref(0)
    counted(x)=begin
        calls[]+=1
        s=MT.canonical_bytes(x)
        keyed[]+=ncodeunits(s)
        return s
    end
    rows=Tuple{Tuple,String}[(row,ref) for (row,ref) in input]
    sort!(rows;by=counted)
    digest=MT.relation_range_digest(table,task.pattern)
    full=MT.encode_relation_range(table,input,true)
    compact=MT.encode_relation_range(table,input,false)
    full.result.rows==rows && full.result.digest==compact.result.digest==digest &&
        isnothing(compact.result.rows) && full.bytes==compact.bytes &&
        full.encodings==compact.encodings==length(rows) || error("Changed ordered range")
    return (;task.j,task.name,task.pattern,digest,full.bytes,full.encodings,
        comparisons=calls[],comparison_bytes=keyed[])
end

function range_arm(tasks,records,materialize,fused)
    n=0
    for (task,r) in zip(tasks,records)
        item=fused ? MT.encode_relation_range(task.table,task.input,materialize).result :
            structured_range(task.table,task.input,materialize)
        item.digest==r.digest || error("Different digest during measured pass")
        n+=isnothing(item.rows) ? 0 : length(item.rows)
    end
    return n
end

function range_measurement(public,output)
    ispath(output) && error("Output already exists")
    tasks=measured_ranges(public)
    records=range_receipt.(tasks)
    prices=NamedTuple[]
    Base.cumulative_compile_timing(true)
    try
        for materialize in (false,true)
            for fused in (false,true)
                range_arm(tasks,records,materialize,fused)
            end
            for rep in 1:6, fused in (isodd(rep) ? (false,true) : (true,false))
                stats=@timed range_arm(tasks,records,materialize,fused)
                push!(prices,(;materialize,fused,rep,ns=MT.compression_ns(stats),stats.bytes,
                    compile_ns=MT.member_compile_ns(stats),rows=stats.value))
            end
        end
    finally
        Base.cumulative_compile_timing(false)
    end
    MT.atomic_json(output,(;records,prices))
    println((;scopes=length(records),encodings=sum(r.encodings for r in records),
        comparison_reads=sum(r.comparisons for r in records),prices=length(prices)))
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && range_measurement(ARGS...)
