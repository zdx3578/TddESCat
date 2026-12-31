# This runner deliberately has no access to the specialized discovery
# results. It reads only public images and event identity. A worker must be
# available for --native; a reference run cannot sign native evidence.
module ProjectionHistory
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const D=T.FactorUses.FiniteDiscovery

function run(path,out)
    open(path) do f
        open(out,"w") do sink
            while !eof(f)
                series=ltoh(read(f,Int32))
                name=String(read(f,4))
                serial=ltoh(read(f,Int32))
                origin=string(series,"/",name,"/",serial)
                frame()=permutedims(read!(f,Matrix{UInt8}(undef,64,64)))
                before,after=frame(),frame()
                start=time_ns()
                result=D.discover(before,after;origin)
                elapsed_ns=Int(time_ns()-start)
                result.state=="pending" && error("Unknown domain at $origin")
                cert=result.certificate
                candidates=[(;c.colors,c.ports,c.step,c.shared,c.copy,c.evidence)
                            for c in result.candidates]
                println(sink,T.JSON.json((;origin,cert.counts,cert.distinct,cert.changed,
                    cert.binding,candidates,elapsed_ns,proof=T.semantic_hash(result))))
            end
        end
    end
end

mode,path,out=ARGS
if mode=="--native"
    N.with_backend(N.contract()) do
        run(path,out)
        cache=N.CHANNEL[].members
        @assert cache.reused+cache.sent==cache.unique_rows<=cache.requested
        println(T.JSON.json((;cache.requested,cache.unique_rows,cache.reused,cache.sent,cache.batches,
            retained=length(cache.rows),cache.words,limit=N.MEMBER_CACHE_WORDS)))
    end
elseif mode=="--reference"
    run(path,out)
else
    error("Choose --native or --reference")
end
end
