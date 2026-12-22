# Programs read a bound pre-intervention support or a settled command suffix.
# A hypothetical displacement is a spatial parameter, never a claim that a
# moving object traversed an intermediate cell or that a colour blocks it.
include("SupportOpenings.jl")
include("GapDimensions.jl")

struct ContrastGuard <: MotionPredicate
    op::Symbol
    shift::Pixel
    width::Int
    member::Int
    minimum::Int
    positive::Bool
    function ContrastGuard(op,shift,width,member,minimum,positive)
        temporal=op==:command_count
        spatial=op in (:entry_count,:first_contact,:landing_offsets,:corridor_offsets,:peer_edge)
        temporal || spatial || throw(ArgumentError("Unknown contrast operation"))
        shift isa Pixel && positive_integer(width) && strict_integer(member) &&
            (op==:peer_edge ? strict_integer(minimum) : positive_integer(minimum)) &&
            positive isa Bool || throw(ArgumentError("Bad contrast parameters"))
        if temporal
            shift==(0,0) && 1<=member<=6 && minimum<=width || throw(ArgumentError("Bad command suffix"))
        elseif op==:peer_edge
            width==1 && shift in FOUR_NEIGHBORS && 0<=member<=15 || throw(ArgumentError("Bad peer frame"))
        elseif op in (:landing_offsets,:corridor_offsets)
            abs(shift[1])+abs(shift[2])==1 && 0<=member<=15 && (op==:landing_offsets || width>1) ||
                throw(ArgumentError("Bad transverse placement"))
        else
            shift!=(0,0) && 0<=member<=15 && (op==:entry_count ? width==1 :
                gcd(shift...)==1 && minimum==1) || throw(ArgumentError("Bad spatial probe"))
        end
        new(op,shift,width,member,minimum,positive)
    end
end

function contrast_definition(p::ContrastGuard)
    temporal=p.op==:command_count
    code=(op=String(p.op),shift=p.shift,width=p.width,member=p.member,minimum=p.minimum,positive=p.positive)
    unit=temporal ? "command" : p.op in (:landing_offsets,:corridor_offsets) ? "placement" : "pixel"
    return DimensionDefinition(Symbol("contrast_"*semantic_hash(code)),temporal ? :history : :support,
        unit;comparison=:implies,program=code,
        frame=temporal ? :episode : :subject,uses=(:predict,:plan,:verify,:experiment))
end
predicate_record(p::ContrastGuard)=Dict("kind"=>"contrast_dimension",
    "definition"=>dimension_material(contrast_definition(p)))

guard_history_width(::MotionPredicate)=0
guard_history_width(p::HistorySuffix)=length(p.actions)
guard_history_width(::RecentAction)=1
guard_history_width(p::ContrastGuard)=p.op==:command_count ? p.width : 0
guard_history_width(p::EffectPortPredicate)=guard_history_width(p.predicate)

# An unread boundary yields no counterexample. A visible empty intersection
# yields a real zero. Coordinates are always relative to this occurrence.
function contrast_support(frame,binding)
    isnothing(binding) && return nothing
    shape=binding.support
    isempty(shape) && return nothing
    cells=Set{Pixel}()
    for (x,y,c) in shape
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==c || return nothing
        push!(cells,(x,y))
    end
    return length(cells)==length(shape) ? cells : nothing
end

function entry_profile(frame,cells,shift)
    dx,dy=shift
    result=zeros(Int,16)
    for (x,y) in cells
        u,v=x+dx,y+dy
        (u,v) in cells && continue
        checkbounds(Bool,frame,v+1,u+1) || return nothing
        pigment=frame[v+1,u+1]
        pigment<=15 || return nothing
        result[Int(pigment)+1]+=1
    end
    return result
end

function contrast_peer_profile(frame,cells,pigment)
    isnothing(cells) && return nothing
    x,y=first(cells)
    frame[y+1,x+1]==pigment || return nothing
    parts=color_components(frame,4)
    owner=parts.owner[y+1,x+1]
    length(parts.groups[owner])==length(cells) && all(t->parts.owner[t[2]+1,t[1]+1]==owner,cells) ||
        return nothing
    # Match the relative location extension of the complete component.
    # This narrower reader refuses a partial or regrouped subject.
    x0,y0=anchor(parts.groups[owner])
    points=[minimum(g) for g in parts.groups if first(g)[3]==pigment]
    return (extrema(p->p[1]-x0,points),extrema(p->p[2]-y0,points))
end

function contrast_peer_value(profile,direction)
    isnothing(profile) && return nothing
    axis=direction[1]==0 ? 2 : 1
    return profile[axis][direction[axis]>0 ? 2 : 1]
end

function contrast_measure(p,frame,binding,history)
    if p.op==:command_count
        settled_commands(history,p.width) || return nothing
        return count(i->history[i]==p.member,length(history)-p.width+1:length(history))
    end
    cells=contrast_support(frame,binding)
    isnothing(cells) && return nothing
    p.op==:peer_edge && return contrast_peer_value(contrast_peer_profile(frame,cells,p.member),p.shift)
    if p.op in (:landing_offsets,:corridor_offsets)
        profile=opening_counts(frame,cells,p.shift,p.width)
        isnothing(profile) && return nothing
        return (p.op==:landing_offsets ? profile.landing : profile.corridor)[p.member+1]
    end
    for k in 1:p.width
        profile=entry_profile(frame,cells,p.shift .* k)
        isnothing(profile) && return nothing
        count=profile[p.member+1]
        p.op==:entry_count && return count
        count>0 && return 1
    end
    return 0
end

function evaluate_predicate(p::ContrastGuard,frame,binding,delta,history)
    v=contrast_measure(p,frame,binding,history)
    isnothing(v) && return unknown_truth
    return (v>=p.minimum)==p.positive ? proven : disproven
end

# Compare only within the same full command, effect port, shape and prospective
# displacement. No pairs of examples or combinations of unrelated objects are
# generated. Unread labels stay in the original fit for later re-evaluation.
function contrast_slices(rows,chosen,actions,slot)
    groups=Dict{String,Vector{Int}}()
    for (i,trial) in enumerate(chosen)
        trial.verdict==unknown_truth && continue
        role=trial.roles[slot]
        isnothing(role.binding) && continue
        instance=role.relation_binding isa CountRelationBinding ? role.relation_binding.instance : nothing
        key=canonical_bytes((actions[i],size(rows[i].before),instance,
            sort!(shape_template(role.binding.support)),role.delta))
        push!(get!(Vector{Int},groups,key),i)
    end
    return [group for group in sort!(collect(values(groups));by=first)
        if any(i->chosen[i].verdict==proven,group) && any(i->chosen[i].verdict==disproven,group)]
end

# Emit just the observed cuts separating a positive from a negative. The
# existing hitting-set search deals with conjunctions and local alternatives.
function contrast_cuts!(accept,op,shift,width,member,counts,positive)
    known=findall(!isnothing,counts)
    isempty(known) && return
    lo,hi=extrema(counts[i] for i in known)
    lo==hi && return
    for cut in sort!(unique(Int[counts[i] for i in known if counts[i]>lo]))
        for sign in (true,false)
            passes(i)=(counts[i]>=cut)==sign
            any(i->positive[i] && passes(i),known) && any(i->!positive[i] && !passes(i),known) || continue
            p=ContrastGuard(op,shift,width,member,cut,sign)
            accept(p,counts,[isnothing(v) ? nothing : (v>=cut)==sign for v in counts])
        end
    end
end

function discover_contrasts!(emit,rule,rows,chosen,actions,slot,limits)
    omitted=contrast_ablation(limits)
    omitted===:all && return
    for group in contrast_slices(rows,chosen,actions,slot)
        roles=[chosen[i].roles[slot] for i in group]
        samples=rows[group]
        positive=[chosen[i].verdict==proven for i in group]
        ids=getproperty.(samples,:event_id)
        reads=sort!(unique([ids;getproperty.(samples,:before_id)]))
        scope=(;rule=rule.id,slot,command=actions[first(group)],phase="before")
        count_work!("contrast_groups")
        partition=ones(Int,length(samples))
        function accept(p,counts,answers)
            # Restrict the local proof to the actual read domain. Never turn
            # an unobserved cell into an additional label or a negative example.
            known=findall(!isnothing,answers)
            columns=Dict{String,Any}("subject"=>zeros(Int,length(known)),
                "measure"=>counts[known],"cut"=>answers[known],"outcome"=>positive[known])
            signature=contrast_definition(p)
            # An absent cut cannot shrink the residual opening search.
            !isnothing(omitted) && String(signature.name) in omitted && return false
            # Bind each equality class back to the input which supplied
            # each value. The successor label is never a before feature.
            inputs=[[samples[i].before_id] for i in known]
            effects=[[samples[i].before_id,ids[i]] for i in known]
            origins=Dict("subject"=>inputs,"measure"=>inputs,"cut"=>inputs,"outcome"=>effects)
            diagram=local_refinements(ids[known],columns;scope=(;scope...,definition=String(signature.name)),reads,origins)
            local_order_proof(diagram,"measure","cut").truth==proven &&
                local_order_proof(diagram,"subject","cut").truth==disproven || return false
            proof=local_order_proof(diagram,"cut","outcome")
            if length(known)==length(samples)
                classes=Dict{Tuple{Int,Bool},Int}()
                for i in eachindex(partition)
                    partition[i]=get!(classes,(partition[i],answers[i]),length(classes)+1)
                end
            end
            count_work!("contrast_cuts")
            emit(p,(;scope,ids,reads,known,positive,counts,answers,diagram,proof))
            return true
        end
        cells=[contrast_support(row.before,role.binding) for (row,role) in zip(samples,roles)]
        shift=first(roles).delta
        distance=gcd(shift...)
        direction=distance==0 ? (0,0) : div.(shift,distance)
        offsets=Pixel[FOUR_NEIGHBORS...]
        distance>0 && push!(offsets,shift)
        # Rays stop at the predicted landing. A sampled union of intersections
        # and the landing itself are separate, falsifiable questions.
        profiles=Dict{Pixel,Vector}()
        function profile(offset)
            get!(profiles,offset) do
                count_work!("contrast_entry_reads",length(samples))
                [isnothing(c) ? nothing : entry_profile(row.before,c,offset) for (row,c) in zip(samples,cells)]
            end
        end
        for offset in unique!(offsets)
            images=profile(offset)
            pigments=BitSet(k for v in images if !isnothing(v) for k in eachindex(v) if v[k]>0)
            for k in pigments
                counts=[isnothing(v) ? nothing : v[k] for v in images]
                contrast_cuts!(accept,:entry_count,offset,1,k-1,counts,positive)
            end
        end
        if distance>1
            found=[BitSet() for _ in samples]
            open=falses(length(samples))
            for step in 1:min(distance,maximum(size(first(samples).before)))
                images=profile(direction .* step)
                added=BitSet()
                for (i,v) in enumerate(images)
                    if isnothing(v)
                        open[i]=true
                    elseif !open[i]
                        for k in eachindex(v)
                            v[k]>0 && k ∉ found[i] || continue
                            push!(found[i],k)
                            push!(added,k)
                        end
                    end
                end
                all(open) && break
                # A new threshold is useful only when a new contact was seen.
                for k in added
                    counts=[k in found[i] ? 1 : open[i] ? nothing : 0 for i in eachindex(samples)]
                    contrast_cuts!(accept,:first_contact,direction,step,k-1,counts,positive)
                end
            end
        end
        opening_contrasts!(accept,samples,cells,positive,partition,direction,distance)
        # Never borrow across RESET or ACTION7. Only complete windows are
        # compared. The lag counts preserve multiplicity, unlike suffix sets.
        for width in get(limits,:history_lengths,(1,2,4))
            width>1 || continue
            valid=[settled_commands(s.previous_actions,width) for s in samples]
            history=[valid[i] ? last(s.previous_actions,width) : Int[] for (i,s) in enumerate(samples)]
            for id in sort!(unique([x for (i,v) in enumerate(history) if valid[i] for x in v]))
                counts=[valid[i] ? count(==(id),v) : nothing for (i,v) in enumerate(history)]
                contrast_cuts!(accept,:command_count,(0,0),width,id,counts,positive)
            end
        end
        gap_contrasts!(accept,samples,cells,positive,partition)
        # Refit on the actual labelled effect port. The retrieval rank and
        # its cut never qualify as evidence for a predictive condition.
        isdisjoint(partition[positive],partition[.!positive]) && continue
        basis=first(roles).binding.support
        (isempty(basis) || !allequal(last(c) for c in basis)) && continue
        pigment=Int(first(basis)[3])
        peers=[contrast_peer_profile(s.before,c,pigment) for (s,c) in zip(samples,cells)]
        count_work!("contrast_peer_profiles",length(peers))
        for direction in FOUR_NEIGHBORS
            counts=[contrast_peer_value(v,direction) for v in peers]
            contrast_cuts!(accept,:peer_edge,direction,1,pigment,counts,positive)
        end
    end
end
