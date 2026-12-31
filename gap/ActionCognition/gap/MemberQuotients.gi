# All labels in the declared carrier are real, including isolated ones.
# Callers with a sparse alphabet first restrict it to observed labels and
# explicitly excluded symbols. A component touching any exclusion is blocked.
# Ordinary FinSet computes transitive closure. Do not substitute FinSet1 here.
ACMemberQuotient := function(n,pairs,excluded)
    local domain,labels,legs,projection,raw,objects,images,forest,allowed,
          blocked,k,selection,factor,q,code,classes,verdict,decision,label;
    if not IsPosInt(n) or not IsList(pairs) or not IsList(excluded) or
       ForAny(excluded,i->not i in [1..n]) or
       ForAny(pairs,p->not IsList(p) or Length(p)<>2 or ForAny(p,i->not i in [1..n])) then
        Error("invalid member equation domain");
    fi;
    labels:=FinSet([1..n]);
    domain:=FinSet([1..Length(pairs)]);
    legs:=List([1,2],j->MapOfFinSets(domain,
        List([1..Length(pairs)],i->[i,pairs[i][j]]),labels));
    projection:=ProjectionOntoCoequalizer(legs);
    if PreCompose(legs[1],projection)<>PreCompose(legs[2],projection) then
        Error("noncommuting member quotient");
    fi;
    raw:=List([1..n],i->projection(i));
    objects:=AsList(Range(projection));
    if Set(raw)<>Set(objects) or Length(Set(raw))<>Length(objects) then
        Error("non-surjective member quotient");
    fi;
    # Canonical numbering by the first member. Native object names do
    # not escape this request, and the order of pairs is never sorted away.
    classes:=[];
    images:=[];
    for label in raw do
        code:=Position(classes,label);
        if code=fail then Add(classes,label); code:=Length(classes); fi;
        Add(images,code);
    od;
    forest:=ACQuotientForest(images,Length(classes),List(pairs,First),List(pairs,Last));
    if forest=fail then Error("member quotient lacks a generating path"); fi;
    allowed:=[];
    blocked:=[];
    verdict:=FinSet([1,2]);
    for k in [1..Length(classes)] do
        q:=First(excluded,i->images[i]=k);
        if q<>fail then Add(blocked,[k,q]); continue; fi;
        decision:=List(images,x->Position([false,true],x=k));
        selection:=MapOfFinSets(labels,List([1..n],i->[i,decision[i]]),verdict);
        factor:=UniversalMorphismFromCoequalizer(legs,selection);
        if Source(factor)<>Range(projection) or PreCompose(projection,factor)<>selection or
           List(classes,x->factor(x))<>List([1..Length(classes)],i->Position([false,true],i=k)) then
            Error("invalid induced membership decision");
        fi;
        Add(allowed,k);
    od;
    return rec(projection:=images,forest:=forest,allowed:=allowed,blocked:=blocked);
end;

ACRequireMemberQuotient := function()
    local sample;
    sample:=ACMemberQuotient(5,[[1,4],[2,3],[3,4]],[5]);
    if sample.projection<>[1,1,1,1,2] or sample.forest<>[1,2,3] or
       sample.allowed<>[1] or sample.blocked<>[[2,5]] then
        Error("transitive member quotient unavailable");
    fi;
end;
