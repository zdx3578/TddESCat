# Probe a new encounter using only earlier observed translations. These
# hypotheses never add pixels to the main forecast or its CAP targets.
module ContactProbes
using ..RelationalGoals: Action, Address, Evidence, Point, Record, Region, address,
                          distance, groups, motions, record
const Signature = Tuple{Action,Int,Vector{Point}}
const Site = Tuple{Action,Int,Int,Address,Address,Address,Int,Int}
struct History
    examples::Dict{Signature,Dict{Point,Vector{Int}}}
    attempted::Set{Site}
    outcomes::Dict{Record,Tuple{Int,Int}}
end
History() = History(Dict{Signature,Dict{Point,Vector{Int}}}(),Set{Site}(),Dict{Record,Tuple{Int,Int}}())
signature(command,source) = (command,source.value,source.shape)
site(command,plan) = (command,plan.moving,plan.fixed,plan.origin,plan.reference,plan.shift,plan.area,plan.size)

function remember!(book,command,frame,actual,clock,step)
    edits = [(0,edit...) for edit in actual]
    nonclock = setdiff(edits,clock)
    view = groups(frame)
    observed,_ = motions(view,frame,(;edits),nonclock)
    learned = NamedTuple[]
    for (label,shift) in observed
        source = view.sections[label]
        table = get!(Dict{Point,Vector{Int}},book.examples,signature(command,source))
        push!(get!(Vector{Int},table,shift),step)
        push!(learned,(;moving=source.value,origin=address(first(source.points)),shift=(shift[2],shift[1])))
    end
    learned
end

function propose(book,command,view,frame,forecast)
    best = nothing
    projected = copy(frame)
    for (phase,column,row,_,new) in forecast.edits
        phase==0 && (projected[row+1,column+1]=new)
    end
    for (label,source) in enumerate(view.sections)
        table = get(book.examples,signature(command,source),nothing)
        isnothing(table) && continue
        total = sum(length,values(table))
        # At most one shift can have a strict majority among observed moves.
        for (shift,history) in table
            2*length(history)>total || continue
            destination = source.points .+ shift
            all(point->checkbounds(Bool,frame,point) &&
                (frame[point]!=source.value || view.assigned[point]==label),destination) || continue
            occupied = Set(destination)
            for (other,anchor) in enumerate(view.sections)
                other==label && continue
                same = source.value==anchor.value
                identical = source.shape==anchor.shape
                mass = view.histogram[anchor.value+1]
                scarce = mass*view.palette<length(frame) && length(anchor.points)<=length(source.points)
                same || identical || scarce || continue
                before = distance(source.points,anchor.points)
                after = distance(destination,anchor.points)
                after < before && after<=1 || continue
                kind = same ? :same_value : identical ? :same_shape : :scarce
                claim = (;kind,moving=source.value,fixed=anchor.value,shift=(shift[2],shift[1]),
                         origin=address(first(source.points)),reference=address(first(anchor.points)),
                         before,after,area=length(source.points),size=length(anchor.points),mass,
                         palette=view.palette,identical,scarce)
                site(command,claim) in book.attempted && continue
                hits,errors = get(book.outcomes,record(command,claim),(0,0))
                reliability = round(Int,1000*length(history)/total*(hits+1)/(hits+errors+2))
                covered = count(in(occupied),anchor.points)
                # Prefer shared attributes before rarity and, among equal
                # readings, prefer full superposition over partial overlap.
                priority = (Int(same || identical),reliability,Int(covered==length(anchor.points)),length(history))
                if isnothing(best) || priority>best.priority
                    predicted = all(point->projected[point]==source.value,destination) &&
                        all(point->point in occupied || projected[point]!=source.value,source.points) &&
                        all(point->point in occupied || projected[point]==anchor.value,anchor.points)
                    best = (;claim...,hits,errors,history=copy(history),total,priority,covered,predicted)
                end
            end
        end
    end
    best
end

function rank(book,frame,forecasts,scores,relation)
    view = groups(frame)
    plans = [propose(book,proposal.command,view,frame,proposal) for proposal in forecasts]
    function key(index)
        score = scores[index]
        plan = plans[index]
        preference = isnothing(plan) ? (-1,0,0,0) : plan.priority
        previous = relation.plans[index]
        utility = score[4]+(isnothing(previous) ? 0 : previous.bonus)
        (score[1],score[2],preference,score[3],utility,score[5],score[6],score[7])
    end
    selected = argmax(key,eachindex(scores))
    goal = plans[selected]
    # Mark an attempted probe before dispatch, even when the outcome later
    # crosses an episode boundary. No positive or negative is learned there.
    isnothing(goal) || push!(book.attempted,site(forecasts[selected].command,goal))
    (;plans,original=relation.selected,selected)
end

function settle!(book,command,decision,frame,frames,actual,clock,step)
    learned = remember!(book,command,frame,actual,clock,step)
    goal = decision.plans[decision.selected]
    isnothing(goal) && return (;learned,observation=nothing)
    view = groups(frame)
    resolve(pair) = view.sections[view.assigned[Point(pair[2]+1,pair[1]+1)]].points
    origin = resolve(goal.origin)
    anchor = resolve(goal.reference)
    shifted = Set(origin .+ Point(goal.shift[2],goal.shift[1]))
    inspect(image) = all(point->image[point]==goal.moving,shifted) &&
        all(point->point in shifted || image[point]!=goal.moving,origin) &&
        all(point->point in shifted || image[point]==goal.fixed,anchor)
    first_hit = findfirst(inspect,frames)
    endpoint = inspect(last(frames))
    # Check only exposed reference cells. A hidden pixel cannot reveal
    # whether its underlying object survived contact.
    exposed = setdiff(anchor,shifted)
    reaction(image) = any(point->image[point]!=goal.fixed,exposed)
    later = !isnothing(first_hit) && any(reaction,view_frames(frames,first_hit+1))
    observed = !isnothing(first_hit)
    book.outcomes[record(command,goal)] = (goal.hits+observed,goal.errors+!observed)
    observation = (;first_hit,endpoint,exposed=length(exposed),later)
    (;learned,observation)
end
view_frames(frames,start) = @view frames[start:end]
end
