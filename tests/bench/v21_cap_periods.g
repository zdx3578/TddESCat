# Infer all possible clocks from prefix readings, without receiving the
# proposed duration or result. Positions and phases in the wire are zero-based.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

PeriodProjection := function(extent,k,duration)
    return QuoInt(2*k*extent+duration,2*duration);
end;

PeriodEqualizer := function(space,span,extent,k,q)
    local durations, actual, expected, answer;
    durations:=[1..Cardinality(space)];
    actual:=MapOfFinSets(space,List(durations,d->1+PeriodProjection(extent,k,d)),span);
    expected:=MapOfFinSets(space,List(durations,d->1+q),span);
    answer:=EmbeddingOfEqualizer([actual,expected]);
    if PreCompose(answer,actual) <> PreCompose(answer,expected) then Error("unequal readings"); fi;
    return answer;
end;

PeriodInverse := function(extent,phase,current,readings,sparse)
    local n,space,span,events,frontier,join,f,g,prior,remain,k,position,domain,observed,
          equal,projection,changes,outputs,images,d,limit,suffix,j;
    n:=Length(readings);
    if extent<1 or n<1 or phase<0 or phase>n or current<0 or current>extent
       or Sum(readings)>extent or Sum(readings)<1 or Minimum(readings)<0
       or (not sparse and Minimum(readings)<1) then Error("bad clock"); fi;
    limit:=extent;
    if sparse then
        # The first visible change at k requires k*extent/d >= 1/2.
        limit:=2*PositionProperty(readings,x->x>0)*extent;
    fi;
    space:=FinSet1(limit);
    span:=FinSet1(n*extent+1);
    events:=PeriodEqualizer(space,span,extent,n,Sum(readings));
    frontier:=PeriodEqualizer(space,span,extent,phase,current);
    join:=[events,frontier];
    f:=PreCompose(ProjectionInFactorOfFiberProduct(join,1),events);
    g:=PreCompose(ProjectionInFactorOfFiberProduct(join,2),frontier);
    if f<>g then Error("inconsistent period pullback"); fi;
    prior:=Filtered(AsList(f),d->d>=n);
    remain:=Length(prior);
    position:=0;
    for k in [1..n-1] do
        if IsEmpty(prior) then break; fi;
        # A uniquely determined duration still must explain all suffix
        # observations. One equalizer over those positions suffices.
        if Length(prior)=1 then
            domain:=FinSet1(n-k);
            observed:=MapOfFinSets(domain,List([k..n-1],j->1+PeriodProjection(extent,j,prior[1])),span);
            suffix:=[];
            for j in [k..n-1] do
                position:=position+readings[j];
                Add(suffix,1+position);
            od;
            equal:=EmbeddingOfEqualizer([observed,MapOfFinSets(domain,suffix,span)]);
            if Cardinality(Source(equal))<>n-k then prior:=[]; fi;
            break;
        fi;
        position:=position+readings[k];
        domain:=FinSet1(Length(prior));
        observed:=MapOfFinSets(domain,List(prior,d->1+PeriodProjection(extent,k,d)),span);
        equal:=EmbeddingOfEqualizer([observed,MapOfFinSets(domain,List(prior,d->1+position),span)]);
        projection:=MapOfFinSets(domain,prior,space);
        prior:=AsList(PreCompose(equal,projection));
    od;
    changes:=List(prior,d->1+PeriodProjection(extent,phase+1,d)-current);
    outputs:=MapOfFinSets(FinSet1(Length(prior)),changes,FinSet1(extent+1));
    images:=AsList(ImageEmbedding(outputs));
    Print("period ",remain," ",Length(prior));
    for d in Set(prior) do Print(" ",d); od;
    Print(" next");
    for d in Set(images) do Print(" ",d-1); od;
    Print("\n");
end;

PeriodRun := function(stream)
    local line,values,sparse;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then break; fi;
        values:=SplitString(line,""," \n\t\r");
        sparse:=Length(values)>0 and values[1]="interval";
        if sparse then Remove(values,1); fi;
        values:=List(values,Int);
        if fail in values or Length(values)<4 then Error("clock input"); fi;
        PeriodInverse(values[1],values[2],values[3],values{[4..Length(values)]},sparse);
    od;
end;
PeriodRun(InputTextUser());
QUIT;
