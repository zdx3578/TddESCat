# Whole ports have no inverse click search. Their keys are words of
# (program, observed value) in root order. Each terminal is the complete
# success/refutation pair of ONE word, irrespective of suffix sharing.
const TrialCounts=Tuple{Int,Int}
const no_trial=(0,0)
mutable struct TrialNode
    const trial::TrialCounts
    const size::Int
    const edges::Vector{Tuple{Int,TrialNode}}
end
const TrialEdges=Vector{Tuple{Int,TrialNode}}
trial_size(node)=isnothing(node) ? 0 : node.size
function trial_node(trial,edges)
    size=Int(trial!=no_trial)
    for (_,child) in edges
        size=Base.checked_add(size,child.size)
    end
    TrialNode(trial,size,edges)
end
function trial_child(node,letter)
    edges=node.edges
    i=searchsortedfirst(edges,letter;by=x->x isa Int ? x : first(x))
    i<=length(edges) && first(edges[i])==letter ? last(edges[i]) : nothing
end

# Memoization has the lifetime of one receipt, not the lifetime of the
# game. Previously settled subgraphs are never modified by a new trial.
struct TrialUnion
    distinct::Dict{Tuple{TrialCounts,TrialEdges},TrialNode}
    sums::Dict{Tuple{TrialNode,TrialNode},TrialNode}
end
TrialUnion()=TrialUnion(Dict(),Dict())
function intern_trial!(work,trial,edges)
    get!(work.distinct,(trial,edges)) do
        trial_node(trial,edges)
    end
end
function merge_trials!(work,a::TrialNode,b::TrialNode)
    get!(work.sums,(a,b)) do
        edges=TrialEdges()
        i=j=1
        while i<=length(a.edges) || j<=length(b.edges)
            if j>length(b.edges) || i<=length(a.edges) && a.edges[i][1]<b.edges[j][1]
                push!(edges,a.edges[i])
                i+=1
            elseif i>length(a.edges) || b.edges[j][1]<a.edges[i][1]
                push!(edges,b.edges[j])
                j+=1
            else
                push!(edges,(a.edges[i][1],merge_trials!(work,a.edges[i][2],b.edges[j][2])))
                i+=1
                j+=1
            end
        end
        totals=map(Base.checked_add,a.trial,b.trial)
        intern_trial!(work,totals,edges)
    end
end

mutable struct QuotientTrials
    flat::Dict{Any,TrialCounts}
    alphabet::Dict{Tuple,Int}
    roots::Dict{Tuple,TrialNode}
    words::Int
end
QuotientTrials()=QuotientTrials(Dict(),Dict(),Dict(),0)
Base.length(db::QuotientTrials)=Base.checked_add(length(db.flat),db.words)
Base.isempty(db::QuotientTrials)=isempty(db.flat) && isempty(db.roots)
point_trials(db)=db
point_trials(db::QuotientTrials)=db.flat
function replace_trials!(db,key,node)
    db.words=Base.checked_add(db.words-trial_size(get(db.roots,key,nothing)),node.size)
    db.roots[key]=node
end
function port_word(key)
    key isa Tuple && length(key) in (2,3) || return nothing
    outer,relative=length(key)==2 ? key : (key,nothing)
    outer isa Tuple && length(outer)==3 || return nothing
    scope,observed,binding=outer
    scope isa Tuple && length(scope)==4 && scope[2]===:port || return nothing
    input,reference,programs,values,answer=binding
    length(programs)==length(values) || error("Unaligned program and reading")
    (scope,observed,relative,input,reference,only(answer)),zip(programs,values)
end
function Base.get(db::QuotientTrials,key,default)
    parts=port_word(key)
    isnothing(parts) && return get(db.flat,key,default)
    header,letters=parts
    node=get(db.roots,header,nothing)
    isnothing(node) && return default
    for letter in letters
        node=trial_child(node,get(db.alphabet,letter,0))
        isnothing(node) && return default
    end
    node.trial==no_trial ? default : node.trial
end
function Base.getindex(db::QuotientTrials,key)
    result=get(db,key,nothing)
    isnothing(result) && throw(KeyError(key))
    result
end
function Base.setindex!(db::QuotientTrials,value,key)
    parts=port_word(key)
    if isnothing(parts)
        db.flat[key]=value
    else
        # Explicit single-rule consumers may still write a port trial.
        header,letters=parts
        delta=value .- get(db,key,no_trial)
        all(>=(0),delta) && value!=no_trial || error("Rewritten port trial")
        delta==no_trial && return db
        branch=trial_node(delta,TrialEdges())
        for letter in reverse(collect(letters))
            id=get!(db.alphabet,letter,length(db.alphabet)+1)
            branch=trial_node(no_trial,TrialEdges([(id,branch)]))
        end
        prior=get(db.roots,header,nothing)
        replace_trials!(db,header,isnothing(prior) ? branch : merge_trials!(TrialUnion(),prior,branch))
    end
    db
end
