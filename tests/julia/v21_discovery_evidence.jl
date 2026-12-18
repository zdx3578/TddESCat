using Test, TddESCat

@testset "发现方法只构造一次比较证据，保留极性、量词和删项来源" begin
    T=TddESCat
    grammar=[(;op,outer,inner) for op in (:equal,:different) for outer in (:any,:all) for inner in (:all,:any)]

    # Independent evaluator over raw pairs. Each program re-reads every
    # relevant cell and checks the deletion by dropping the chosen column.
    function reference(program,t)
        proof=t.proof
        proof.status==:covered && (length(proof.selected)>1 ||
            (t.family=="numeric_guard" && hasproperty(t,:receipt) && length(proof.selected)==1)) || return false
        length(t.pairs)==length(proof.requirements)>0 || return false
        width=length(first(t.pairs))
        all(j->1<=j<=width,proof.selected) || return false
        hit(q)=program.op==:equal ? isequal(q...) : !isequal(q...)
        for (row,required) in zip(t.pairs,proof.requirements)
            length(row)==width && findall(hit,row)==required.columns || return false
        end
        inner=program.inner==:all ? all : any
        outer=program.outer==:all ? all : any
        matches(columns)=outer(row->inner(j->hit(row[j]),columns),t.pairs)
        matches(proof.selected) && sort([r.column for r in proof.deletion])==sort(proof.selected) || return false
        for d in proof.deletion
            matches(filter(!=(d.column),proof.selected)) && return false
            any(r->r.source==d.source && intersect(r.columns,proof.selected)==[d.column],proof.requirements) ||
                return false
        end
        return true
    end

    function sample(clauses,polarity)
        proof=T.minimal_distinction_cover(clauses)
        pairs=[[(0,(j in row)==polarity ? 0 : 1) for j in 1:3] for row in clauses]
        return (;proof,pairs,family="numeric_guard",event="first",reads=["input-a"],receipt=(;phase=1))
    end
    function agree(t)
        plan=T.cover_evidence(t)
        @test filter(p->T.explains_prepared_cover(p,plan),grammar)==filter(p->reference(p,t),grammar)
    end
    for mask in 0:255, polarity in (false,true)
        rows=[[j for j in 1:3 if !iszero(code & (1<<(j-1)))] for code in 0:7 if !iszero(mask & (1<<code))]
        agree(sample(rows,polarity))
    end
    t=sample([[1],[1],[2],[1,2]],false)
    other=merge(sample([[2],[3]],false),(;family="count_decoder",event="second",reads=["input-b"]))
    learned=T.discover_cover_method([t,other])
    @test learned.status==:generated
    @test learned.lower==T.solver_template.([t,other])
    @test [w.row for w in first(learned.lower).deletion]==[1,3]
    reversed=T.discover_cover_method([other,t])
    @test reversed.definition==learned.definition && reversed.lower==reverse(learned.lower)
    @test T.discover_cover_method([t,merge(other,(;reads=t.reads))]).status==:insufficient_sources
    changed=deepcopy(t)
    changed.pairs[1][1]=(0,0)
    agree(changed)
    @test T.discover_cover_method([changed,other]).status==:no_verified_lowering
    changed=deepcopy(t)
    changed.proof.deletion[1]=(;column=1,source=3)
    agree(changed)
    @test isnothing(T.cover_evidence(changed))
    changed=deepcopy(t)
    pop!(last(changed.pairs))
    agree(changed)
    @test isnothing(T.cover_evidence(changed))
    # The next call must re-evaluate both changed comparison evidence and reads.
    refreshed=merge(t,(;reads=["replacement"]))
    update=T.discover_cover_method([refreshed,other])
    @test update.definition!=learned.definition && update.programs==learned.programs
    @test update.lower[1].source==T.response_digest(refreshed)
    @test T.discover_cover_method([t,other])==learned
end
