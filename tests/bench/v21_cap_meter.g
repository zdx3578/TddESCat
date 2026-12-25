# Each problem contains public clock samples, the present visible reading
# and the tick question. The proposed duration and answer are withheld.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

MeterFit := function(space,span,first,extent,k,q)
    local predicted,observed;
    predicted:=MapOfFinSets(space,List([1..Cardinality(space)],
        i->1+QuoInt(k*extent,first+i-1)),span);
    observed:=MapOfFinSets(space,ListWithIdenticalEntries(Cardinality(space),q+1),span);
    return EmbeddingOfEqualizer([observed,predicted]);
end;

MeterSolve := function(extent,phase,current,charge,samples)
    local last,first,limit,domain,outputs,span,join,f,g,left,possible,readings,d,consistent,
          seen,values,fit,answer,image;
    if not charge in [0,1] or IsEmpty(samples) or Minimum(Flat(samples))<0 or
       current<0 or current>=extent or phase<0 or Maximum(List(samples,x->x[2]))>extent then
        Error("invalid quantized inputs");
    fi;
    last:=Maximum(List(samples,x->x[1]));
    first:=Maximum(last,phase+1);
    limit:=extent*Minimum(List(Filtered(samples,x->x[2]>0),x->x[1]));
    if limit<first then Error("empty duration interval"); fi;
    domain:=FinSet1(limit-first+1);
    span:=FinSet1(extent+1);
    # Pull back the last phase and the current binding. The latter may
    # be in a fresh episode; do not advance it by the length of the log.
    join:=[MeterFit(domain,span,first,extent,last,First(samples,x->x[1]=last)[2]),
           MeterFit(domain,span,first,extent,phase,current)];
    f:=PreCompose(ProjectionInFactorOfFiberProduct(join,1),join[1]);
    g:=PreCompose(ProjectionInFactorOfFiberProduct(join,2),join[2]);
    if f<>g then Error("non-commuting duration pullback"); fi;
    left:=List(AsList(f),i->i+first-1);
    possible:=[];
    readings:=FinSet1(Length(samples));
    seen:=MapOfFinSets(readings,List(samples,x->1+x[2]),span);
    for d in left do
        values:=MapOfFinSets(readings,List(samples,x->1+QuoInt(extent*x[1],d)),span);
        fit:=EmbeddingOfEqualizer([seen,values]);
        consistent:=Cardinality(Source(fit))=Length(samples);
        if consistent then Add(possible,d); fi;
    od;
    if IsEmpty(possible) then Error("no compatible public clock"); fi;
    outputs:=List(possible,d->1+QuoInt((phase+charge)*extent,d)-current);
    answer:=MapOfFinSets(FinSet1(Length(possible)),outputs,span);
    image:=ImageEmbedding(answer);
    Print("meter ",Cardinality(domain)," ",Length(left)," ",Length(possible));
    for d in Set(possible) do Print(" ",d); od;
    Print(" next");
    for d in Set(AsList(image)) do Print(" ",d-1); od;
    Print("\n");
end;

MeterRun := function(stream)
    local line,params,samples;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then break; fi;
        params:=List(SplitString(line,""," \n\t\r"),Int);
        if fail in params or Length(params)<6 or Length(params) mod 2<>0 then Error("wire"); fi;
        samples:=List([3..QuoInt(Length(params),2)],i->[params[2*i-1],params[2*i]]);
        MeterSolve(params[1],params[2],params[3],params[4],samples);
    od;
end;
MeterRun(InputTextUser());
QUIT;
