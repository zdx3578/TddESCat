# Historical prefixes only. Never issue an action. The target game is held
# out of every library even if an older session of it exists in training.
include("v21_role_transitions.jl")

function revision_fold(io,public,limit,sources)
    game=pinned_source(public)
    rows=Iterators.flatten(s.rows for s in sources if T.order_game(s.game)!=T.order_game(game))
    init=@timed T.revision_study(T.transition_library(game,rows))
    study=init.value
    function emit(kind,value,t)
        price=(elapsed_ns=T.compression_ns(t),allocated=t.bytes)
        println(io,T.JSON.json((;kind,value,price)))
        flush(io)
    end
    emit(:library,(;study.upstream.manifest,study.program),init)
    function propose(state,packet)
        t=@timed T.revision_trial!(study,state,packet)
        emit(:before,t.value,t)
        return t.value
    end
    function receive(state,offer,packet,receipt)
        t=@timed T.revision_paid!(study,state,offer,receipt)
        emit(:after,t.value,t)
    end
    summary=transition_trace(public,limit;propose,receive)
    isempty(study.pending) && isempty(study.upstream.pending) &&
        length(study.payments)==summary.actions==length(study.upstream.payments) || error("Unpaid comparisons")
    println(T.JSON.json((;summary...,retired=length(study.upstream.retired))))
    flush(stdout)
end

function revision_folds(out,spec)
    plan=T.read_json(spec)
    training,targets=plan["training"],plan["targets"]
    fit,limit,after=plan["fit_until"],plan["limit"],plan["after"]
    !ispath(out) && length(training)>1 && !isempty(targets) && 0<fit<=after<limit &&
        allunique(T.order_game.(pinned_source.(training))) && allunique(T.order_game.(pinned_source.(targets))) ||
        error("Expected separate sources, fresh output and ordered cutoffs")
    collection=@timed [transition_training(p,fit) for p in training]
    open(out,"w") do io
        println(io,T.JSON.json((;kind=:training,version=1,plan=T.content_hash(read(spec)),
            elapsed_ns=T.compression_ns(collection),allocated=collection.bytes)))
        for public in targets
            revision_fold(io,public,limit,collection.value)
        end
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && revision_folds(ARGS...)
