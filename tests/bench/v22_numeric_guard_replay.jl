# julia --project=julia/TddESCat tests/bench/v22_numeric_guard_replay.jl INPUT.json SOURCE_SHA256 RESULT_SHA256 ROTATION_JSON
# INPUT comes from v22_checkpoint_frontiers.jl extract. Never copy a verdict
# or proof from the successor. Only the new observed row enters discovery.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function extend_frontiers(rows)
    models=T.ScalarFrontier[]
    for record in rows
        f=T.refit_numeric_frontier(record.prev)
        event=last(record.f.order)
        row=record.f.rows[event]
        T.observe_numeric!(f,event,row.before,row.after,row.state;capacity=row.capacity,
            phase=row.phase,reads=row.reads,guard_input=get(row,:guard_input,nothing))
        T.advance_numeric!(f,1)
        push!(models,f)
    end
    models
end

function verify_frontiers(models,rows,result,rotation)
    length(models)==length(rows) || error("Missing frontier")
    for (model,record) in zip(models,rows)
        expected=record.f
        model.order==expected.order || error("Changed event order")
        isequal(model.claims,expected.claims) || error("Changed verdict, expression or proof")
        # The complete settlement may separately advance some owners after
        # observing the row. Reapply only the predecessor's scheduled work.
        extra=count(==(record.k),rotation)
        complete=extra==0 ? model : T.advanced_numeric_frontier(model,extra)
        for field in fieldnames(T.ScalarFrontier)
            isequal(getfield(complete,field),getfield(expected,field)) ||
                error("Changed $field for $(record.k)")
        end
    end
    epoch=T.CognitiveEpoch()
    graph=T.pack_cognition(models;epoch)
    digest=T.content_hash(T.JSON.json((;schema_version=1,types=epoch.types,nodes=epoch.nodes,graph.root)))
    digest==result || error("Changed re-encoded frontier graph $digest")
    digest
end

function main()
    length(ARGS)==4 || error("Expected INPUT.json SOURCE_SHA256 RESULT_SHA256 ROTATION_JSON")
    path,source,result,plan=ARGS
    rotation=[(String(x[1]),String(x[2]),Int(x[3])) for x in T.parse_json(plan)]
    raw=read(path,String)
    T.content_hash(raw)==source || error("Unexpected frozen checkpoint")
    rows=T.unpack_cognition(T.parse_json(raw))
    !isempty(rows) && all(x->x.f.order[1:end-1]==x.prev.order && !isempty(x.f.order),rows) ||
        error("Expected a single new observation per frontier")
    @show length(rows) sum(length(r.prev.claims) for r in rows)
    @show length(rotation) count(r->r.k in rotation,rows)
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true,T.NUMERIC_RELEVANCE=>true,
                           T.NUMERIC_ROLE_DEMAND=>true) do
        for pass in 0:3
            GC.gc()
            m=@timed extend_frontiers(rows)
            digest=verify_frontiers(m.value,rows,result,rotation)
            @show pass m.time m.bytes m.gctime m.compile_time sum(length(f.claims) for f in m.value) digest
            flush(stdout)
        end
    end
end
N.with_backend(main,N.contract())
