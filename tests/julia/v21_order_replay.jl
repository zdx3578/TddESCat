include("audit_partial_public_queries.jl")
function main_orders(public,out)
    game=pinned_source(public)
    entries=NamedTuple[]
    each_receipt(r->push!(entries,r),public,7)
    length(entries)>=2 || return
    seq=Dict(r.event["event_id"]=>i for (i,r) in enumerate(entries))
    store=T.RunStore(joinpath(out,game))
    mkpath(T.store_path(store,"learning","operations"))
    recorder=(;before_ref=last(entries).event["event_id"],store,sequence_by_event=seq)
    capture=T.OperationReceipts(recorder,ReentrantLock(),Dict(),Set())
    idx=T.AssociationIndex()
    history=Int[]
    chosen=T.AssociationExample[]
    for i in 2:length(entries)
        entry,prev=entries[i],entries[i-1]
        if entry.observation.action["id"]==0
            T.append_command_history!(history,prev,entry)
            continue
        end
        sample=T.motion_example(prev,entry;history)
        effects=T.observed_effects(prev,entry)
        supports=unique([e.before for e in effects.effects if !isempty(e.before)])
        if sample.action==6
            click=T.action_key(entry.observation.action)
            selected=T.point_component(T.public_components(sample.before),click[2:3])
            isnothing(selected) || selected in supports || push!(supports,selected)
        end
        for shape in supports
            ex=T.AssociationExample(sample,T.MotionBinding(shape,T.anchor(shape)),T.unknown_truth)
            T.index_association!(idx,ex)
            push!(chosen,ex)
        end
        T.append_command_history!(history,prev,entry)
    end
    for g in keys(idx.orders.domains)
        T.close_order_domain!(idx.orders,g...)
    end
    changed=dynamic=calls=0
    Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
        for ex in Iterators.take(Iterators.reverse(chosen),6)
            sorted=T.recall_associations(idx,ex)
            ids=[T.association_instance(idx,x) for x in sorted]
            support=T.support_features(ex.sample.before,ex.binding)
            r=T.observed_orders(ex,support)
            query(values)=T.query_orders(idx.orders,[(;value=v) for v in values])
            exact=Set(x["instance"] for x in query(r).rows)
            functional=Set(x["instance"] for x in query((r.mechanism,r.condition)).rows)
            score(id)=count(h->id in get(idx.inverse_features,h,()),support.hints)
            old=sort(ids;by=id->(id ∉ exact,id ∉ functional,-score(id),id))
            changed+=Int(old!=ids)
            calls+=1
            dynamic+=Int(any(!isnothing(x.value.definition.program) && x.bindings["instance"]==T.association_instance(idx,ex) for x in values(idx.orders.records)))
        end
    end
    T.atomic_json(T.store_path(store,"audit.json"),(;game,calls,dynamic,changed,seq))
    println(game," ",calls," ",dynamic," ",changed)
    flush(stdout)
end
length(ARGS)>1 && !ispath(first(ARGS)) || error("Expected NEW_OUTPUT PUBLIC_DIR...")
for p in ARGS[2:end]
    main_orders(p,first(ARGS))
end
