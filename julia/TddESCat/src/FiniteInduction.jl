# Discover a necessary cross-row predicate only after the one-row
# compiler has been used and independently confirmed on two parents.
function teaching_regions(lesson,values,engine)
    n=length(values)
    n==lesson.usage.generated && n==length(lesson.roots)-1 && n>1 ||
        error("Missing teacher occurrences")
    s=[0;cumsum(values)]
    inputs=lesson.shape.port==1 ? collect(1:n+1) : s
    outputs=lesson.shape.goal==1 ? [values;lesson.missed] : [s[2:end];last(s)+lesson.missed]
    all(i->application(inputs[i],engine.word,lesson.args)==outputs[i],eachindex(outputs)) ||
        error("Changed teaching observations")
    parameter_edits((;lesson.shape...,lesson.args),values)==lesson.drops ||
        error("Unproved teaching dependence")
    [region(engine.code,inputs[i],outputs[i]) for i in [n;1:n-1]]
end

function cancelled_profile(lesson,values,engine)
    rows=teaching_regions(lesson,values,engine)
    word=engine.word
    start=all(==(1),word) ? 1 : 2
    direct=max(start,maximum(radius_bound(r,word) for block in rows for r in block))
    previous=get(lesson.usage,:projection,nothing)
    !isnothing(previous) && (direct=max(direct,previous.minimum))
    choices=Dict{Pairing,NamedTuple}()
    for slot in eachindex(word), left in 1:2, right in 1:2
        rule=(;slot,left,right)
        b=derived_bound(rule,rows,word)
        b.minimum<=maximum(lesson.args) || error("Derived bound excluded a witness")
        b.minimum>direct || continue
        spared=sum(r->max(0,face_count(word,r)-1),direct:b.minimum-1)
        spared>0 || continue
        choices[rule]=(;direct,b...,spared)
    end
    choices
end

function upgrade(baseline,left,right,a,b)
    validate(baseline)
    validate(left)
    validate(right)
    left.used==right.used && !isnothing(left.used) &&
        issubset([left.seal,right.seal,left.used],baseline.lineage) ||
        throw(ArgumentError("Foreign recursive observations"))
    engine=accelerator(baseline.program)
    x=cancelled_profile(left,a,engine)
    y=cancelled_profile(right,b,engine)
    candidates=intersect(keys(x),keys(y))
    isempty(candidates) && return nothing
    score(p)=(-min(x[p].spared,y[p].spared),-x[p].spared-y[p].spared,
        x[p].combined+y[p].combined,p.slot,p.left,p.right)
    eliminate=argmin(score,candidates)
    # The fitted arguments, original series and learned lower bounds
    # remain outside the executable program.
    program=merge(baseline.program,(;passes=1,eliminate))
    record=(;version="positive-elimination/1",baseline=baseline.seal,
        passes=baseline.program.passes,available=length(candidates),
        examples=[x[eliminate],y[eliminate]])
    seal_record((;program,baseline.parents,baseline.roots,
        lineage=[baseline.seal;baseline.lineage],baseline.through,record,authority=false))
end

function without_upgrade(method)
    validate(method)
    hasproperty(method,:record) || return nothing
    program=merge(Base.structdiff(method.program,(;eliminate=nothing)),(;passes=method.record.passes))
    baseline=seal_record((;program,method.parents,method.roots,
        lineage=method.lineage[2:end],method.through,authority=false))
    baseline.seal==method.record.baseline==first(method.lineage) ||
        error("Unbound method predecessor")
    baseline
end
