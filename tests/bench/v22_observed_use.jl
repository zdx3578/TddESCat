# The archive reader sends a prospective line followed by public windows.
# Freeze the caller before reading that second line.
using TddESCat, JSON
const T=TddESCat
const G=T.GeneratedReads
const N=T.NativeActionCategory
const A=T.AdjacentEffects

frame(x)=permutedims(reshape(hex2bytes(x),64,64))

function replay(input,out; comparison=nothing)
    k=T.OnlineKnowledge()
    d=G.History()
    reference=G.History()
    while !eof(input)
        v=JSON.parse(readline(input))
        i=v["i"]
        prior=frame(v["prior"])
        if v["reset"]
            k=T.OnlineKnowledge()
            G.begin!(d,"a"*string(i),prior)
            G.begin!(reference,d.anchor,prior)
        end
        ref="r"*string(i)
        command=Tuple(Int.(v["command"]))
        menu=collect(Int,v["menu"])
        reader=(;before=d.before,command,reads=G.source_ids(d),anchor=d.anchor,extent=size(prior))
        issue=T.freeze_search(k,(;available_actions=menu),reader,i)
        bound=isnothing(comparison) ? nothing : comparison.issue(issue,v["reset"])
        result=JSON.parse(readline(input))
        result["i"]==i || error("Shifted receipt")
        frames=frame.(result["windows"])
        delta=A.action_frame_diff(ref,d.before,command,prior,frames;menu)
        report=Ref{Any}(nothing)
        function observe(h,delta,shared,streams,actual)
            snap=(;prefix=ref,h.anchor,phase=:after,menu,generation=k.dependencies.generation,
                protection=issue.protection,permissions=issue.reads,issue.build,issue.catalog)
            use=T.ObservedRefinement(:receipt,ref,issue,h.paths,shared,streams,actual)
            delivery=T.advance_search!(k,snap,use)
            report[]=delivery.record
            isnothing(comparison) ? delivery.groups : comparison.receive(bound,use,delivery)
        end
        G.advance!(d,delta;observe)
        G.advance!(reference,delta)
        T.check_partition(d.groups,reference.groups)
        T.check_partition(d.paths,reference.paths)
        d.word_index==reference.word_index && d.words==reference.words && d.frame==reference.frame &&
            last(d.samples).words==last(reference.samples).words &&
            last(d.samples).writes==last(reference.samples).writes &&
            G.source_ids(d)==G.source_ids(reference) || error("Occurrence history changed")
        println(out,JSON.json((;i,issue,record=report[])))
    end
end

function observed_main(args)
    T.active_search_inventory()
    for mode in args[3:end]
        Base.ScopedValues.with(T.SEARCH_MODE=>T.checked_search_mode(mode)) do
            open(joinpath(args[2],mode*".jsonl"),"w") do out
                open(args[1]) do input
                    @time replay(input,out)
                end
            end
        end
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        observed_main(ARGS)
    end
end
