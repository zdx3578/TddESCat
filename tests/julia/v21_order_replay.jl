include("audit_partial_public_queries.jl")
function main_orders(public,out;guard=false)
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
    owners=Dict{Tuple,Any}()
    Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
        for k in Iterators.take(Iterators.reverse(eachindex(chosen)),6)
            ex=chosen[k]
            source=idx
            if guard
                # Same frozen population and query as direct recall. Submit
                # actual occurrences, including repeats, with the query last.
                live=T.effect_port_guard_sources([chosen[1:k-1];chosen[k+1:end];ex])
                owner=((game,"historical-order-replay"),"guard-replay",ex.sample.action)
                sorted=T.rank_guard_sources!(owners,owner...,live)
                source=T.scoped_association_index!(owners,owner...)
            else
                sorted=T.recall_associations(idx,ex)
            end
            ids=[T.association_instance(source,x) for x in sorted]
            support=T.support_features(ex.sample.before,ex.binding)
            r=T.observed_orders(ex,support)
            query(values)=T.query_orders(source.orders,[(;value=v) for v in values])
            exact=Set(x["instance"] for x in query(r).rows)
            functional=Set(x["instance"] for x in query((r.mechanism,r.condition)).rows)
            score(id)=count(h->id in get(source.inverse_features,h,()),support.hints)
            old=sort(ids;by=id->(id ∉ exact,id ∉ functional,-score(id),id))
            changed+=Int(old!=ids)
            calls+=1
            dynamic+=Int(any(!isnothing(x.value.definition.program) && x.bindings["instance"]==T.association_instance(source,ex) for x in values(source.orders.records)))
        end
    end
    T.atomic_json(T.store_path(store,"audit.json"),(;game,calls,dynamic,changed,seq,guard))
    println(game," ",calls," ",dynamic," ",changed)
    flush(stdout)
end
guard_replay=!isempty(ARGS) && first(ARGS)=="--guard"
inputs=ARGS[1+guard_replay:end]
length(inputs)>1 && !ispath(first(inputs)) || error("Expected [--guard] NEW_OUTPUT PUBLIC_DIR...")
for p in inputs[2:end]
    main_orders(p,first(inputs);guard=guard_replay)
end
