# Exercise the same indexed natural join as production, and the independent
# no-service evaluator used by offline replays.
function joint_parent_scenarios()
    event(i,ports;before=i,action=1,member=i)=
        (;event="e$i",before="b$before",command=Dict("id"=>action),possible=ports,roles=(("before/1",member),))
    left=[event(k,[1,2]) for k in 1:4]
    right=[event(1,[1]),event(2,[1];member=99),event(3,[1];action=2),event(4,[1];before=2)]
    a=T.joint_source_bindings("A",[left,right])
    @test a.complete && only(a.rows)["event"]=="e1"
    @test only(a.rows)["port/1"]==[1,2]
    closed=T.joint_source_bindings("A",[left[2:end],right[2:end]])
    @test closed.complete && isempty(closed.rows) && !isnothing(closed.conflict)
    unknown=T.joint_source_bindings("A",[[event(1,[1];member=nothing)],[event(1,[1])]])
    @test !unknown.complete && isempty(unknown.rows) && isnothing(unknown.conflict)
    tied=merge(event(1,[1]),(roles=(("before/2",1),),))
    separate=T.joint_source_bindings("A",[[left[1]],[tied]];distinct=[("before/1","before/2")])
    @test separate.complete && isempty(separate.rows) && !isnothing(separate.conflict)
    distinct=merge(tied,(roles=(("before/2",2),),))
    apart=T.joint_source_bindings("A",[[left[1]],[distinct]];distinct=[("before/1","before/2")])
    @test apart.complete && only(apart.rows)["before/2"]==2
    partial=T.joint_source_bindings("A",[left,right];max_work=2)
    @test !partial.complete && !isnothing(partial.cursor) && isnothing(partial.conflict)
    @test T.joint_source_bindings("A",[left,right];cursor=partial.cursor).rows==a.rows
    stale=T.joint_source_bindings("B",[left,right];cursor=partial.cursor)
    @test !stale.complete && stale.remainder.reason==:invalidated && isempty(stale.rows)
    stale=T.joint_source_bindings("A",[left,right[2:end]];cursor=partial.cursor)
    @test !stale.complete && stale.remainder.reason==:invalidated && isempty(stale.rows)

    facts=[Dict("event"=>"e$i","port/1"=>[1,2],"port/2"=>[i]) for i in 1:2]
    masks=T.joint_source_masks([[1,2],[1,2]],["e1","e2"],facts)
    @test masks==[[BitSet((1,2)),BitSet((1,2))],[BitSet([1]),BitSet([2])]]
    relation=(;structure=(;selectors=["s"],role_layout=nothing),reads=["event"],sources=["event"])
    first=T.joint_parent("same",relation,"origin-A")
    other=T.joint_parent("same",merge(relation,(reads=["alternative"],sources=["alternative"])),"origin-B")
    @test first.binding==other.binding && first.occurrence!=other.occurrence
    @test !T.live_joint_parent(first,Set(["event"])) && T.live_joint_parent(other,Set(["event"]))
    @test !T.live_joint_parent(other,Set(["same"]))
    derived=T.joint_parent("same",relation,"origin-A";references=["precondition"])
    @test derived.occurrence!=first.occurrence && !T.live_joint_parent(derived,Set(["precondition"]))

    index=T.DependencyIndex()
    function publish(p,previous=nothing)
        ids=(p.occurrence,"common")
        name=T.joint_publication_name("joint",ids,3,previous)
        certificate=T.semantic_hash([name,p.occurrence])
        T.register_consumer!(index,name,(;kind=:typed_joint,ids,certificate);reads=collect(T.joint_parent_reads(p)))
        joint_output=(;owner=name,certificate)
        effect=(output_relation=(structure=(;joint_output),),)
        (;id=name,effects=[effect])
    end
    old,alias=publish(first),publish(other)
    @test T.joint_publication_live(index,old) && T.joint_publication_live(index,alias)
    @test !T.joint_publication_live(T.DependencyIndex(),old)
    T.invalidate_dependents!(index,["event"])
    @test !T.joint_publication_live(index,old) && T.joint_publication_live(index,alias)
    T.invalidate_dependents!(index,["alternative"])
    @test !T.joint_publication_live(index,alias)
    delete!(index.invalid,"event")
    fresh=publish(first,T.typed_joint_proof(old.effects[1]))
    @test fresh.id!=old.id && T.joint_publication_live(index,fresh) && !T.joint_publication_live(index,old)
    # The displaced endpoint loses its predicted overlap and gains a
    # different one. A second frozen observation links slot 2 to slot 4.
    # A matching location in a different receipt, or equal meter values
    # on two unrelated instances, must not create an edge.
    ports=[(;port=i,family=f) for (i,f) in pairs((:translation,:pigment,:pigment,:count,:pigment,:measurement,:measurement))]
    function observed_slots(x,y,z,u,v)
        pixels(t)=[(t,0,1)]
        samples=[(;operand) for operand in Any[pixels(x),pixels(y),pixels(z),
            (instance="count",count=1,support=pixels(u)),pixels(v),
            (instance="a",value=2),(instance="b",value=2)]]
        (;samples,expected=Any[(1,0),2,2,1,2,1,2],values=Any[(2,0),2,2,1,2,2,2])
    end
    row=observed_slots(0,1,2,4,5)
    later=observed_slots(9,4,3,4,1)
    @test T.joint_reopened_ports(ports,[row])==BitSet([1,2,3,6])
    @test T.joint_reopened_ports(ports,[later])==BitSet([1,6])
    @test T.joint_reopened_ports(ports,[row,later])==BitSet([1,2,3,4,6])
    @test T.joint_reopened_ports(ports,[later,row])==BitSet([1,2,3,4,6])
    row.expected[1]=nothing
    @test T.joint_reopened_ports(ports,[row])==BitSet([1,3,6])

    coverage=(feasible=true,atoms=["visible"],excluded=["later"])
    @test T.joint_condition_covers((counterexamples=["later"],condition=coverage))
    @test !T.joint_condition_covers((counterexamples=["later","uncovered"],condition=coverage))
    @test !T.joint_condition_covers((counterexamples=["later"],condition=merge(coverage,(atoms=[],))))
end

function joint_parent_products(rng)
    function collectparents(profiles,needed;cursor=nothing,budget=typemax(Int))
        found=Tuple[]
        report=T.visit_joint_parents!(profiles,needed;cursor) do slots
            length(found)<budget || return false
            push!(found,Tuple(slots))
            true
        end
        found,report
    end
    separated=(stamp="separate",eligible=1:5,
        masks=[[BitSet([1,2]),BitSet([1,3])],[BitSet([4,5]),BitSet([3,5])]])
    answers,refusal=collectparents(separated,2)
    @test isempty(answers) && refusal.complete && length(refusal.cut)==2
    for n in 1:180
        count=rand(rng,2:8)
        needed=rand(rng,2:count)
        masks=[[BitSet(i for i in 1:count if rand(rng,1:5)<=4) for _ in 1:rand(rng,1:4)]
            for _ in 1:rand(rng,2:5)]
        profiles=(;stamp="domain-$n",masks,eligible=string.(1:count))
        brute=Tuple[indices for indices in Iterators.product(eachindex.(masks)...) if
            sum(all(event in masks[i][j] for (i,j) in pairs(indices)) for event in 1:count)>=needed]
        got,report=collectparents(profiles,needed)
        @test report.complete && got==brute
        if !isnothing(report.cut)
            eligible(item,event)=event in masks[item.slot][item.parent]
            @test sum(all(item->eligible(item,i),report.cut) for i in 1:count)<needed
            for removed in report.cut
                @test length(removed.without)==needed && allunique(removed.without)
                @test all(other->other==removed || all(i->eligible(other,i),removed.without),report.cut)
            end
        end
        head,early=collectparents(profiles,needed;budget=2)
        @test head==first(brute,2)
        if !early.complete
            @test isnothing(early.cut) && early.expanded==2
            more,late=collectparents(profiles,needed;cursor=early.next)
            @test late.complete && [head;more]==brute
            reopened=merge(profiles,(stamp="after-withdrawal",))
            @test first(collectparents(reopened,needed;cursor=early.next))==brute
            early.next.state.position[1]+=1
            @test first(collectparents(profiles,needed;cursor=early.next))==brute
        end
    end
end

function joint_parent_projection()
    function parent(family,origin)
        image=T.compile_relation_effect(family)
        definition=T.relation_definition(image.program,image.signature)
        structure=(;definition,image.signature,row_program=image.program,library=Dict{String,Any}[],
            selectors=String[],role_layout=nothing,input_atoms=[T.primary_output_atom(family)])
        relation=(;family,structure,image,reads=[origin],sources=[origin],
            certificate=(question="task",catalog="catalog",evidence_ref=origin))
        T.joint_parent(definition["stable_id"],relation,origin)
    end
    a,b=parent(:count,"a"),parent(:count,"b")
    c=parent(:measurement,"c")
    @test all(k->!T.live_joint_parent(a,Set([k])),values(a.authority))
    choices=[[a,b],[c]]
    classes=T.joint_compiler_classes(choices)
    @test classes[a.occurrence]==classes[b.occurrence]!=classes[c.occurrence]
    changed=deepcopy(b)
    changed.relation.structure.signature["signature_id"]="different"
    segregated=T.joint_compiler_classes([[a,changed],[c]])
    @test segregated[a.occurrence]!=segregated[changed.occurrence]
    model=(effects=[(family=:count,),(family=:measurement,)],)
    action=Dict("id"=>1)
    owner=(;model,action,ports=["quantity","meter"])
    events=string.(1:4)
    trials=Dict(k=>(;action,sample=(event_id=k,before_id="f"*k,previous_actions=[2])) for k in events)
    # The first two trials qualify. The third contradicts only port 2.
    # A missing fourth reading must survive as a possible, uncredited row.
    observed=Dict{String,NamedTuple}()
    for (i,k) in pairs(events)
        samples=[(operand=(count=i,),),(operand=(value=i+1,),)]
        values=Any[i,i==3 ? 0 : i==4 ? nothing : i+1]
        observed[k]=(;event=k,before="f"*k,samples,values)
    end
    profiles=T.joint_parent_profiles(owner,choices,events,trials,observed,classes)
    @test profiles.complete && profiles.negative==[[Int[],Int[]],[[3]]]
    @test profiles.pending==[[Int[],Int[]],[[4]]]
    @test isempty(profiles.unbound)
    @test profiles.masks==[[BitSet(1:4),BitSet(1:4)],[BitSet([1,2,4])]]
    @test isnothing(T.visit_joint_parents!(x->true,profiles,4).cut)
    partial=merge(profiles,(complete=false,))
    pending=T.visit_joint_parents!(x->error("cannot compile an incomplete binding"),partial,2)
    @test !pending.complete && isnothing(pending.cut) && isnothing(pending.next)
    fresh=T.joint_parent_profiles(owner,[[b],[c]],events,trials,observed,classes)
    @test fresh.stamp!=profiles.stamp && fresh.identities==[[b.occurrence],[c.occurrence]]
    observed["4"].values[2]=5
    decisive=T.joint_parent_profiles(owner,choices,events,trials,observed,classes)
    @test decisive.stamp!=profiles.stamp && decisive.masks==profiles.masks
    cut=only(T.visit_joint_parents!(x->true,decisive,4).cut)
    @test cut.slot==2 && cut.parent==1 && cut.without==collect(1:4)
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(cut))))==cut
    observed["3"].values[2]=4
    fixed=T.joint_parent_profiles(owner,choices,events,trials,observed,classes)
    @test fixed.stamp!=profiles.stamp && all(isempty,Iterators.flatten(fixed.negative))
    @test all(isempty,Iterators.flatten(fixed.pending))
    @test all(m->m==BitSet(1:4),Iterators.flatten(fixed.masks))
    for (data,needed,n) in ((profiles,2,2),(profiles,4,0),(fixed,4,2),(fresh,2,1))
        found=Tuple[]
        report=T.visit_joint_parents!(data,needed) do positions
            push!(found,Tuple(positions))
            true
        end
        @test report.complete && length(found)==n
    end
end
