# Different measured click positions may name one action. This is a candidate
# for an experiment. It never creates a control grant, an unmeasured action or
# a new entry in the exact-command changelog.
function binding_center(cells)
    a,b=extrema(first,cells)
    c,d=extrema(last,cells)
    argmin(p->((2p[1]-a-b)^2+(2p[2]-c-d)^2,p),cells)
end

function binding_signature(rule)
    a=zeros(Int,length(rule.sites))
    b=similar(a)
    for (i,block) in pairs(rule.map.blocks)
        a[block.sources].=i
        b[block.targets].=i
    end
    (;left=a,right=b)
end

# A native projection can order its edges and name quotient classes freely.
# Check completeness by cardinality and distinctness, without constructing a
# second product. On the equalizer of the whole assignment the coequalizer
# classes of p and invperm(move) ∘ q are precisely the input classes.
function binding_commutes(reply,signature)
    isnothing(reply) && return false
    all(k->hasproperty(reply,k) && getproperty(reply,k) isa Vector{Int},
        (:left,:right,:agreement,:classes)) || return false
    (;left,right,agreement,classes)=reply
    n=length(signature.left)
    length(agreement)==n==length(classes) && isperm(agreement) || return false
    k=maximum(signature.left)
    names=zeros(Int,k)
    counts=zeros(Int,k)
    for i in 1:n
        label=signature.left[i]
        counts[label]+=1
        1<=classes[i]<=k || return false
        names[label] in (0,classes[i]) || return false
        names[label]=classes[i]
    end
    isperm(names) && length(left)==length(right)==sum(abs2,counts) || return false
    seen=Set{Tuple{Int,Int}}()
    for (i,j) in zip(left,right)
        1<=i<=n && 1<=j<=n && signature.left[i]==signature.right[j] || return false
        (i,j) in seen && return false
        push!(seen,(i,j))
    end
    true
end

function binding_candidate(history,frame,button,command,indices)
    raw=transfer_recover(history,command,indices)
    transfer_form(raw,frame) || return :incompatible_motion
    extended=transfer_complete(history,frame,(;rule=raw,button,indices))
    isnothing(extended) && return :replay_failed
    (;groups,move)=extended
    active=Set(Iterators.flatten(groups))
    isdisjoint(active,button.cells) || return :trigger_overlap
    # A subdivision can add an invisible member. Keep every measured
    # alternative in the extended domain, not only the short displacements.
    rule=if length(groups)==length(raw.members)
        raw
    else
        sites=first.(groups)
        for g in groups[length(raw.members)+1:end], p in g
            if haskey(history.leader,p) && history.pieces[history.leader[p]]!=g
                return :partition_conflict
            end
        end
        bound=evidence_counts(sites,groups,history,indices)
        blocks=signature_blocks(bound.input,bound.output)
        isnothing(blocks) && return :unbalanced
        price=sum(i->squared_distance(sites[i],sites[move[i]]),eachindex(move))
        map=PositionMap(blocks,last(bound.counts),move,directed_cycles(move),price,:subdivision)
        motion_rule(nothing,command,sites,groups,map,indices,bound.counts,nothing)
    end
    isnothing(rule.structure.first_conflict) || return :transport_conflict
    signature=binding_signature(rule)
    signature.left==signature.right[move] || return :unexplained_assignment
    basis=(;raw.map.move,raw.map.cost,raw.map.preference,alternatives=string(raw.map.alternatives))
    (;rule,basis,active,signature)
end

# An operator's complement in the joint domain is claimed to be fixed.
# A non-identity endpoint there is a counterexample, even when the operator's
# own moved pixels are correct. Preserve unrelated operators and exact rows.
function binding_conflicts(exact,items,history)
    conflicts=Dict{Int,NamedTuple}()
    owners=Dict{Command,Int}()
    controls=Dict{Address,Int}()
    roles=Dict{Address,Vector{Int}}()
    function block(i,reason,witness)
        i==0 || get!(conflicts,i,(;reason,witness))
    end
    for (i,item) in pairs(items)
        for key in item.aliases
            j=get!(owners,key,i)
            if i!=j
                block(i,:aliased_twice,key)
                block(j,:aliased_twice,key)
            end
        end
        for p in item.button
            controls[p]=i
        end
    end
    function register(i,rule)
        for group in rule.members,p in group
            if haskey(controls,p)
                block(controls[p],:trigger_overlap,p)
                block(i,:trigger_overlap,p)
            end
            for j in get!(Vector{Int},roles,p)
                if i!=0 && j!=0 && !any(==(group),items[j].rule.members)
                    block(i,:member_overlap,p)
                    block(j,:member_overlap,p)
                end
            end
            push!(roles[p],i)
        end
    end
    for rule in exact.rules
        register(0,rule)
    end
    for (i,item) in pairs(items)
        register(i,item.rule)
    end
    function fixed(i,rule,active)
        for t in rule.sources, edit in history.events[t].change.endpoint
            p=edit[1:2]
            (p in active || !haskey(roles,p)) && continue
            for j in roles[p]
                # An exact rule subsumed by a larger rule is replaced as a
                # unit. Never discard the independent obligations of a peer.
                i==0 && j==get(owners,rule.command,0) && continue
                witness=(;event=history.events[t].change.event,p)
                block(i,:fixed_changed,witness)
                block(j,:fixed_changed,witness)
            end
        end
    end
    for rule in exact.rules
        fixed(0,rule,Set(Iterators.flatten(rule.members)))
    end
    for (i,item) in pairs(items)
        fixed(i,item.rule,item.active)
    end
    conflicts
end

function shared_binding_model(history,frame,menu,bindings,exact;
        invalid=Set{String}(),binding_proof=nothing,coordinates=Dict{Command,Command}(),
        proof_work=2_000_000,repeated=false)
    certified=NamedTuple[]
    rejected=NamedTuple[]
    tested=reads=pairs_tested=queries=cache_hits=product=scope_hits=0
    function finish(model)
        work=(;tested,reads,pairs=pairs_tested,queries,cache_hits,product,scope_hits)
        merge(model,(;certified,rejected,work))
    end
    6 in menu && length(history.events)>1 && (repeated || length(history.commands)>1) || return finish(exact)
    if !isnothing(history.previous) && history.previous!=frame
        push!(rejected,(;reason=:stale_frame))
        return finish(exact)
    end
    if !isempty(invalid) && any(e->e.change.event in invalid || e.change.before in invalid,history.events)
        empty!(history.shared_scopes)
        push!(rejected,(;reason=:withdrawn))
        return finish(exact)
    end
    # Project only through a measured click on the current control. A hole
    # in its coordinate projections is included in training but never issued.
    seeds=Set{Command}()
    active=0
    for (cmd,seen) in history.moved
        first(cmd)==6 && !isempty(seen) && !haskey(history.leader,cmd[2:3]) || continue
        active+=1
        representative=get(coordinates,cmd,cmd)
        representative in bindings && push!(seeds,representative)
    end
    (active>1 || (repeated && active==1)) && !isempty(seeds) || return finish(exact)
    items=NamedTuple[]
    visited=Set{Address}()
    clicks=sort!([c for c in keys(history.commands) if first(c)==6])
    for representative in sort!(collect(seeds))
        p=representative[2:3]
        p in visited && continue
        button=transfer_button(frame,p)
        isnothing(button) && continue
        union!(visited,button.cells)
        tested+=1
        any(q->haskey(history.leader,q),button.cells) && continue
        binding_center(button.cells)==p || continue
        xs=Set(first.(button.cells))
        ys=Set(last.(button.cells))
        aliases=filter(c->c[2] in xs && c[3] in ys,clicks)
        # A single measured member can retain its exact key. Requiring a
        # genuinely different input distinguishes it from a duplicated sample.
        singleton=repeated && length(aliases)==1 && only(aliases)!=representative
        length(aliases)>1 || singleton || continue
        indices=sort!([i for c in aliases for i in history.commands[c]])
        singleton && length(indices)<2 && continue
        sources=String[history.events[i].change.event for i in indices]
        reads+=length(indices)
        reject(code) = push!(rejected,(;reason=code,representative,sources))
        if any(c->haskey(history.rules,c) && !isnothing(history.rules[c].guard),aliases)
            reject(:guarded_alias)
            continue
        end
        command=representative
        if representative ∉ aliases
            authorized=filter(c->get(coordinates,c,nothing)==representative && c[2:3] in button.cells,aliases)
            if isempty(authorized)
                reject(:no_measured_binding)
                continue
            end
            command=first(authorized)
        end
        # New endpoint evidence clears the cache before indexing. On a hold,
        # re-collect the complete click class first. A no-op inside it adds
        # an index and must be examined as negative evidence immediately.
        cached=get(history.shared_scopes,command,nothing)
        if !isnothing(cached) && cached.indices==indices && cached.button==button.cells
            scoped=cached.scoped
            scope_hits+=1
        else
            delete!(history.shared_scopes,command)
            if any(t->6 ∉ history.events[t].menu,indices) || transfer_sources(history,button)!=indices
                reject(:incompatible_click)
                continue
            end
            scoped=binding_candidate(history,frame,button,command,indices)
            if scoped isa Symbol
                reject(scoped)
                continue
            end
            if singleton
                initial=history.events[first(indices)].frame
                any(i->any(p->pixel(history.events[i].frame,p)!=pixel(initial,p),scoped.rule.sites),
                    @view(indices[2:end])) || (reject(:repeated_input); continue)
            end
            history.shared_scopes[command]=(;indices,button=button.cells,scoped)
        end
        if any(c->c[2:3] in scoped.active,aliases) ||
           any(r->r.command in aliases && !issubset(r.members,scoped.rule.members),exact.rules)
            reject(:lost_members)
            continue
        end
        mode=command==representative ? :representative : :coordinate
        push!(items,merge(scoped,(;representative,command,mode,button=button.cells,aliases,sources)))
    end
    isempty(items) && return finish(exact)
    conflicts=binding_conflicts(exact,items,history)
    memo=Dict{NamedTuple,Bool}()
    covered=Set{Command}()
    rules=MotionRule[]
    for (i,item) in pairs(items)
        (;command,aliases,rule,basis,signature,representative,button,sources,mode)=item
        if haskey(conflicts,i)
            push!(rejected,merge((;command,sources),conflicts[i]))
            continue
        end
        n=length(rule.sites)
        links=sum(b->length(b.sources)^2,rule.map.blocks)
        pairs_tested+=links
        if !isnothing(binding_proof)
            key=(;rule.map.move,signature.left,signature.right)
            if haskey(memo,key)
                cache_hits+=1
            elseif n^2>proof_work-product
                push!(rejected,(;reason=:proof_budget,command,sources))
                continue
            else
                product+=n^2
                queries+=1
                reply=binding_proof(copy(key.move),copy(key.left),copy(key.right))
                memo[key]=binding_commutes(reply,signature)
            end
            if !memo[key]
                push!(rejected,(;reason=:proof_conflict,command,sources))
                continue
            end
        end
        proof=(;method=isnothing(binding_proof) ? :direct : :callback,
            pairs=links,agreement=n,classes=maximum(signature.left))
        claim=(;command,representative,mode,button,aliases,sources,basis,proof)
        length(aliases)==1 && (claim=merge(claim,(;evidence=:repeated_coordinate)))
        push!(certified,claim)
        push!(rules,rule)
        union!(covered,aliases)
    end
    isempty(certified) && return finish(exact)
    append!(rules,[r for r in exact.rules if r.command ∉ covered])
    sort!(rules;by=r->r.command)
    points=Dict(first(g)=>g for r in rules for g in r.members)
    finish(common_action_domain(rules,points))
end
