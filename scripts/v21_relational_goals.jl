# Public geometry is a source of testable search preferences. A region has
# no persistent identity, and its translation is a hypothesis, not a label.
module RelationalGoals
const Point = CartesianIndex{2}
const Action = NTuple{3,Int}
const Record = Tuple{Action,Symbol,Int,Int,Int,Int}
# A completed address is remembered within this level independently of
# the command that reached it. Counts include unsuccessful attempts.
const Address = NTuple{2,Int}
const Achievement = Tuple{Symbol,Int,Int,Address,Address,Int,Int}
struct Evidence
    trials::Dict{Record,Tuple{Int,Int}}
    achieved::Set{Achievement}
end
Evidence() = Evidence(Dict{Record,Tuple{Int,Int}}(),Set{Achievement}())
const Directions = (Point(1,0),Point(-1,0),Point(0,1),Point(0,-1))

struct Region
    value::Int
    points::Vector{Point}
    shape::Vector{Point}
end

function groups(frame)
    histogram = zeros(Int,256)
    assigned = zeros(Int,size(frame))
    sections = Region[]
    for seed in CartesianIndices(frame)
        assigned[seed] == 0 || continue
        label = length(sections)+1
        assigned[seed] = label
        value = frame[seed]
        points = Point[seed]
        for point in points, direction in Directions
            near = point+direction
            if checkbounds(Bool,frame,near) && assigned[near]==0 && frame[near]==value
                push!(points,near)
                assigned[near] = label
            end
        end
        sort!(points)
        histogram[Int(value)+1] += length(points)
        push!(sections,Region(value,points,points .- seed))
    end
    (;sections,assigned,histogram,palette=count(!iszero,histogram))
end

# Equal loss and gain plus integral centroid displacement propose a translation.
# Require the entire visible footprint, including any retained overlap, to fit.
function motions(view,frame,forecast,target)
    losses = Dict{Int,Vector{Point}}()
    gains = Dict{Int,Vector{Point}}()
    projected = copy(frame)
    for (phase,column,row,old,new) in forecast.edits
        phase==0 || continue
        point = Point(row+1,column+1)
        frame[point]==old && projected[point]==old || error("unbound relation forecast")
        projected[point] = new
        push!(get!(Vector{Point},losses,old),point)
        push!(get!(Vector{Point},gains,new),point)
    end
    distinct = Set(Point(edit[3]+1,edit[2]+1) for edit in target)
    result = Tuple{Int,Point}[]
    for value in sort!(collect(keys(losses)))
        haskey(gains,value) || continue
        lost, gained = losses[value],gains[value]
        length(lost)==length(gained) || continue
        label = view.assigned[first(lost)]
        all(point->view.assigned[point]==label,lost) || continue
        any(in(distinct),gained) || continue
        source = view.sections[label]
        area = length(source.points)
        delta = sum(gained)-sum(lost)
        all(amount->rem(amount,area)==0,Tuple(delta)) || continue
        shift = Point(div(delta[1],area),div(delta[2],area))
        shift == Point(0,0) && continue
        all(source.points) do point
            next = point+shift
            checkbounds(Bool,frame,next) && projected[next]==value &&
                (frame[next]!=value || view.assigned[next]==label)
        end || continue
        push!(result,(label,shift))
    end
    result,projected
end

distance(first,second) = minimum(abs(left[1]-right[1])+abs(left[2]-right[2])
    for left in first for right in second)
address(point) = (point[2]-1,point[1]-1)
record(command,goal) = (command,goal.kind,goal.moving,goal.fixed,goal.shift...)

achievement(goal) = (goal.kind,goal.moving,goal.fixed,goal.origin .+ goal.shift,
                     goal.reference,goal.area,goal.size)

function proposal(book,command,view,frame,forecast,target)
    isempty(target) && return nothing
    candidates, projected = motions(view,frame,forecast,target)
    best = nothing
    for (label,shift) in candidates
        source = view.sections[label]
        destination = source.points .+ shift
        occupied = Set(destination)
        for (other,anchor) in enumerate(view.sections)
            label==other && continue
            same = source.value==anchor.value
            identical = source.shape==anchor.shape
            mass = view.histogram[anchor.value+1]
            scarce = mass*view.palette<length(frame) && length(anchor.points)<=length(source.points)
            same || identical || scarce || continue
            # Pixels of the stationary reference may be overwritten only
            # inside the proposed footprint. Any other movement invalidates it.
            all(point->point in occupied || projected[point]==anchor.value,anchor.points) || continue
            before = distance(source.points,anchor.points)
            after = distance(destination,anchor.points)
            after < before || continue
            kind = same ? :same_value : identical ? :same_shape : :scarce
            claim = (;kind,moving=source.value,fixed=anchor.value,shift=(shift[2],shift[1]),
                      origin=address(first(source.points)),reference=address(first(anchor.points)),
                      before,after,area=length(source.points),size=length(anchor.points),mass,
                      palette=view.palette,identical,scarce)
            hits,errors = get(book.trials,record(command,claim),(0,0))
            fresh = achievement(claim) ∉ book.achieved
            # Reward the fraction of the remaining separation removed. Use a
            # beta-binomial posterior mean as a search weight only.
            bonus = fresh ? round(Int,1000*(hits+1)/(hits+errors+2)*log((before+1)/(after+1))) : 0
            if isnothing(best) || bonus>best.bonus
                best = (;claim...,hits,errors,fresh,bonus)
            end
        end
    end
    best
end

function rank(book,frame,forecasts,targets,scores)
    view = groups(frame)
    plans = [proposal(book,forecast.command,view,frame,forecast,targets[index])
             for (index,forecast) in enumerate(forecasts)]
    adjusted = [Base.setindex(score,score[4]+(isnothing(plan) ? 0 : plan.bonus),4)
                for (score,plan) in zip(scores,plans)]
    (;plans,original=argmax(scores),selected=argmax(adjusted))
end

function settle!(book,command,decision,frame,actual)
    goal = decision.plans[decision.selected]
    isnothing(goal) && return nothing
    view = groups(frame)
    resolve(pair) = view.sections[view.assigned[Point(pair[2]+1,pair[1]+1)]].points
    origin = resolve(goal.origin)
    anchor = resolve(goal.reference)
    shifted = Set(origin .+ Point(goal.shift[2],goal.shift[1]))
    arrived = all(point->actual[point]==goal.moving,shifted)
    departed = all(point->point in shifted || actual[point]!=goal.moving,origin)
    retained = all(point->point in shifted || actual[point]==goal.fixed,anchor)
    hit = arrived && departed && retained
    key = record(command,goal)
    book.trials[key] = (goal.hits+hit,goal.errors+!hit)
    hit && push!(book.achieved,achievement(goal))
    (;arrived,departed,retained,hit)
end
end
