# Each publication owns a dependency entry. Definitions and compiled images
# can coincide, but withdrawing one parent must never transfer its grant to an
# alias. Old receipts and the dependency record remain available to auditors.
function joint_publication_name(key,ids,version,previous)
    name=Any[key,ids,version-1]
    isnothing(previous) || push!(name,previous)
    "constructed-joint-parents1-"*semantic_hash(name)
end

function joint_publication_live(index,rule)
    (isnothing(index) || isempty(rule.effects)) && return true
    marker=typed_joint_proof(first(rule.effects))
    isnothing(marker) && return true
    (marker.owner in index.invalid || rule.id in index.invalid) && return false
    record=get(index.owners,marker.owner,nothing)
    if isnothing(record)
        # A new certificate requires its original registration. Earlier
        # checkpoints can only be checked against their recorded reads.
        startswith(marker.owner,"constructed-joint-parents1-") && return false
        return marker.certificate ∉ index.invalid && marker.definition ∉ index.invalid &&
            isdisjoint(marker.definitions,index.invalid) &&
            all(p->isdisjoint(p.output_relation.reads,index.invalid),rule.effects)
    end
    record.origin.kind==:typed_joint && record.origin.certificate==marker.certificate &&
        (isempty(index.invalid) || isdisjoint(record.reads,index.invalid))
end

joint_model_live(knowledge,model)=!hasproperty(knowledge,:dependencies) ||
    joint_publication_live(knowledge.dependencies,model.rule)

function withdraw_joint_publications!(knowledge)
    index=knowledge.dependencies
    isempty(index.invalid) && return
    problems=knowledge.constructions.joint_problems
    dropped=Set{String}()
    for (key,owner) in problems
        key==get(owner,:joint_key,nothing) || continue
        affected=intersect(owner.joint_consumers,index.invalid)
        isempty(affected) && continue
        blocked=copy(get(owner,:joint_invalid,String[]))
        for id in affected
            record=index.owners[id]
            lost=intersect(record.reads,index.invalid)
            # An explicit withdrawal of the grant alone forbids a retry of
            # the same proof. An input withdrawal permits later reconstruction.
            if !isempty(lost)
                union!(blocked,lost)
                owner.joint_retired[record.origin.ids]=(;owner=id,record.origin.certificate)
            end
            delete!(owner.joint_consumers,id)
            push!(dropped,id)
        end
        problems[key]=merge(owner,(dirty=true,joint_stamp=nothing,joint_cursor=nothing,joint_invalid=blocked))
    end
    isempty(dropped) && return
    filter!(r->r.id ∉ dropped,knowledge.rules)
    # A fresh vector tells producer_access! to remove old positional postings.
    knowledge.active=filter(m->m.rule.id ∉ dropped,knowledge.active)
    count_work!("joint_parent_withdrawals",length(dropped))
end

# Scope the role join to one confirmed observation at a time. Equal scalar
# values are never member identities. A moved member can introduce a new
# overlap or remove a previously predicted one, so compare both final
# bindings and keep them separate from the original input phase.
function joint_reopened_ports(ports,observations)
    required=BitSet()
    neighbors=[BitSet() for _ in ports]
    for o in observations
        representatives=Dict{Tuple,Int}()
        function claim!(slot,token)
            other=get!(representatives,token,slot)
            other==slot && return
            push!(neighbors[slot],other)
            push!(neighbors[other],slot)
        end
        for p in ports
            i=p.port
            operand=o.samples[i].operand
            expected,actual=o.expected[i],o.values[i]
            expected==actual || push!(required,i)
            if quantity_output(p.family)
                claim!(i,(:quantity,p.family,operand.instance))
                p.family==:count || continue
            end
            pixels=p.family==:count ? operand.support : operand
            for (x,y,_) in pixels
                claim!(i,(:before,x,y))
                p.family==:count && continue
                for (phase,value) in ((:expected,expected),(:observed,actual))
                    if p.family==:translation
                        isnothing(value) && continue
                        dx,dy=value
                        claim!(i,(phase,x+dx,y+dy))
                    else
                        claim!(i,(phase,x,y))
                    end
                end
            end
        end
    end
    pending=collect(required)
    while !isempty(pending)
        for other in neighbors[pop!(pending)]
            other in required && continue
            push!(required,other)
            push!(pending,other)
        end
    end
    required
end

function joint_condition_covers(active)
    isempty(active.counterexamples) || (active.condition.feasible && !isempty(active.condition.atoms) &&
        issubset(active.counterexamples,active.condition.excluded))
end

# A parent name is an occurrence, not merely an output definition. A
# definition may have been learned with several disjoint sets of witnesses.
function joint_parent(definition,relation,origin;references=())
    structure=relation.structure
    binding=semantic_hash([definition,structure.selectors,structure.role_layout])
    certificate=get(relation,:certificate,nothing)
    authority=if !isnothing(certificate)
        (;certificate.question,certificate.catalog,certificate.evidence_ref)
    end
    sources=get(relation,:sources,())
    occurrence=semantic_hash([binding,origin,authority,relation.reads,sources,references])
    (;definition,binding,relation,origin,occurrence,authority,sources,references)
end

function joint_parent_reads(p)
    roots=isnothing(p.authority) ? () : (p.authority.question,p.authority.catalog,p.authority.evidence_ref)
    Iterators.flatten(((p.definition,p.origin),roots,p.relation.reads,p.sources,p.references))
end

live_joint_parent(p,invalid)=isempty(invalid) || all(k->k ∉ invalid,joint_parent_reads(p))

# Only pure compiled objects are shared. The selectors and the declaration
# of each source stay outside compilation. Compare whole compiler inputs,
# including the vocabulary, even for two equal published names.
function joint_compiler_classes(choices)
    seen=Dict{String,Vector{NamedTuple}}()
    classes=Dict{String,Tuple{String,Int}}()
    for port in choices, parent in port
        expression=parent.relation.structure
        input=(;expression.definition,expression.signature,expression.library)
        alternatives=get!(Vector{NamedTuple},seen,parent.definition)
        index=findfirst(x->same_joint_definition(x,input),alternatives)
        if isnothing(index)
            push!(alternatives,input)
            index=length(alternatives)
        end
        classes[parent.occurrence]=(parent.definition,index)
    end
    classes
end

# One compiled port per event, in the original order. Names for a shared
# role come from the original interface join. Equal colours or ordinals in
# different events never give two members a common role.
function joint_source_ports(owner,trial,observation)
    sample=trial.sample
    if !isnothing(observation)
        observation.event==sample.event_id && observation.before==sample.before_id || return nothing
        return [(;operand=s.operand,value=observation.values[i],roles=()) for (i,s) in pairs(observation.samples)]
    end
    output=trial.effects
    event=sample.event_id
    roles=hasproperty(owner,:roles) ? get(owner.roles,event,nothing) : nothing
    ports=NamedTuple[]
    for (i,key) in pairs(owner.sources[event])
        found=findfirst(e->local_effect_key(e)==key,output.effects)
        isnothing(found) && return nothing
        effect=output.effects[found]
        operand=observed_port(effect,false)
        value=local_query_observation(output,effect)
        after=observed_port(effect,true)
        if effect.family==:count
            operand=merge(operand,(;support=sort(operand.support)))
            after=merge(after,(;support=sort(after.support)))
        elseif !quantity_output(effect.family)
            operand=sort(operand)
            after=sort(after)
        end
        names=isnothing(roles) ? () : (("before/"*string(roles[i][1]),operand),("after/"*string(roles[i][2]),after))
        push!(ports,(;operand,value,roles=names))
    end
    ports
end

# A successful joint image must reproduce the observed operand at this
# port. Probe the standalone mathematical image on that same operand. A
# missing read, non-singleton or unobserved answer is never a refutation.
function joint_parent_assessment(relation,trial,port,groups)
    isnothing(port.value) && return unknown_truth
    sample=trial.sample
    before_ref=sample.before_id
    history=sample.previous_actions
    operand=port.operand
    prediction=if quantity_output(relation.family)
        input=relation.family==:count ? operand.count : operand.value
        previous=numeric_previous_action(trial.action["id"],history)
        evaluate_output_image(relation,[(input,)],Tuple[],previous,before_ref)
    else
        # Use the actual component order, including the original anchor.
        bound=findfirst(s->length(s)==length(operand) && sort(s)==operand,groups)
        isnothing(bound) && return unknown_truth
        open_effect_value(relation,groups[bound],groups;before_ref,history)
    end
    isnothing(prediction) && return unknown_truth
    prediction.value==port.value ? proven : disproven
end

# A factor has one row for a port at an event, carrying the posting list
# of all parents still possible there. Joining the postings as values avoids
# multiplying equivalent definitions or independent alias proofs in GAP.
function joint_source_factor(stamp,slot,records)
    rows=Dict{String,Any}[]
    for r in records
        # Keep an empty posting as a value. Omitting this row would also
        # erase other ports' support and falsely blame them in a cut.
        row=Dict{String,Any}("event"=>r.event,"before"=>r.before,"command"=>r.command,
            "port/"*string(slot)=>r.possible)
        for (name,operand) in r.roles
            row[name]=operand
        end
        push!(rows,row)
    end
    (;ref=stamp*"/"*string(slot),complete=true,rows)
end

function joint_source_bindings(stamp,records;max_work=typemax(Int),cursor=nothing,distinct=Tuple{String,String}[])
    factors=[joint_source_factor(stamp,i,rows) for (i,rows) in pairs(records)]
    sort!(factors;by=f->length(f.rows))
    joint_bindings(factors;max_work,cursor,distinct)
end

function joint_source_masks(choices,eligible,rows)
    masks=[[BitSet() for p in port] for port in choices]
    indices=Dict(event=>i for (i,event) in pairs(eligible))
    for row in rows
        index=indices[row["event"]]
        for (slot,port) in pairs(masks), j in row["port/"*string(slot)]
            push!(port[j],index)
        end
    end
    masks
end

function joint_parent_profiles(owner,choices,eligible,trials,observed,classes)
    records=[NamedTuple[] for _ in choices]
    pending=[[Int[] for p in port] for port in choices]
    negative=[[Int[] for p in port] for port in choices]
    for (i,event) in pairs(eligible)
        trial=trials[event]
        sample=trial.sample
        ports=joint_source_ports(owner,trial,get(observed,event,nothing))
        groups=any(m->!quantity_output(m.family),owner.model.effects) ? public_components(sample.before) : ()
        for (slot,parents) in pairs(choices)
            readings=Dict{Tuple,Any}()
            possible=Int[]
            for (j,p) in pairs(parents)
                verdict=get!(readings,(p.binding,classes[p.occurrence])) do
                    count_work!("joint_parent_reads")
                    isnothing(ports) ? unknown_truth : joint_parent_assessment(p.relation,trial,ports[slot],groups)
                end
                verdict==disproven ? push!(negative[slot][j],i) : push!(possible,j)
                verdict==unknown_truth && push!(pending[slot][j],i)
            end
            roles=isnothing(ports) ? () : ports[slot].roles
            push!(records[slot],(;event,before=sample.before_id,command=trial.action,roles,possible))
        end
    end
    identities=[[p.occurrence for p in parents] for parents in choices]
    stamp=semantic_hash([TYPED_JOINT_IMAGE_VERSION,owner.ports,owner.action,identities,
        eligible,records,negative,pending,get(owner,:refinement,nothing)])
    joined=joint_source_bindings(stamp,records)
    isnothing(joined.cursor) || error("Interrupted joint source projection")
    masks=joint_source_masks(choices,eligible,joined.rows)
    unbound=setdiff(eligible,[r["event"] for r in joined.rows])
    (;stamp,masks,negative,pending,unbound,identities,eligible,joined.complete,joined.conflict,joined.remainder)
end

# A mask is an upper bound. It includes unresolved observations. A cut
# means only that this fixed source domain cannot provide enough witnesses.
# Keep the first inclusion-minimal cut and positive deletion witnesses.
function joint_source_cut(masks,selection,eligible,needed)
    # An inadequate single-port bound already supplies a minimal reason.
    for (i,j) in pairs(selection)
        if j>0 && length(masks[i][j])<needed
            return ((;slot=i,parent=j,without=1:needed),)
        end
    end
    core=findall(!iszero,selection)
    if length(core)==2
        left,right=core
        return [(;slot=i,parent=selection[i],without=first(masks[j][selection[j]],needed))
            for (i,j) in ((left,right),(right,left))]
    end
    function possible(skip)
        remaining=BitSet(eachindex(eligible))
        for i in core
            i==skip || intersect!(remaining,masks[i][selection[i]])
        end
        remaining
    end
    for i in copy(core)
        length(possible(i))<needed && filter!(!=(i),core)
    end
    [(;slot=i,parent=selection[i],without=first(possible(i),needed)) for i in core]
end

function joint_parent_cursor(stamp,position)
    state=(;stamp,position=copy(position))
    (;state,seal=semantic_hash(state))
end

# The common case is one free port and all other ports already bound.
# Intersect the bound sources once. No sorted domains, source products or
# materialized pairwise intersections are needed for the remaining choices.
function joint_sufficient_sources(left,right,needed)
    length(left)>length(right) && return joint_sufficient_sources(right,left,needed)
    length(left)>=needed || return false
    for i in left
        if i in right
            needed-=1
            needed==0 && return true
        end
    end
    false
end

function visit_bound_joint_parents!(visit::F,profiles,needed,resume,free) where {F}
    (;masks,eligible,stamp)=profiles
    selection=ones(Int,length(masks))
    selection[free]=0
    bound=nothing
    for (i,port) in pairs(masks)
        i==free && continue
        bound=isnothing(bound) ? only(port) : intersect(bound,only(port))
    end
    checked=expanded=pruned=0
    rejected=nothing
    next=nothing
    if !isnothing(bound) && length(bound)<needed
        rejected=0
        pruned=1
    else
        start=isnothing(resume) ? 1 : resume[free]
        for j in start:length(masks[free])
            checked+=1
            posting=masks[free][j]
            if isnothing(bound) ? length(posting)>=needed : joint_sufficient_sources(bound,posting,needed)
                selection[free]=j
                if !visit(selection)
                    next=joint_parent_cursor(stamp,selection)
                    break
                end
                expanded+=1
            else
                pruned+=1
                isnothing(rejected) && (rejected=j)
            end
        end
    end
    complete=isnothing(next)
    cut=if complete && !isnothing(rejected) && joint_cut_permitted(profiles)
        selection[free]=rejected
        joint_source_cut(masks,selection,eligible,needed)
    end
    joint_search_report(complete,next,checked,expanded,pruned,cut)
end

# Pruning a branch by a necessary upper bound is weaker than certifying
# it: a deletion witness must not depend on a yet unobserved operand.
joint_cut_permitted(profiles)=get(profiles,:complete,true) && isempty(get(profiles,:unbound,())) &&
    all(isempty,Iterators.flatten(get(profiles,:pending,())))

const JointParentCut=Union{Nothing,Tuple{@NamedTuple{slot::Int,parent::Int,without::UnitRange{Int}}},
    Vector{@NamedTuple{slot::Int,parent::Int,without::Vector{Int}}}}
struct JointParentSearch
    complete::Bool
    next::Union{Nothing,NamedTuple}
    checked::Int
    expanded::Int
    pruned::Int
    cut::JointParentCut
end

function joint_search_report(complete,next,checked,expanded,pruned,cut)
    count_work!("joint_parent_partial_assignments",checked)
    count_work!("joint_parent_assignments",expanded)
    count_work!("joint_parent_pruned",pruned)
    JointParentSearch(complete,next,checked,expanded,pruned,complete ? cut : nothing)
end

# Visit in original product order, after filtering by the tightest domains
# first. A continuation addresses the first unvisited full assignment. It can
# only skip a prefix if the candidate occurrences and every bound still match.
function visit_joint_parents!(visit::F,profiles,needed;cursor=nothing) where {F}
    (;masks,stamp,eligible)=profiles
    length(eligible)>=needed>=1 && !isempty(masks) || error("Invalid joint evidence threshold")
    get(profiles,:complete,true) || return joint_search_report(false,nothing,0,0,0,nothing)
    # Test each local upper bound before allocating a search frontier.
    # A missing mandatory port rules out every combination at once.
    for (i,port) in pairs(masks)
        any(m->length(m)>=needed,port) && continue
        reason=if !isempty(port) && joint_cut_permitted(profiles)
            ((;slot=i,parent=1,without=1:needed),)
        end
        return joint_search_report(true,nothing,0,0,length(port),reason)
    end
    resume=if !isnothing(cursor) && cursor.state.stamp==stamp && cursor.seal==semantic_hash(cursor.state) &&
            length(cursor.state.position)==length(masks) &&
            all(i->checkbounds(Bool,masks[i],cursor.state.position[i]),eachindex(masks))
        cursor.state.position
    end
    if count(port->length(port)!=1,masks)<=1
        free=something(findfirst(port->length(port)!=1,masks),1)
        return visit_bound_joint_parents!(visit,profiles,needed,resume,free)
    end
    rows=BitSet(eachindex(eligible))
    selection=zeros(Int,length(masks))
    cut=Ref{JointParentCut}(nothing)
    can_certify=joint_cut_permitted(profiles)
    checked,expanded,pruned=Ref(0),Ref(0),Ref(0)
    function reject!()
        pruned[]+=1
        if isnothing(cut[]) && can_certify
            cut[]=joint_source_cut(masks,selection,eligible,needed)
        end
        nothing
    end
    # A restrictive port can rule out a parent on another port even when
    # the latter has many local supports. No command products are built.
    domain=[Int[] for _ in masks]
    bound=copy(rows)
    order=sortperm(eachindex(masks);by=i->sum(length,masks[i];init=0))
    for i in order
        reachable=BitSet()
        for (j,m) in pairs(masks[i])
            if joint_sufficient_sources(m,bound,needed)
                push!(domain[i],j)
                union!(reachable,m)
            elseif length(m)<needed
                selection[i]=j
                reject!()
                selection[i]=0
            else
                # No assignment in the earlier domains can support this
                # candidate. Keep one concrete incompatible tuple, not an
                # alleged global conflict for each of the earlier ports.
                if isnothing(cut[]) && can_certify
                    witness=[isempty(d) ? 0 : first(d) for d in domain]
                    witness[i]=j
                    cut[]=joint_source_cut(masks,witness,eligible,needed)
                end
                pruned[]+=1
            end
        end
        intersect!(bound,reachable)
    end
    function descend!(slot,possible,following)::Bool
        for j in domain[slot]
            following && j<resume[slot] && continue
            checked[]+=1
            selection[slot]=j
            posting=masks[slot][j]
            if slot==1
                if joint_sufficient_sources(possible,posting,needed)
                    visit(selection) || return false
                    expanded[]+=1
                else
                    reject!()
                end
            else
                common=intersect(possible,posting)
                if length(common)<needed
                    reject!()
                elseif !descend!(slot-1,common,following && j==resume[slot])
                    return false
                end
            end
            selection[slot]=0
        end
        true
    end
    complete=length(bound)<needed || descend!(length(masks),rows,!isnothing(resume))
    next=complete ? nothing : joint_parent_cursor(stamp,selection)
    joint_search_report(complete,next,checked[],expanded[],pruned[],cut[])
end
