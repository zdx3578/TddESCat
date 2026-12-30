# Only the constructor that owns these observations may postpone inner
# witnesses. Standalone requests, other tasks and the independent cloned
# membership price probes do not share its work list.
struct DeferredGuardJoin
    context::RelationEvaluation
    left::RelationTable
    right::RelationTable
    layout::AbstractDict
    definitions::Tuple
    key::Tuple{String,String}
    reads::Vector{RelationRead}
    terminal::RelationRead
end

struct GuardOperandScreen
    owner::Task
    context::Union{Nothing,RelationEvaluation}
    work::Vector{DeferredGuardJoin}
end

const GUARD_OPERAND_SCREEN=Base.ScopedValues.ScopedValue{Union{Nothing,GuardOperandScreen}}(nothing)

# Ingestion records the first actual re-read across two representations of a
# layout. A pending inner join must not conceal or reorder that opportunity.
function differing_join_layout(shared,output,distinct,layout)
    fresh=layout["shared"]
    return join_field_matches(shared,fresh) &&
        any((a isa Tuple)!=(b isa Tuple) for (a,b) in zip(shared,fresh)) &&
        join_field_matches(output,layout["output"]) && join_field_matches(distinct,layout["distinct"])
end

function pending_layout_change(screen,e,layout)
    return any(screen.work) do w
        prior=w.layout
        w.context===e && differing_join_layout(prior["shared"],prior["output"],prior["distinct"],layout)
    end
end

function guard_layout_change(screen,e,shape)
    capture=INGESTION_JOIN_REUSE[]
    (isnothing(capture) || !isnothing(capture[])) && return false
    layouts=(shape.inner,shape.outer)
    any(layout->pending_layout_change(screen,e,layout),layouts) && return true
    for node in values(e.witnesses)
        node["kind"]=="and" || continue
        detail=node["detail"]
        detail isa Union{Tuple,AbstractVector} && length(detail)==4 || continue
        any(layout->differing_join_layout(detail[1],detail[2],detail[3],layout),layouts) && return true
    end
    return false
end

function restore_before_layout_change!(e,layout)
    screen=GUARD_OPERAND_SCREEN[]
    capture=INGESTION_JOIN_REUSE[]
    if !isnothing(screen) && screen.owner===current_task() && !isnothing(capture) &&
            isnothing(capture[]) && isnothing(COMPRESSION_TRIAL[]) && pending_layout_change(screen,e,layout)
        restore_guard_joins!(screen.work;context=e)
    end
    return nothing
end

function requested_guard_intermediate!(screen,e,key)
    screen.owner===current_task() && isnothing(COMPRESSION_TRIAL[]) &&
        any(w->w.context===e && w.key==key,screen.work) || return nothing
    return restore_guard_joins!(screen.work;context=e,key)
end

function with_guard_operand(f,work,context)
    isnothing(work) && return f()
    return Base.ScopedValues.with(f,GUARD_OPERAND_SCREEN=>GuardOperandScreen(current_task(),context,work))
end

# The direct path reads the entire two-edge relation before applying a
# selective last operand. Size the reverse fibres on the same checked atoms,
# without materializing either the inner product or its projected image.
function guard_operand_plan(screen,evaluation,compiled,node,identity)
    screen.context===evaluation && screen.owner===current_task() &&
        evaluation.scope.phase=="before" && evaluation.scope.episode=="visible-frame" &&
        compiled.slots==["SceneBefore"] && relation_slot_identity(evaluation)==0 &&
        isempty(evaluation.withdrawn) && !isempty(JOIN_DEFINITION_CONTEXT[]) &&
        isnothing(COMPRESSION_TRIAL[]) || return nothing
    shape=three_join_shape(node,compiled.registry,compiled.definitions)
    isnothing(shape) && return nothing
    key=(identity,wire_text(shape.first_join))
    haskey(evaluation.expressions,key) && return nothing
    all(k->haskey(evaluation.atoms,k),shape.names) || return nothing
    atoms=map(k->evaluation.atoms[k],shape.names)
    sum(t->length(t.rows),atoms)<=SMALL_JOIN_PAIR_LIMIT || return nothing
    for t in atoms
        t.scope==evaluation.scope && t.role===:observation && t.enumerated && t.domain_complete &&
            t.witnesses_complete && !isnothing(t.completion_ref) || return nothing
        proof=evaluation.witnesses[t.completion_ref]
        proof["kind"]=="finite_domain" && proof["event_reads"]==[evaluation.scope.frame_ref] || return nothing
    end
    a,b,c=atoms
    # Preserve small binary maintenance plans. This bound also rejects a
    # small inner join without touching the third operand's contents.
    length(a.rows)*length(b.rows)>SMALL_JOIN_PAIR_LIMIT || return nothing
    guard_layout_change(screen,evaluation,shape) && return nothing
    selection=shape.selection
    x,y=collect(keys(a.rows)),collect(keys(b.rows))
    z=if isnothing(selection)
        collect(keys(c.rows))
    else
        i=selection["left"]+1
        checkbounds(Bool,c.columns,i) && relation_value(c.columns[i][1],selection["value"]) || return nothing
        Tuple[row for row in keys(c.rows) if row[i]==selection["value"]]
    end
    rows=(x,y,z)
    count_work!("guard_join_plan_rows",sum(t->length(t.rows),atoms))
    if isempty(z)
        shared=shape.inner["shared"]
        keys_for(items,side)=Tuple[Tuple(row[p[side]+1] for p in shared) for row in items]
        inner=Int(expected_join_pair_count(keys_for(x,1),keys_for(y,2)))
        inner>SMALL_JOIN_PAIR_LIMIT || return nothing
        return (;shape,key,rows,inner,triples=NTuple{3,Int}[])
    end
    path=three_join_keys(rows,shape.inner,shape.outer)
    isnothing(path) && return nothing
    plan=selective_join_plan(path)
    plan.sizes.triples<=SMALL_JOIN_PAIR_LIMIT<plan.sizes.inner || return nothing
    verified=indexed_join_triples(path,plan)
    isnothing(verified) && return nothing
    return (;shape,key,rows,plan.sizes.inner,verified.triples)
end

# Replay the actual, ordered atom reads through the normal evaluator. A and B
# may be two occurrences of one table. The subset of A ⋈ B is never cached.
function screen_guard_join!(screen,plan,tables,header,inputs)
    (;shape,key,rows,inner,triples)=plan
    e=screen.context
    for (table,keys) in zip(tables,rows)
        table.scope==e.scope && table.role===:observation && table.enumerated &&
            table.domain_complete && table.witnesses_complete && !isnothing(table.completion_ref) &&
            length(table.rows)==length(keys) && all(k->haskey(table.rows,k),keys) ||
            error("Guard operand changed after its range was planned")
    end
    first_header=joined_columns(tables[1].columns,tables[2].columns,shape.inner["shared"],
        shape.inner["output"],shape.inner["distinct"])
    joined_columns(first_header,tables[3].columns,shape.outer["shared"],shape.outer["output"],
        shape.outer["distinct"])==header || error("Guard join changed its ordered header")
    layout=(;shape.inner,shape.outer)
    table=materialize_three_join(e,tables,rows,layout,triples,header)
    reads=RelationRead[e.reads[(shape.names[i],ntuple(_->nothing,length(tables[i].columns)))] for i in 1:2]
    pattern=ntuple(i->!isnothing(shape.selection) && i==shape.selection["left"]+1 ?
        shape.selection["value"] : nothing,length(tables[3].columns))
    terminal=e.reads[(shape.names[3],pattern)]
    # Keep the logical parent edge even for a closed empty result. Only
    # stamp the intermediate itself after it has actually been evaluated.
    push!(inputs,relation_expression_owner(scope_identity(e.scope),key))
    push!(screen.work,DeferredGuardJoin(e,tables[1],tables[2],shape.inner,JOIN_DEFINITION_CONTEXT[],key,reads,terminal))
    count_work!("guard_join_screens")
    count_work!("guard_join_inner_pairs",inner)
    count_work!("guard_join_triples",length(triples))
    return table
end

# The public certificate hashes the offered DAG size as well as the retained
# witnesses. Recreate the original nodes for a publishable constructor or
# an actual intervening request for the underlying rows.
# Never add an estimated cardinality to that receipt.
function restore_guard_joins!(work;context=nothing,key=nothing)
    required(w)=isnothing(context) || w.context===context && (isnothing(key) || key==w.key)
    for w in work
        required(w) || continue
        e=w.context
        isempty(e.withdrawn) && relation_read_current(w.terminal,e;preserve_proof=true) &&
            all(r->relation_read_current(r,e;preserve_proof=true),w.reads) ||
            error("Changed guard inputs before certificate closure")
        # Two terminal restrictions can request the same first join. A
        # direct intervening read may also have already materialized it.
        haskey(e.expressions,w.key) && continue
        before=length(e.witnesses)
        table=Base.ScopedValues.with(JOIN_DEFINITION_CONTEXT=>w.definitions,GUARD_OPERAND_SCREEN=>nothing) do
            exact_relation_join(e,w.left,w.right,w.layout;reads=w.reads)
        end
        reads=empty(e.reads)
        for r in w.reads
            reads[(r.name,r.pattern)]=r
        end
        e.expressions[w.key]=stage_relation_expression!(e,w.key,table,reads,())
        count_work!("guard_join_restorations")
        count_work!("guard_join_restored_nodes",length(e.witnesses)-before)
    end
    filter!(!required,work)
    return nothing
end
