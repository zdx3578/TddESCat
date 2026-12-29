# Two builds can read the same frozen table archive. Compare every field
# of "verified" before considering the cost of an additional unchanged visit.
using TddESCat,SHA
const T=TddESCat

function inspect_owner!(epoch,owner,i)
    GC.gc()
    m=@timed T.pack_cognition(owner;epoch)
    x=m.value
    # The digest includes all occurrences of each edge, including aliases.
    snapshot=(epoch.types,epoch.nodes,epoch.edges,collect(epoch.live),x.root)
    digest=bytes2hex(sha256(T.JSON.json(Vector{UInt8},snapshot)))
    verified=(;i,digest,x.incremental,private=collect(epoch.private_tables),dirty=collect(epoch.dirty))
    if i>=4
        @assert isempty(verified.dirty)
        @assert x.incremental.changed_slots==x.incremental.new_slots==0
    end
    empty!(epoch.dirty)
    (;verified,m.time,m.gctime,m.bytes,m.compile_time)
end

function measure(path,expected)
    raw=read(path,String)
    T.content_hash(raw)==expected || error("Unexpected numeric frontier source")
    rows=T.unpack_cognition(T.parse_json(raw))
    isempty(rows) && error("Empty frontier archive")
    old=[r.prev for r in rows]
    current=[r.f for r in rows]
    epoch=T.CognitiveEpoch()
    visits=[inspect_owner!(epoch,i<3 ? old : current,i) for i in 1:11]
    @assert all(r->r.verified.digest==visits[3].verified.digest,visits[4:end])
    (;source=expected,tables=length(rows),claims=sum(length(f.claims) for f in current),
      work=sum(length(f.work) for f in current),visits)
end

length(ARGS)==2 || error("Expected INPUT.json SHA256")
println(T.JSON.json(measure(ARGS...)))
