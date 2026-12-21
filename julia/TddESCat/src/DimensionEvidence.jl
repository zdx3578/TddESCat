# Only materialize a detailed account for callers that actually retain the
# question. Normal joint evaluation and this account use the same projections.
const EFFECT_DIMENSIONS = (translation=MOTION_DIMENSION,count=COUNT_DIMENSION,
    measurement=METER_DIMENSION,pigment=DimensionDefinition(:pigment,:support,"public-color"),
    selection=DimensionDefinition(:selection,:support,"screen-point"))

function quantity_dimension_binding(model,part)
    scope=numeric_read_contract(model,part;value_only=true)
    meter(b)=(;pattern=meter_pattern(b),b.face.source,b.calibrated_at)
    source=if model.family==:count
        (;scope.source.template,scope.source.include_displays,scope.source.visibility,
            exclusions=meter.(scope.source.exclusions),meters=meter.(scope.meters))
    else
        meter(scope.source.binding)
    end
    reads=quantity_scope_reads(scope)
    return (;scope.instance,scope.before,scope.capacity,scope.unit,source,reads)
end

function scalar_branch_material(image,part)
    expression=image.expression
    raw=image.value
    status="read"
    if isnothing(raw)
        # The original arithmetic result was projected onto the codomain.
        # Distinguish an absent operand from a complete but illegal result.
        program=ScalarProgram(parse(BigInt,expression.code),expression.ports)
        raw=scalar_value(program,part.basis,part.numeric_state.slots)
        status=isnothing(raw) ? "missing_operand" : "outside_domain"
    end
    return (;definition=semantic_hash([part.instance,expression]),expression,
        applicable=string(image.applicable),status,raw,image.value,image.reads,image.definitions)
end

include("QueryRoleLibrary.jl")

function effect_dimension_evidence(port,model,part;library=nothing)
    family=String(model.family)
    definition=getproperty(EFFECT_DIMENSIONS,model.family)
    signature=dimension_material(definition)
    gaps=String[]
    branches=NamedTuple[]
    if isnothing(part)
        return (;port,family,signature,binding=nothing,expected=nothing,branches,complete=false,
            gaps=["missing_binding"],reads=String[])
    end
    model.family==part.family || error("Bound dimension has another role")
    reads=String[get(part,:reads,())...]
    binding=if hasproperty(part,:operand)
        part.operand.unit==definition.unit || error("Bound quantity changed its unit")
        quantity=quantity_dimension_binding(model,part)
        union!(reads,quantity.reads)
        quantity
    else
        (;before=part.value,support=part.basis,relative=get(part,:relative,false),
            click_origin=get(part,:click_origin,nothing))
    end
    if hasproperty(part,:entry_alternatives)
        binding=merge(binding,(competing=true,))
    end
    if hasproperty(part,:images)
        projection=evaluate_dimension(definition,part.images)
        projection.expected==part.expected || error("Scalar prediction changed before freezing")
        projection.no_expression && push!(gaps,"no_expression")
        projection.unknown_guard && push!(gaps,"unknown_guard")
        projection.missing_value && push!(gaps,"missing_value")
        projection.conflict && push!(gaps,"value_conflict")
        for image in part.images
            branch=scalar_branch_material(image,part)
            branch.status=="read" || push!(gaps,branch.status)
            push!(branches,branch)
        end
        obligations=part.numeric_obligations
        # The scope of an empty search is also a dependency. A newly admitted
        # expression or a change of role vocabulary must reopen the question.
        frontier=model.numeric
        union!(reads,frontier.order)
        search=(;frontier.grammar_revision,cursor=string(frontier.cursor),claims=length(frontier.claims),
            events=copy(frontier.order),obligations)
        return (;port,family,signature,binding,part.expected,branches,projection.complete,
            projection.known_bounds,gaps=unique!(gaps),reads,search,contract=query_scope!(library,numeric_read_contract(model,part)))
    end
    rows=get(part,:expected_rows,nothing)
    complete=get(part,:output_complete,true) && !isnothing(part.expected)
    complete || push!(gaps,"missing_value")
    expression=if !isnothing(model.output_relation)
        relation=model.output_relation
        hasproperty(relation,:image) ? (;program=relation.image.program) :
            (;relation.structure.selectors)
    elseif model.family==:translation
        (;delta=model.values,trained_unit=support_grid(model.template).unit,bound_unit=support_grid(part.basis).unit)
    else
        (;model.values)
    end
    expected=part.expected
    if !isnothing(rows) && length(rows)>1
        push!(gaps,"value_conflict")
        expected=nothing
    end
    result=(;port,family,signature,binding,expected,branches,complete,gaps,reads,expression,rows)
    hasproperty(part,:operand) || return result
    return merge(result,(value_contract=numeric_read_contract(model,part;value_only=true),))
end

# Never multiply the marginals of two competing ports. A typed joint output
# already supplies whole rows. Otherwise only a single varying port can be
# paired unambiguously with all the fixed ports of this rule.
function dimension_joint_rows(effects,parts)
    rows=NamedTuple[]
    any(isnothing,parts) && return (;rows,complete=false,gap="missing_binding")
    isempty(parts) && return (;rows,complete=false,gap="no_effect")
    allunique(scope_key.(parts)) || return (;rows,complete=false,gap="duplicate_channel")
    prediction=get(first(parts),:joint_prediction,nothing)
    all(p->get(p,:joint_prediction,nothing)==prediction,parts) ||
        return (;rows,complete=false,gap="inconsistent_joint_binding")
    if joint_alternatives(prediction)
        for alt in prediction.alternatives
            push!(rows,(;alt.row,alt.event,alt.before,alt.binding))
        end
        return (;rows,complete=all(e->e.complete,effects) && !isempty(rows),gap="joint_conflict",
            prediction.definition,prediction.scope,prediction.revision)
    end
    open=findall(e->isnothing(e.expected),effects)
    length(open)>1 && return (;rows,complete=false,gap="unlinked_successors")
    if isempty(open)
        push!(rows,(values=[e.expected for e in effects],))
    else
        port=only(open)
        for (i,branch) in pairs(effects[port].branches)
            branch.applicable=="proven" && !isnothing(branch.value) || continue
            push!(rows,(;port,branch=i,values=[e.port==port ? branch.value : e.expected for e in effects]))
        end
    end
    return (;rows,complete=all(e->e.complete,effects) && !isempty(rows),gap=nothing)
end

"""Freeze the reads of a single joint evaluation. Completeness applies only
to its admitted branch set. The original eligibility verdict is unchanged.
"""
function joint_dimension_evidence(rule,result,action;before_ref=nothing,library=nothing)
    command=action_key(action)
    command[1]==rule.action_id || error("Joint evidence changed its command")
    length(rule.effects)==length(result.fragments) || error("Joint evidence changed its ports")
    effects=NamedTuple[effect_dimension_evidence(i,model,part;library)
        for (i,(model,part)) in enumerate(zip(rule.effects,result.fragments))]
    joint=dimension_joint_rows(effects,result.fragments)
    if result.reason in ("unresolved_joint_output","unresolved_joint_role_equality")
        joint=(rows=NamedTuple[],complete=false,gap=result.reason)
    end
    gaps=String[]
    reads=String[rule.training_event]
    if isnothing(before_ref)
        push!(gaps,"missing_prefix")
    else
        push!(reads,before_ref)
    end
    for effect in effects
        union!(gaps,effect.gaps)
        union!(reads,effect.reads)
    end
    if !isnothing(joint.gap)
        push!(gaps,joint.gap)
        joint.gap=="joint_conflict" && union!(reads,[r.event for r in joint.rows],[r.before for r in joint.rows])
    end
    return (;rule=rule.id,rule.references,before_ref,command,window="final",use="exact",
        result.reason,truth=string(result.truth),effects,joint,gaps,reads=sort!(unique!(reads)))
end

include("EffectReaders.jl")
