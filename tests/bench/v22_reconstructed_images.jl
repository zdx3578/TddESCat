# Independent of any ground-truth member table. Read only the dispatch
# before freezing the call. At boundaries the receipt cannot train a model.
module RebuiltImages
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const D=T.GeneratedReads
const M=T.MotionRevisions

function replay(source,sink,limit)
    name=basename(source)[1:4]
    d=D.History()
    prev=nothing
    number=continuous=windows=sent=correct=last_ns=0
    stream=T.CodecZlib.GzipDecompressorStream(open(source))
    invalid=Set{String}()
    try
        while !eof(stream)
            send=T.parse_json(readline(stream))
            if send["kind"]=="window"
                @assert number==send["number"]
                continue
            end
            reset=send["kind"]=="reset"
            @assert reset || send["kind"]=="dispatch"
            number+=!reset
            event=string(name,"/",number,reset ? "/reset" : "")
            c=reset ? (0,-1,-1) : Tuple(Int.(send["value"]["action"]))
            @assert reset || first(c) in prev["available_actions"] && (D.legal(c) || c==(7,-1,-1))
            proposal=reset || first(c)==7 ? nothing : M.reconstructed_image(d,c,invalid)
            seal=isnothing(proposal) ? nothing : T.semantic_hash(proposal)
            image=isnothing(proposal) ? nothing : proposal.image
            # No optional comparison may fill a missing result.
            if !isnothing(image)
                @assert !proposal.authority && event ∉ image.sources
                @assert isnothing(M.reconstructed_image(d,c,invalid;method=false).image)
                @assert isnothing(M.reconstructed_image(d,c,invalid;clock=false).image)
                @assert isnothing(M.reconstructed_image(d,c,Set([M.PROBE_LANGUAGE])).image)
            end
            got,paid=(T.parse_json(readline(stream)) for _ in 1:2)
            @assert got["kind"]=="receipt" && paid["kind"]=="settlement"
            @assert number==send["number"]==got["number"]==paid["number"]
            @assert last_ns<send["time_ns"]<got["time_ns"]<paid["time_ns"]
            last_ns=paid["time_ns"]
            current=got["value"]
            frames=Matrix{UInt8}[permutedims(reduce(hcat,UInt8.(r) for r in f)) for f in current["frame"]]
            @assert !isempty(frames) && all(f->size(f)==(64,64),frames)
            ok=!reset && first(c)!=7 && !current["full_reset"] &&
                prev["levels_completed"]==current["levels_completed"] &&
                prev["state"]==current["state"]=="NOT_FINISHED"
            if !reset
                echo=current["action_input"]
                @assert echo["id"]==first(c) && echo["data"]==filter(x->first(x)!="id",T.GeneratedRoutes.action(c))
                if limit==300 || haskey(paid["value"],"continuous")
                    @assert ok===paid["value"]["continuous"]
                end
            end
            report=hit=nothing
            if ok
                continuous+=1
                windows+=length(frames)
                if !isnothing(image)
                    sent+=1
                    after=copy(d.frame)
                    for (p,v) in M.endpoint_map(d.frame,image.forecast)
                        x,y=M.point(d.frame,p)
                        after[y+1,x+1]=v
                    end
                    hit=after==last(frames)
                    correct+=hit
                end
                D.advance!(d,T.AdjacentEffects.action_frame_diff(event,d.before,c,d.frame,frames))
                report=last(M.extend_reconstruction!(d).reports)
                @assert report.event==event && T.semantic_hash(proposal)==seal
            else
                D.begin!(d,event,last(frames))
            end
            !reset && println(sink,T.JSON.json((;event,c,ok,seal,report,hit)))
            prev=current
        end
        @assert number==limit
    finally
        close(stream)
    end
    println(T.JSON.json((;name,number,continuous,windows,sent,correct)))
    flush(stdout)
end

function run(folder,limit,out)
    ispath(out) && error("A replay needs a fresh output")
    sources=sort(filter(p->endswith(p,".jsonl.gz"),readdir(folder;join=true)))
    @assert length(sources)==25
    stream=T.CodecZlib.GzipCompressorStream(open(out,"w"))
    try
        for source in sources
            replay(source,stream,limit)
        end
    finally
        close(stream)
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        run(ARGS[1],50,ARGS[3]*"-50.gz")
        run(ARGS[2],300,ARGS[3]*"-300.gz")
        cache=N.CHANNEL[].members
        println(T.JSON.json((;cache.requested,cache.sent,cache.reused,cache.batches)))
    end
end
end
