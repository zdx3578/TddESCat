# A point is one true endpoint change. Zero is encoded as 1 for a missing forecast.
if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP unavailable"); fi;
SetPrintFormattingStatus("*stdout*",false);
Numbers:=function(stream)
    local line;
    line:=ReadLine(stream);
    if line=fail then Error("truncated request"); fi;
    return List(SplitString(line,""," \n\r\t"),Int);
end;
Emit:=function(label,values)
    local value;
    Print(label);
    for value in values do Print(" ",value); od;
    Print("\n");
end;
Audit:=function(stream)
    local header,positions,values,events,receipt,truth,matched,missing,arm,claim,positive,holes,
          active,firstFailure,index,failedSteps,result,placement,failureRows,unavailable;
    header:=Numbers(stream);
    positions:=FinSet1(header[1]);
    events:=FinSet1(header[2]);
    values:=FinSet1(257);
    receipt:=MapOfFinSets(positions,Numbers(stream),events);
    truth:=MapOfFinSets(positions,Numbers(stream),values);
    matched:=[];
    missing:=[];
    for index in [1..header[3]] do
        claim:=MapOfFinSets(positions,Numbers(stream),values);
        positive:=EmbeddingOfEqualizer([truth,claim]);
        Append(matched,AsList(positive));
        holes:=EmbeddingOfEqualizer([claim,MapOfFinSets(positions,List([1..header[1]],p->1),values)]);
        if index=1 then missing:=Set(AsList(holes)); else IntersectSet(missing,Set(AsList(holes))); fi;
    od;
    active:=ImageEmbedding(MapOfFinSets(FinSet1(Length(matched)),matched,positions));
    unavailable:=Difference([1..header[1]],AsList(active));
    failureRows:=MapOfFinSets(FinSet1(Length(unavailable)),unavailable,positions);
    failedSteps:=ImageEmbedding(PreCompose(failureRows,receipt));
    Emit("unavailable",unavailable);
    Emit("unwritten",missing);
    Emit("steps",AsList(failedSteps));
end;
Run:=function(stream)
    local batches,index;
    batches:=Numbers(stream)[1];
    for index in [1..batches] do Audit(stream); od;
end;
Run(InputTextUser());
QUIT;
