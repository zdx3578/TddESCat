# Frozen site forecasts only. 257 denotes a missing reading, outside 1..256.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);
V21Contrast := function()
    local stream,line,fields,prior,selected,other,domain,range,originalMap,
          otherMap,unknownMap,agreed,missing,index;
    stream := InputTextUser();
    prior := [];
    selected := [];
    other := [];
    while true do
        line := ReadLine(stream);
        if line=fail then break; fi;
        fields := SplitString(line,""," \t\r\n");
        if Length(fields)<>13 then Error("expected paired forecast"); fi;
        Add(prior,Int(fields[11])+1);
        Add(selected,Int(fields[12])+1);
        Add(other,Int(fields[13])+1);
    od;
    if IsEmpty(selected) or not IsSubset([1..256],Set(selected))
        or not IsSubset([0..256],Set(other)) then Error("bad forecast"); fi;
    domain := FinSet1(Length(selected));
    range := FinSet1(257);
    originalMap := MapOfFinSets(domain,selected,range);
    otherMap := MapOfFinSets(domain,List(other,function(value) if value=0 then return 257; fi; return value; end),range);
    unknownMap := MapOfFinSets(domain,ListWithIdenticalEntries(Length(other),257),range);
    agreed := Set(AsList(EmbeddingOfEqualizer([originalMap,otherMap])));
    missing := Set(AsList(EmbeddingOfEqualizer([otherMap,unknownMap])));
    if not IsEmpty(Intersection(agreed,missing)) then Error("overlap"); fi;
    for index in [1..Length(selected)] do
        if prior[index]=selected[index] then Error("not a change"); fi;
        if index in agreed then Print("shared\n");
        elif index in missing then Print("unknown\n");
        else Print("distinct\n"); fi;
    od;
    CloseStream(stream);
end;
V21Contrast();
QUIT_GAP(0);
