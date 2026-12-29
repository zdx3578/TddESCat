# A second independent proof of a grandparent can appear after its child.
# Subsequent descendants retain the exact replacement proof and its time.
function correction_example(tag,at,depth,definition)
    old=key(0)
    rows=Vector{Int}[zeros(Int,depth+1)]
    for i in 1:depth
        row=copy(first(rows))
        row[1+i]=i
        push!(rows,row)
    end
    events=["$tag-$i" for i in eachindex(rows)]
    target=collect(1:length(rows))
    ports=collect(1:depth)
    prior=ports[1:end-1]
    failure=(;parent=definition,issued=at-1,settled=at,row=length(rows),event=last(events),
        expected=first(target),ports=prior,program=T.term_shape(T.revision_term(old,prior)))
    (;at,scope=tag,events,test=tag*"-test",issued=at+1,settled=at+2,old,new=T.revision_term(old,ports),
      rows,target,query=copy(first(rows)),actual=first(target),ports,phase=:before,effect=:pure,failure)
end

function replacement_lineage()
    k=T.OnlineKnowledge()
    tasks=k.constructions.method_tasks
    x=episode("first",1)
    a=T.publish_revision!(k,x,episode("second",8;op=1))
    function child(k,name,at,n,p)
        u=correction_example(name*"/a",at,n,p.definition)
        v=correction_example(name*"/b",at+5,n,p.definition)
        T.publish_revision!(k,u,v;parent=p.id)
    end
    b=child(k,"learn",20,2,a)
    @test a.status==b.status==:published
    later=episode("replacement",42)
    alternative=T.publish_revision!(k,later,episode("replacement-2",50;op=1))
    @test alternative.status===:reproved
    T.invalidate_dependents!(k.dependencies,[x.test])
    @test b.id ∉ k.dependencies.invalid
    # A proof acquired later cannot retroactively justify a prior answer.
    @test T.use_revision!(k,b.id,key(0),[1,2],3,"early",36,["before-alternative"]).status==:chronology
    c=child(k,"three",70,3,b)
    @test c.status===:published && c.generation==3
    certified=T.use_revision!(k,c.id,key(0),[1,2,3],4,"new",81,["after-alternative"])
    @test certified.status===:generated
    root=only(tasks[c.id].proofs).predecessor
    @test later.test in root.roots && x.test ∉ root.roots
    @test root.through==alternative_time(k,a.id)
    @test T.verify_revision_tasks(k)
    saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
    @test T.verify_revision_tasks(saved)
    @test child(saved,"four",90,3,b).status===:reproved
    @test T.verify_revision_tasks(saved)
    for changed in (merge(root,(;through=root.through-1)),merge(root,(;roots=String[])),
                    merge(root,(;generation=1)))
        forged=deepcopy(k)
        checks=forged.constructions.method_tasks[c.id].proofs
        checks[1]=merge(first(checks),(;predecessor=changed))
        @test_throws ErrorException T.verify_revision_tasks(forged)
    end
    T.invalidate_dependents!(k.dependencies,[later.test])
    @test issubset((a.id,b.id,c.id,certified.receipt.id),k.dependencies.invalid)
    @test T.use_revision!(k,c.id,key(0),[1,2,3],4,"new",100,["gone"]).status===:withdrawn
    fresh=T.publish_revision!(k,episode("fresh",101),episode("fresh-2",110;op=1))
    newer=child(k,"again",120,2,fresh)
    latest=child(k,"further",130,3,newer)
    @test fresh.id!=a.id && newer.id!=b.id && latest.id!=c.id && latest.definition==c.definition
    @test T.use_revision!(k,latest.id,key(0),[1,2,3],4,"new",150,["fresh-use"]).status===:generated
    @test T.use_revision!(k,c.id,key(0),[1,2,3],4,"old",150,["stale"]).status===:withdrawn
    @test T.verify_revision_tasks(k)
end
alternative_time(k,id)=last(k.constructions.method_tasks[id].proofs).rule.through

@testset "祖先晚到的替代证明逐代重证，撤回后重新构造而不复活旧授权" begin
    replacement_lineage()
    N.with_backend(N.contract()) do
        replacement_lineage()
    end
end
