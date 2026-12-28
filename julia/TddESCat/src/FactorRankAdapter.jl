struct FiniteEncoding
    columns::Vector{Dict{Any,Int}}
    bits::Vector{UnitRange{Int}}
    layout::NamedTuple
end

function rational_rank_factor(matrix::Matrix{Rational{BigInt}})
    worker=NativeActionCategory.CHANNEL[]
    if !isnothing(worker) && !isempty(matrix)
        return native_rational_rank(worker,matrix)
    end
    isnothing(worker) && !isnothing(LIVE_AUTHORITY[]) && error("Missing native rational solver")
    reduced=copy(matrix)
    rows=collect(axes(reduced,1))
    columns=Int[]
    pivots=Rational{BigInt}[]
    for column in axes(reduced,2)
        k=length(columns)+1
        pivot=findfirst(row->!iszero(reduced[row,column]),k:size(reduced,1))
        isnothing(pivot) && continue
        p=k+pivot-1
        reduced[[k,p],:]=reduced[[p,k],:]
        rows[k],rows[p]=rows[p],rows[k]
        value=reduced[k,column]
        reduced[k,:]./=value
        for row in axes(reduced,1)
            row==k && continue
            reduced[row,:].-=reduced[row,column].*reduced[k,:]
        end
        push!(columns,column)
        push!(pivots,value)
    end
    rank=length(columns)
    left,right=matrix[:,columns],reduced[1:rank,:]
    left*right==matrix || error("Rank factors do not reconstruct the declared cut")
    return (;rank,left,right,rows=rows[1:rank],columns,pivots)
end

function native_rational_rank(worker,matrix)
    h,w=size(matrix)
    input=IOBuffer()
    println(input,h)
    println(input,w)
    for row in eachrow(matrix)
        for x in row
            print(input,numerator(x),' ',denominator(x),' ')
        end
        println(input)
    end
    raw=NativeActionCategory.exchange(worker,input,"rational_rank",BigInt)
    rank=Int(first(raw))
    0<=rank<=min(h,w) && length(raw)==1+(4+2w)*rank || error("Wrong rank proof length")
    rows=Int.(raw[2:1+rank])
    cols=Int.(raw[2+rank:1+2rank])
    allunique(rows) && all(i->1<=i<=h,rows) && issorted(cols) && allunique(cols) &&
        all(j->1<=j<=w,cols) || error("Invalid rank basis")
    fraction(i)=raw[i]//raw[i+1]
    pivots=Rational{BigInt}[fraction(2+2rank+2i) for i in 0:rank-1]
    all(!iszero,pivots) || error("Zero pivot")
    right=Rational{BigInt}[fraction(2+4rank+2*((i-1)*w+j-1)) for i in 1:rank,j in 1:w]
    left=matrix[:,cols]
    left*right==matrix || error("Rank factors do not reconstruct the declared cut")
    all(right[i,cols[j]]==(i==j) for i in 1:rank,j in 1:rank) || error("Invalid reduced basis")
    (;rank,left,right,rows,columns=cols,pivots)
end

"""Exact rank of a declared finite cut, with the legality factor kept separate."""
function rational_cut(entries;legal=trues(size(entries)),zero_extend=false)
    size(legal)==size(entries) || throw(ArgumentError("Rank cut and legality mask use different domains"))
    rectangle=all(legal)
    !rectangle && !zero_extend && return (;status=:nonrectangular_legal_domain)
    any(i->legal[i] && !(entries[i] isa Union{Integer,Rational}),eachindex(entries)) &&
        return (;status=:unknown_legal_cell)
    exact=Rational{BigInt}[legal[i,j] ? entries[i,j] : 0 for i in axes(entries,1),j in axes(entries,2)]
    factor=rational_rank_factor(exact)
    legality=rectangle ? nothing : rational_rank_factor(Rational{BigInt}.(legal))
    return (;status=rectangle ? :rectangular : :zero_extended,domain=size(entries),factor,legality)
end

function finite_encoding(domains; style="balanced")
    values = Dict{Any,Int}[]
    blocks = UnitRange{Int}[]
    offset = 0
    for domain in domains
        unique_values = Dict{Any,Int}(value=>index-1 for (index,value) in enumerate(domain))
        length(unique_values) == length(domain) || throw(ArgumentError("Repeated finite domain value"))
        width = length(domain) <= 1 ? 0 : ndigits(length(domain)-1;base=2)
        push!(values,unique_values)
        push!(blocks,offset:(offset+width-1))
        offset += width
    end
    return FiniteEncoding(values,blocks,(;order=collect(0:offset-1),style))
end

factor_constant(value) = (;op="constant",value)
factor_or(args) = isempty(args) ? factor_constant(false) : length(args) == 1 ? only(args) : (;op="or",args)
factor_and(args) = isempty(args) ? factor_constant(true) : length(args) == 1 ? only(args) : (;op="and",args)

function bit_literals(block, index)
    return [(bit,isodd(index >> (length(block)-position))) for (position,bit) in enumerate(block)]
end

finite_value_sort(x) = x isa Bool ? Bool : x isa Integer ? Integer : typeof(x)

function encode_factor_row(encoding::FiniteEncoding, row)
    length(row) == length(encoding.columns) || throw(ArgumentError("Invalid finite row length"))
    literals = Tuple{Int,Bool}[]
    for (value,domain,block) in zip(row,encoding.columns,encoding.bits)
        haskey(domain,value) || throw(ArgumentError("Row outside finite domain"))
        stored = getkey(domain,value,nothing)
        finite_value_sort(stored) === finite_value_sort(value) || throw(ArgumentError("Finite value has a different logical type"))
        append!(literals,bit_literals(block,domain[value]))
    end
    return literals
end

function legal_factor_domain(encoding::FiniteEncoding)
    tests = map(encoding.columns,encoding.bits) do domain, block
        width = length(block)
        count = length(domain)
        big(2)^width == count && return factor_constant(true)
        digits = bit_literals(block,count)
        terms = [(;op="cube",literals=[digits[1:index-1];[(bit,false)]])
            for (index,(bit,one)) in enumerate(digits) if one]
        return factor_or(terms)
    end
    return factor_and(tests)
end

factor_rows(encoding,rows) = factor_or([(;op="cube",literals=encode_factor_row(encoding,row)) for row in rows])

function factor_compile!(worker,snapshot,encoding::FiniteEncoding,formula)
    return compute_request!(worker,snapshot,"compile_bool",(;encoding.layout,formula))
end

function factor_literal_counts!(worker,snapshot,layout,formula,target,bits;
                                semiring="natural_count",weights=(),evidence_cutoff=snapshot)
    compiled = NamedTuple[]
    try
        for expression in (formula,target)
            result=compute_request!(worker,snapshot,"compile_bool",(;layout,formula=expression);evidence_cutoff)
            compute_has_value(result) || return merge(result,(;compiled))
            push!(compiled,(scope=result.requested_scope,handle=result.value))
        end
        result=compute_request!(worker,snapshot,"count_literals",
            (;value=compiled[1].handle,target=compiled[2].handle,semiring,bits,weights);evidence_cutoff)
        return merge(result,(;compiled))
    finally
        for c in compiled
            compute_request!(worker,snapshot,"release",(value=c.handle,);evidence_cutoff)
        end
    end
end

function decode_factor_binding(encoding,assignment)
    bits = Dict(Int(bit)=>value for (bit,value) in assignment)
    length(bits)==length(assignment) && Set(keys(bits))==Set(encoding.layout.order) &&
        all(x->x isa Bool,values(bits)) || error("Factor witness has unexpected variables")
    return Tuple(map(encoding.columns,encoding.bits) do domain,block
        index = foldl((n,j)->(n<<1)+Int(bits[j]),block;init=0)
        only(value for (value,code) in domain if code==index)
    end)
end

function check_factor_formula(term,bits)
    term.op=="constant" && return term.value
    term.op=="cube" && return all(x->bits[x[1]]==x[2],term.literals)
    term.op=="and" && return all(a->check_factor_formula(a,bits),term.args)
    term.op=="or" && return any(a->check_factor_formula(a,bits),term.args)
    term.op=="not" && return !check_factor_formula(term.arg,bits)
    throw(ArgumentError("Unknown finite Boolean operation"))
end

"""Scoped implication of two executable formulas over the same typed legal domain."""
function lower_finite_relation(worker,snapshot,encoding::FiniteEncoding,left,right;definition,reads,
                               retain_inputs=false)
    legal = legal_factor_domain(encoding)
    domain = [[(string(finite_value_sort(k)),k,n) for (k,n) in sort!(collect(d);by=last)] for d in encoding.columns]
    dependency = (;definition,source_reads=unique(collect(reads)),domain_sha256=semantic_hash(domain))
    handles = []
    compiled = NamedTuple[]
    try
        for formula in (left,right)
            result = factor_compile!(worker,snapshot,encoding,factor_and([legal,formula]))
            compute_has_value(result) || return merge(result,dependency)
            push!(handles,result.value)
            retain_inputs && push!(compiled,(scope=result.requested_scope,handle=result.value))
            if length(handles)==1
                count = compute_request!(worker,snapshot,"count_models",(;value=result.value))
                compute_has_value(count) || return merge(count,dependency)
                if parse(BigInt,count.value)==0
                    return merge(count,dependency,(;semantic_status="unknown",result_kind="Boolean",
                        value=nothing,binding=nothing,domain_status="empty_scope"))
                end
            end
        end
        result = compute_request!(worker,snapshot,"entails_bool",(;left=handles[1],right=handles[2]))
        compute_has_value(result) || return merge(result,dependency)
        witness = result.value["counterexample"]
        binding = if !isnothing(witness)
            decoded = decode_factor_binding(encoding,witness)
            bits = Dict(encode_factor_row(encoding,decoded))
            check_factor_formula(left,bits) && !check_factor_formula(right,bits) ||
                error("Decoded factor counterexample fails the original finite query")
            decoded
        end
        proof=merge(result,dependency,(;binding,domain_status="nonempty"))
        return retain_inputs ? merge(proof,(;compiled)) : proof
    finally
        for handle in handles
            compute_request!(worker,snapshot,"release",(;value=handle))
        end
    end
end

function factor_membership_proof!(worker,snapshot,encoding::FiniteEncoding,required,observed;
                                  definition="bound_membership",reads=[snapshot],retain_inputs=false)
    return lower_finite_relation(worker,snapshot,encoding,factor_rows(encoding,required),
        factor_rows(encoding,observed);definition,reads,retain_inputs)
end

function factor_frame_formula(frame,encoding::FiniteEncoding)
    isempty(frame) && return factor_constant(false)
    h,w = size(frame)
    xbits,ybits,cbits = encoding.bits
    function cells(x,y,span_x,span_y,xprefix,yprefix)
        (x >= w || y >= h) && return factor_constant(false)
        color = Int(frame[y+1,x+1])
        if x+span_x <= w && y+span_y <= h &&
                all(==(color),view(frame,y+1:y+span_y,x+1:x+span_x))
            return (;op="cube",literals=[xprefix;yprefix;bit_literals(cbits,encoding.columns[3][color])])
        end
        if span_x >= span_y && span_x > 1
            half = span_x ÷ 2
            bit = xbits[length(xprefix)+1]
            return factor_or([
                cells(x,y,half,span_y,[xprefix;(bit,false)],yprefix),
                cells(x+half,y,half,span_y,[xprefix;(bit,true)],yprefix)
            ])
        end
        half = span_y ÷ 2
        bit = ybits[length(yprefix)+1]
        return factor_or([
            cells(x,y,span_x,half,xprefix,[yprefix;(bit,false)]),
            cells(x,y+half,span_x,half,xprefix,[yprefix;(bit,true)])
        ])
    end
    return cells(0,0,1<<length(xbits),1<<length(ybits),Tuple{Int,Bool}[],Tuple{Int,Bool}[])
end

function role_factor_proof!(worker,proposal,obs,snapshot;memo=nothing)
    if any(t->t.scope in (:bound,:replicated) && any(isnothing,t.fragments),proposal.tests)
        return unavailable_computation("incomplete",compute_scope(snapshot,"entails_bool",nothing),
            "a declared role has no observed binding")
    end
    test = agreed_role_contract(proposal.tests)
    isnothing(test) && return nothing
    before = last(obs.frames)
    supports = Vector{ColorCell}[]
    meters = NamedTuple[]
    for part in test.fragments
        cells = get(part,:token_support,nothing)
        isnothing(cells) && part.basis isa AbstractVector && (cells=part.basis)
        if !isnothing(cells) && all(cell->cell isa ColorCell,cells)
            push!(supports,cells)
        elseif get(part,:binding,nothing) isa MeterBinding
            actual = read_meter(before,part.binding)
            isnothing(actual) && return unavailable_computation("incomplete",
                compute_scope(snapshot,"entails_bool",nothing),"declared measurement is not readable")
            part.instance==meter_identity(part.binding) || return unavailable_computation("invalid_input",
                compute_scope(snapshot,"entails_bool",nothing),"declared measurement instance disagrees with binding")
            push!(meters,(;instance=part.instance,expected=part.basis,actual,binding=part.binding))
        else
            return unavailable_computation("unsupported",compute_scope(snapshot,"entails_bool",nothing),
                "no declared finite role support or public measurement")
        end
    end
    # A named measurement is compared in its own domain before combining it
    # with any pixel-support premise.
    meter_proof = if !isempty(meters)
        encoding = finite_encoding((unique(m.instance for m in meters),
            unique(v for m in meters for v in (m.expected,m.actual))))
        started=time_ns()
        proof=factor_membership_proof!(worker,snapshot,encoding,[(m.instance,m.expected) for m in meters],
            [(m.instance,m.actual) for m in meters];definition="public_measurement_roles",retain_inputs=true)
        merge(proof,(meter_query=(;version=1,bindings=getproperty.(meters,:binding),
            evaluation_ns=Int(time_ns()-started)),))
    end
    if !isnothing(meter_proof) && (!compute_has_value(meter_proof) || !meter_proof.value["entailed"])
        return merge(meter_proof,(;proof_scope="bound_measurements",receipt=snapshot,reused=false))
    end
    with_measurements(proof)=isnothing(meter_proof) ? proof : merge(proof,(;meter_proof))
    required = sort!(unique!([(x,y,c) for basis in supports for (x,y,c) in basis]))
    isempty(required) && return isnothing(meter_proof) ? nothing :
        merge(meter_proof,(;proof_scope="bound_measurements",receipt=snapshot,reused=false))
    all(checkbounds(Bool,before,y+1,x+1) for (x,y,_) in required) ||
        return unavailable_computation("invalid_input",compute_scope(snapshot,"entails_bool",nothing),
            "bound role outside the public frame")
    origin = (minimum(first,required),minimum(row->row[2],required))
    local_required = [(x-origin[1],y-origin[2],c) for (x,y,c) in required]
    local_observed = [(x-origin[1],y-origin[2],before[y+1,x+1]) for (x,y,_) in required]
    # The direct read cost is bounded by the public frame. Switch the
    # physical operation when even the explicit cube descriptions exceed it.
    bits_per_cell = ndigits(size(before,1)-1;base=2)+ndigits(size(before,2)-1;base=2)+4
    if length(required)*bits_per_cell > length(before)
        observed = Set(local_observed)
        miss = findfirst(row->row ∉ observed,local_required)
        scope = compute_scope(snapshot,"finite_membership",nothing)
        value = Dict("entailed"=>isnothing(miss),"counterexample"=>isnothing(miss) ? nothing : required[miss])
        return with_measurements((;execution_status="completed",semantic_status=isnothing(miss) ? "true" : "false",
            result_kind="Boolean",requested_scope=scope,covered_scope=scope,completeness="complete",
            value,remaining_work=[],read_dependencies=[snapshot],reused=false,origin,
            proof_scope="bound_public_support",physical_plan="direct_membership",receipt=snapshot,
            proved_at=snapshot,proof_origin=origin))
    end
    # Translation may preserve a role, but identical support does not identify
    # its producer, the ordered ports or the live compiler generation.
    ports=map(test.fragments) do part
        cells=get(part,:token_support,nothing)
        isnothing(cells) && part.basis isa AbstractVector && (cells=part.basis)
        relative=isnothing(cells) ? nothing : sort!([(x-origin[1],y-origin[2],c) for (x,y,c) in cells])
        (string(part.family),part.family in (:count,:measurement) ? part.instance : nothing,relative)
    end
    role=semantic_hash([get(test,:key,nothing),string(test.scope),ports])
    key = (worker.generation,worker.pin,worker.config_digest,role,size(before),Tuple(local_required))
    observation=Tuple(local_observed)
    cached = isnothing(memo) || !worker.available ? nothing : get(memo,key,nothing)
    if !isnothing(cached) && cached.observation!=observation
        delete!(memo,key)
        cached=nothing
    end
    function evaluate_role()
        encoding = finite_encoding((0:size(before,2)-1,0:size(before,1)-1,UInt8(0):UInt8(15)))
        started=time_ns()
        proof = factor_membership_proof!(worker,snapshot,encoding,local_required,local_observed;retain_inputs=true)
        query=(;version=1,role,evaluation_ns=Int(time_ns()-started))
        return (;proof,proved_at=snapshot,proof_origin=origin,observation,query)
    end
    reused = !isnothing(cached)
    checked = if !reused
        result = evaluate_role()
        !isnothing(memo) && compute_has_value(result.proof) && (memo[key] = result)
        result
    elseif isnothing(COMPRESSION_RUN[])
        cached
    else
        function agrees(a,b)
            compute_has_value(a.proof) && compute_has_value(b.proof) || return nothing
            return a.proof.result_kind==b.proof.result_kind && a.proof.value==b.proof.value &&
                a.proof.semantic_status==b.proof.semantic_status &&
                a.proof.completeness==b.proof.completeness
        end
        # Proofs keep their original receipt. Only the translated finite
        # algebraic query, under this live worker, is reused.
        choice = compression_choice(:algebra,"translated-role-entailment",[semantic_hash((key,observation)),cached.proved_at],
            evaluate_role,()->cached,agrees;consumer="role-proof-admission",current=()->worker.available)
        reused = choice.alternate
        choice.value
    end
    return with_measurements(merge(checked.proof,(;reused,origin,proof_scope="translated_bound_role",receipt=snapshot,
        checked.proved_at,checked.proof_origin,role_query=checked.query)))
end

"""Test the finite observed destination palettes against the learned entry condition."""
function competing_entry_colors(query,expected,observed)
    values = Tuple.(observed)
    required = Tuple(expected)
    # Palette equality is cheaper locally on the measured public workloads. The
    # explicit Factor path verifies identical logical queries and worker costs.
    if isnothing(query) || get(query,:backend,:native) != :factor ||
            isnothing(query.worker) || length(unique(values)) <= 1
        return (;matches=[v == required for v in values],backend=:exact_palette,reads=String[])
    end
    worker = query.worker
    # The cache stores complete Boolean answers, never process-local diagram handles.
    key(v) = (:entry_palette,required,v)
    unseen = [v for v in unique(values) if !haskey(query.memo,key(v))]
    if !isempty(unseen)
        palette = sort!(unique!(UInt8[c for v in (required,unseen...) for c in v]))
        layout = (;order=collect(0:length(palette)-1),style="balanced")
        assignment(colors) = [(i-1,c in colors) for (i,c) in enumerate(palette)]
        formula = (;op="cube",literals=assignment(required))
        compiled = compute_request!(worker,query.snapshot,"compile_bool",(;layout,formula))
        if compute_has_value(compiled)
            answer = try
                compute_request!(worker,query.snapshot,"evaluate_bool_batch",
                    (;value=compiled.value,assignments=assignment.(unseen)))
            finally
                compute_request!(worker,query.snapshot,"release",(;value=compiled.value))
            end
            if compute_has_value(answer)
                answers = answer.value
                length(answers) == length(unseen) && all(v->v isa Bool,answers) ||
                    error("Factor returned an invalid entry condition result")
                for (v,match) in zip(unseen,answers)
                    query.memo[key(v)] = (;match,source=query.snapshot)
                end
            end
        end
    end
    matches = [haskey(query.memo,key(v)) ? query.memo[key(v)].match : missing for v in values]
    reads = unique(String[query.memo[key(v)].source for v in values if haskey(query.memo,key(v))])
    return (;matches,backend=isempty(unseen) ? :factor_cache : :factor,reads)
end
