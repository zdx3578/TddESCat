# Check native persistence against the original receipt bytes and their inferred role bindings.
using TddESCat
import CodecZlib
const T = TddESCat

function recorded_owners(public)
    source = T.read_json(joinpath(public,"arc-source.json"))
    source["environment"]=="official_offline_http" || error("Expected an original public session")
    store = T.RunStore(public)
    receipts = T.recover_run(store;read_only=true)
    all(e->e.observation.game_id==source["game_id"],receipts) || error("Game identity mismatch")
    examples = T.AssociationExample[]
    for (before,after) in zip(receipts,Iterators.drop(receipts,1))
        after.observation.action["id"]==0 && continue
        output = T.observed_effects(before,after)
        isempty(output.effects) && continue
        sample = T.motion_example(before,after)
        rule = T.observed_joint_model(output,sample.before,sample.after)
        result = T.evaluate_joint_trial(rule,T.PublicTrial(sample,after.observation.action,output))
        isnothing(result) && continue
        for role in result.roles
            isnothing(role.binding) && continue
            push!(examples,T.AssociationExample(sample,role.binding,result.verdict))
        end
    end
    mktempdir() do tmp
        destination = T.RunStore(tmp)
        index = T.AssociationIndex()
        foreach(e->T.index_association!(index,e),examples)
        before = T.order_checkpoint(index.orders)
        function read_indices(own)
            return [getproperty.(getproperty.(T.recall_associations(own,e),:sample),:event_id) for e in examples]
        end
        recalled = read_indices(index)
        T.with_compression_run(destination) do target
            for entry in receipts
                payload = T.read_blob(store,entry.event["response_blob"])
                owner = T.write_cognitive_owner(target,payload)
                @assert T.read_cognitive_owner(target,T.parse_json(T.JSON.json(owner))) == payload
            end
            wire = T.pack_cognition(index;store=target)
            restored = T.unpack_cognition(T.parse_json(T.JSON.json(wire));store=target)
            @assert T.order_checkpoint(restored.orders) == before
            @assert read_indices(restored) == recalled
            return nothing
        end
        records = T.read_compression_decisions(destination)
        raw = filter(r->r["kind"]=="raw",records)
        @assert !isempty(raw)
        for r in raw
            @assert r["status"] == (r["alternative"]<r["baseline"] ? "materialized" : "retained_source")
            plain,encoded = (r["operands"][name] for name in ("direct","alternative"))
            @assert plain["storage"]=="zlib-decoded" && plain["created_bytes"]==0
            @assert encoded["storage"]=="blobs"
            restored = transcode(CodecZlib.ZlibDecompressor,T.read_blob(destination,encoded["sha256"]))
            @assert length(restored)==plain["bytes"] && T.content_hash(restored)==plain["sha256"]
        end
        return (;game=source["game_id"],receipts=length(receipts),role_bindings=length(examples),raw_choices=length(raw))
    end
end

isempty(ARGS) && error("Provide original public receipt directories")
rows = recorded_owners.(ARGS)
foreach(println,rows)
any(r->r.role_bindings>0,rows) || error("No observed role bindings in the supplied records")
