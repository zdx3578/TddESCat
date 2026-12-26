# Rebuild confirmation groups from raw saved responses. Only the private
# output directory can be written. Keep the historical blocked reason, but
# never seed the reconstruction with a completed group.
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function audit(root,out)
    original=T.RunStore(realpath(root))
    entries=T.recover_run(original;read_only=true)
    folder=T.store_path(original,"effect-confirmations")
    names=sort!(filter(f->endswith(f,".json") && f!="policy.json",readdir(folder)))
    saved=Dict(name=>T.read_json(joinpath(folder,name)) for name in names)
    result=mktempdir(out) do dir
        for name in ("decisions","checks","commands")
            symlink(T.store_path(original,name),joinpath(dir,name))
        end
        scratch=T.RunStore(dir)
        rebuilt=T.store_path(scratch,"effect-confirmations")
        mkdir(rebuilt)
        cp(joinpath(folder,"policy.json"),joinpath(rebuilt,"policy.json"))
        for (name,row) in saved
            row["status"] in ("interrupted","blocked") || continue
            prior=Dict(k=>row[k] for k in ("origin","status","last_event","receipts","action","reason","blocked_command"))
            T.atomic_json(joinpath(rebuilt,name),prior)
        end
        audit=T.recover_effect_confirmations!(scratch,entries)
        audit.groups==length(names) && !audit.online_resume || error("Changed confirmation inventory")
        for name in names
            current=T.read_json(joinpath(rebuilt,name))
            current==saved[name] || error("Confirmation diverged for $name")
        end
        audit
    end
    receipts=[(;event=r.event["event_id"],command=r.event["command_ref"],
        response=r.event["response_blob"],action=r.observation.action) for r in entries]
    return (;source=original.public_dir,result,receipts,
        repeats=sum(length(r["receipts"]) for r in values(saved);init=0),
        groups=Dict(name=>T.content_hash_file(joinpath(folder,name)) for name in names))
end

length(ARGS)>1 || error("Expected an unused output directory and archived public roots")
out=abspath(first(ARGS))
mkdir(out)
paths=realpath.(ARGS[2:end])
allunique(paths) || error("Repeated prefix")
N.with_backend(N.contract()) do
    for (i,root) in enumerate(paths)
        N.begin_dispatch!()
        before=N.CHANNEL[].kernel.sequence
        row=audit(root,out)
        calls=N.CHANNEL[].kernel.sequence-before
        row.result.groups>0 && calls==0 && error("No native confirmation requests")
        T.atomic_json(joinpath(out,"$i.json"),(;row...,calls))
        println(T.JSON.json((;source=root,row.result,row.repeats,events=length(row.receipts),calls)))
    end
end
