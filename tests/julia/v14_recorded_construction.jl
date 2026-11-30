# Exercise guarded enumeration and partial incidence with checked original observations.
include("v14_recorded_click_programs.jl")

function original_construction(public,directory,total,catalog)
    game,entries=confirmed_prefix(public,total,catalog)
    frames=Dict(e.event["event_id"]=>last(e.observation.frames) for e in entries)
    pairs=[(a,b) for (a,b) in zip(entries,Iterators.drop(entries,1)) if b.observation.action["id"]!=0 &&
        T.receipt_query_boundary(a.observation,b.observation).reason==:continuous]
    examples=T.AssociationExample[]
    history=Int[]
    public_roles=T.AssociationExample[]
    for (a,b) in pairs
        outcome=T.observed_effects(a,b)
        sample=T.motion_example(a,b;history)
        push!(history,b.observation.action["id"])
        groups=T.color_components(sample.before)
        # Only roles identified by the actual command or a change inside their source support.
        for shape in groups.groups
            length(shape)*4<=length(sample.before) || continue
            selected=b.observation.action["id"]==6 && any(c->c[1:2]==(b.observation.action["x"],b.observation.action["y"]),shape)
            changed=any(c->sample.after[c[2]+1,c[1]+1]!=c[3],shape)
            selected || changed || continue
            push!(public_roles,T.AssociationExample(sample,T.MotionBinding(shape,T.anchor(shape)),
                changed ? T.proven : T.disproven))
        end
        isempty(outcome.effects) && continue
        model=T.observed_joint_model(outcome,sample.before,sample.after)
        isnothing(model) && continue
        evaluated=T.evaluate_joint_trial(model,T.PublicTrial(sample,b.observation.action,outcome))
        isnothing(evaluated) && continue
        for role in evaluated.roles
            isnothing(role.binding) || push!(examples,T.AssociationExample(sample,role.binding,evaluated.verdict))
        end
    end
    guards=0
    retained=0
    T.with_run(directory) do store
        views=NamedTuple[]
        for (role_origin,role_rows) in ((:mechanism,examples),(:public_selection_or_changed_support,public_roles)), connectivity in (4,8)
            counts=[T.observed_neighbor_counts(T.observed_relation_context(e.sample.before,e.binding,e.sample.before_id),
                connectivity) for e in role_rows]
            incidence=Dict((i,c)=>(isnothing(row) ? T.unknown_truth : row[c+1]>0 ? T.proven : T.disproven)
                for (i,row) in enumerate(counts) for c in 0:15)
            seeds=[[i] for (i,e) in enumerate(role_rows) if e.verdict==T.proven]
            view=T.relational_factors(eachindex(role_rows),0:15,incidence,seeds)
            @assert all(T.factor_incidence(view,i,c)==incidence[i,c] for i in eachindex(role_rows) for c in 0:15)
            operands=[(;event=e.sample.event_id,before=e.sample.before_id,support=e.binding.support) for e in role_rows]
            push!(views,(;role_origin,connectivity,operands,view=T.factor_certificate(view,incidence,seeds)))
        end
        T.atomic_json(joinpath(directory,"recorded-factors.json"),views)
        for action in unique(b.observation.action for (a,b) in pairs)
            rows=[(id=b.event["event_id"],before=a.event["event_id"],prev=a.observation.action["id"]) for (a,b) in pairs
                if b.observation.action==action && a.observation.action["id"]!=0]
            length(rows)>=4 || continue
            pool=T.RecentAction.(sort!(unique(r.prev for r in rows)))
            length(pool)>1 || continue
            masks=Set{Tuple}()
            for cell in CartesianIndices(frames[first(rows).before])
                mask=Tuple(frames[r.before][cell]!=frames[r.id][cell] for r in rows)
                all(mask) || !any(mask) || mask in masks || begin
                    push!(masks,mask)
                    x,y=cell[2]-1,cell[1]-1
                    query_scope=(;kind="public_pixel_changed",x,y,action)
                    evaluate=(p,i)->T.evaluate_predicate(p,frames[rows[i].before],nothing,(0,0),[rows[i].prev])
                    frontier=nothing
                    for cutoff in (length(rows)-1,length(rows))
                        ids=[r.id for r in rows[1:cutoff]]
                        observed=collect(mask[1:cutoff])
                        yes,no=findall(identity,observed),findall(!,observed)
                        (isempty(yes) || isempty(no)) && continue
                        result=T.search_guards(ids,yes,no,pool,evaluate;frontier,max_work=1,
                            query_scope,keep_frontier=true,local_scopes=false)
                        while !result.complete
                            result=T.search_guards(ids,yes,no,pool,evaluate;frontier=result.frontier,max_work=1,
                                query_scope,keep_frontier=true,local_scopes=false)
                        end
                        retained+=result.feasible
                        frontier=result.frontier
                        guards+=1
                    end
                end
            end
        end
        previous=nothing
        prior_regions=nothing
        knowledge=T.OnlineKnowledge()
        for (i,e) in enumerate(entries)
            view=T.receipt_regions(e;previous,previous_regions=prior_regions)
            T.publish_receipt_regions!(knowledge,store,e,view)
            written=T.read_json(joinpath(directory,"grounding",e.event["event_id"]*".json"))
            @assert all(T.recover_public_frame(store,g["shared_frame"])==f for (f,g) in zip(e.observation.frames,written["frames"]))
            previous=e;prior_regions=view
            body=T.read_blob(T.RunStore(public),e.event["response_blob"])
            for _ in 1:2
                encoded=T.write_cognitive_owner(store,body)
                @assert T.read_cognitive_owner(store,T.parse_json(T.JSON.json(encoded)))==body
            end
        end
    end
    return (;game,receipts=length(entries),roles=length(examples),guards,retained)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=3 || error("Expected audit root, prefix length and original public receipt directories")
    out=abspath(ARGS[1]); total=parse(Int,ARGS[2])
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    for directory in ARGS[3:end]
        game=T.read_json(joinpath(directory,"arc-source.json"))["game_id"]
        println(T.JSON.json(original_construction(directory,joinpath(out,game),total,catalog)))
    end
end
