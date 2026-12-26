# Read exactly one public receipt, expose proposed permutations for this
# prefix, then accept forecast requests until another receipt is supplied.
# The actor has no history file, game key, solver trace or progress label.
module ControlCapExport

using TddESCat, JSON, SHA

const A = TddESCat.AdjacentEffects
const C = TddESCat.CommonControl
const Image = Matrix{UInt8}
const Point = A.Address

Base.@kwdef mutable struct Context
    history::A.CommonHistory = A.CommonHistory()
    menu::Vector{Int} = Int[]
    previous::Int = -1
    screen::Image = zeros(UInt8, 0, 0)
    models::Dict{String,NamedTuple} = Dict{String,NamedTuple}()
end

function candidate(history, groups, move, rule, indices, button=Point[])
    aliases=sort!(unique([history.events[i].change.command for i in indices]))
    (;groups,move,rule,indices,button,aliases,command=first(aliases))
end

function exact_rules(history,image,menu)
    result=NamedTuple[]
    for rule in A.common_model(history,image,menu).rules
        first(rule.command) in 1:6 && isnothing(rule.guard) || continue
        length(rule.sources)>=2 && !isempty(rule.map.move) || continue
        isnothing(rule.structure.first_conflict) || continue
        A.transfer_replay_matches(history,rule.members,rule.map.move,rule.sources) || continue
        push!(result,candidate(history,rule.members,rule.map.move,rule,rule.sources))
    end
    result
end

function pooled_rules(history,image,menu,exact)
    6 in menu || return exact
    result=NamedTuple[]
    covered=Set{A.Command}()
    visited=Set{Point}()
    # All observed clicks, even when each individual command occurred only
    # once. A contradictory click in the receptive region cancels pooling.
    for cmd in sort!(collect(keys(history.commands)))
        first(cmd)==6 && cmd[2:3] ∉ visited || continue
        any(i->!isempty(history.events[i].change.endpoint),history.commands[cmd]) || continue
        button=A.transfer_button(image,cmd[2:3])
        isnothing(button) && continue
        union!(visited,button.cells)
        scope=A.transfer_scope(history,image,button)
        isnothing(scope) && continue
        extended=A.transfer_complete(history,image,scope)
        isnothing(extended) && continue
        op=candidate(history,extended.groups,extended.move,scope.rule,scope.indices,button.cells)
        # A single historical command must not denote two pooled operations.
        isdisjoint(covered,op.aliases) || return exact
        union!(covered,op.aliases)
        push!(result,op)
    end
    append!(result,[op for op in exact if op.command ∉ covered])
    sort!(result;by=op->op.command)
end

labels(history,indices)=[parse(Int,history.events[i].change.event) for i in indices]
unsupported(code; detail=nothing)=(;status=code,detail)

function compile!(context,tag,actions)
    isempty(actions) && return unsupported(:no_operator)
    history,image=context.history,context.screen
    pieces=Dict{Point,Vector{Point}}()
    for op in actions, g in op.groups, p in g
        get!(pieces,p,g)==g || return unsupported(:member_conflict;detail=p)
    end
    members=sort!(unique!(collect(values(pieces)));by=first)
    sites=first.(members)
    indices=Dict(p=>k for (k,p) in pairs(sites))
    all(g->all(p->A.pixel(image,p)==A.pixel(image,first(g)),g),members) ||
        return unsupported(:split_member)
    rules=NamedTuple[]
    maps=NamedTuple[]
    operations=NamedTuple[]
    for op in actions
        bindings=[indices[first(g)] for g in op.groups]
        perm=collect(eachindex(sites))
        perm[bindings]=bindings[op.move]
        isperm(perm) || return unsupported(:not_bijective)
        all(i->A.footprint(members[i])==A.footprint(members[perm[i]]),eachindex(sites)) ||
            return unsupported(:unmatched_shape)
        sources=labels(history,op.indices)
        # Recheck the full union, including the slots claimed to be fixed.
        if !A.transfer_replay_matches(history,members,perm,op.indices)
            failures=[i for i in op.indices if !A.transfer_replay_matches(history,members,perm,[i])]
            return unsupported(:shared_conflict;detail=(;op.command,sources=labels(history,failures)))
        end
        counts=A.evidence_counts(sites[bindings],members[bindings],history,op.indices)
        blocks=A.signature_blocks(counts.input,counts.output)
        isnothing(blocks) && return unsupported(:unbalanced_signatures)
        all(b->sort(op.move[b.sources])==b.targets,blocks) || return unsupported(:not_explanatory)
        raw=op.rule.map
        alternatives=prod(b->factorial(big(length(b.sources))),blocks;init=big(1))
        push!(rules,(;op.command,sources=op.indices))
        push!(maps,(;move=perm))
        push!(operations,(;op.command,op.aliases,op.button,sources,bindings,move=perm,
            alternatives=string(alternatives),raw=raw.move,preference=raw.preference,
            raw_alternatives=string(raw.alternatives),cost=raw.cost,
            blocks=[(;sources=bindings[b.sources],targets=bindings[b.targets]) for b in blocks],
            windows=[length(history.events[i].change.windows) for i in op.indices]))
    end
    model=(;members,sites,rules,maps)
    # Learn the exterior from all observed changes touching the moving
    # region, including a newly active command before it has a rule.
    # A different exterior-only event makes this simple model unresolved.
    ids=[i for (i,e) in pairs(history.events) if !isempty(e.change.endpoint)]
    coherent=all(i->any(x->haskey(pieces,x[1:2]),history.events[i].change.endpoint),ids)
    series=coherent ? A.residual_series(history,(;members,rules=[(;sources=ids)])) :
                      (;mode=:unknown,indices=ids)
    residual=merge(series,(;indices=labels(history,series.indices)))
    goals=NamedTuple[]
    for q in C.goals(history,model,image)
        # Future reference inertia is a hypothesis. Suppress even a visually
        # plausible anchor that shares a predicted moving member.
        reason=any(p->haskey(pieces,p),(p for ref in q.refs for p in ref.pixels)) ?
               :shared_anchor : C.held_references(image,q,model) ? :ready : :missing_anchor
        push!(goals,(;q.color,q.start,q.targets,q.refs,q.relation,q.relations,q.rare,q.overlap,reason))
    end
    context.models[tag]=(;model,series)
    (;status=:model,members,operations,goals,residual)
end

function observe!(context,index,command,aligned,frames,menu)
    empty!(context.models)
    if aligned
        context.previous>=0 && index==context.previous+1 || error("nonconsecutive public history")
        first(command) in context.menu && first(command) in 1:6 || error("illegal command")
        change=A.concrete(string(index),string(context.previous),command,context.screen,frames)
        A.index_change!(context.history,change,context.screen;menu=context.menu)
    else
        context.history=A.CommonHistory()
    end
    context.previous=index
    context.screen=last(frames)
    context.menu=menu
    if !aligned
        return (;index,observations=0,exact=unsupported(:boundary),pooled=unsupported(:boundary))
    end
    history=context.history
    exact=exact_rules(history,context.screen,menu)
    pooled=pooled_rules(history,context.screen,menu,exact)
    (;index,observations=length(history.events),
        exact=compile!(context,"exact",exact),pooled=compile!(context,"pooled",pooled))
end

function predict!(context,tag,keys)
    (;model,series)=context.models[tag]
    forecasts=A.freeze_path(context.history,model,context.screen,keys;residual=series)
    screen=copy(context.screen)
    records=NamedTuple[]
    for f in forecasts
        A.write_edits!(screen,f.writes)
        push!(records,merge(f,(;image=bytes2hex(sha256(vec(permutedims(screen)))))))
    end
    (;index=context.previous,forecasts=records)
end

function serve(input,output)
    context=Context()
    println(output,JSON.json((;julia=string(VERSION))))
    flush(output)
    for line in eachline(input)
        tokens=split(line)
        isempty(tokens) && error("empty wire")
        if first(tokens)=="receipt"
            index,key,x,y,aligned,h,w=parse.(Int,tokens[2:8])
            raw=hex2bytes(tokens[9])
            !isempty(raw) && length(raw)%(h*w)==0 || error("truncated public image")
            frames=Image[permutedims(reshape(raw[i:i+h*w-1],w,h)) for i in 1:h*w:length(raw)]
            result=observe!(context,index,(key,x,y),Bool(aligned),frames,parse.(Int,tokens[10:end]))
        elseif first(tokens)=="predict"
            result=predict!(context,String(tokens[2]),parse.(Int,tokens[3:end]))
        elseif first(tokens)=="quit"
            return
        else
            error("unknown command")
        end
        println(output,JSON.json(result))
        flush(output)
    end
    error("unterminated session")
end

end

if abspath(PROGRAM_FILE)==@__FILE__
    ControlCapExport.serve(stdin,stdout)
end
