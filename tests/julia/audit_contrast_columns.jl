# Repack a committed public checkpoint in a temporary store. Check that
# every accelerated uniform-history obligation retains its own answer map.
using TddESCat
const T=TddESCat
function compare(store,manifest)
    graph=T.parse_json(String(T.read_blob(store,manifest)))["graph"]
    owner=T.unpack_epoch_graph(store,graph)
    mktempdir() do root
        out=T.RunStore(root)
        epoch=T.CognitiveEpoch()
        walk=@timed T.pack_cognition(owner;store=out,epoch)
        targets=[x for x in keys(epoch.objects) if x isa T.ScalarClaimTable &&
            any(v->hasproperty(v,:contrast_only),values(x))]
        rows=sum(length,targets;init=0)
        tables=length(targets)
        @assert tables>0
        marked=sum(count(v->hasproperty(v,:contrast_only),values(x)) for x in targets)
        factored=count(x->epoch.nodes[epoch.objects[x]][1]=="scalar_claims",targets)
        slice=T.CognitiveEpoch()
        token=T.pack_cognition(targets;store=out,epoch=slice).root
        wire=T.JSON.json((;schema_version=1,types=slice.types,nodes=slice.nodes,root=token))
        back=T.unpack_cognition(T.parse_json(wire);store=out)
        @assert back==targets
        original=IdDict{Any,Int}()
        restored=IdDict{Any,Int}()
        for (table,other) in zip(targets,back), (k,claim) in table
            @assert collect(claim.answers)==collect(other[k].answers)
            @assert get!(original,claim.answers,length(original)+1)==get!(restored,other[k].answers,length(restored)+1)
        end
        return (;manifest,tables,marked,rows,factored,walk.value.examined,walk.value.reachable,
            sliced_nodes=length(slice.nodes),bytes=sizeof(wire),answer_owners=length(restored))
    end
end
store=T.RunStore(ARGS[1])
for manifest in ARGS[2:end]
    println(T.JSON.json(compare(store,manifest)))
    flush(stdout)
end
