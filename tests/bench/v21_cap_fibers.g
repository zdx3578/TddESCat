# A resident process. Read decimal integers only. No EvalString or execution
# of data. The left and right arrows classify distinct public readouts by
# the projected rule producing them. Their pullback is the conflict relation.
if LoadPackage("FinSetsForCAP", false) <> true then
    Error("FinSetsForCAP required");
fi;
SetPrintFormattingStatus("*stdout*", false);
ReadV21Numbers := function(stream)
    local line, numbers;
    line := ReadLine(stream);
    if line = fail then return fail; fi;
    numbers := List(SplitString(line,""," \t\n\r"),Int);
    if fail in numbers then Error("expected integers"); fi;
    return numbers;
end;

V21Subsets := List([0..127], mask -> Filtered([1..7],
    field -> RemInt(QuoInt(mask,2^(field-1)),2)=1));
SortBy(V21Subsets, fields -> [Length(fields),Sum(fields,field->2^(field-1))]);

V21Fiber := function(positive,negative,base,problems)
    local leg, legs, pullback, firstProjection, secondProjection, leftRows,
          rightRows, index, source, target, fields, problem;
    leg := rows -> MapOfFinSets(FinSet1(Length(rows)),List(rows,row->row[1]),base);
    legs := [leg(positive),leg(negative)];
    pullback := FiberProduct(legs);
    firstProjection := ProjectionInFactorOfFiberProduct(legs,1);
    secondProjection := ProjectionInFactorOfFiberProduct(legs,2);
    if Source(firstProjection) <> pullback or Source(secondProjection) <> pullback
        or PreCompose(firstProjection,legs[1]) <> PreCompose(secondProjection,legs[2]) then
        Error("pullback does not commute");
    fi;
    leftRows := AsList(firstProjection);
    rightRows := AsList(secondProjection);
    if Length(leftRows) <> Length(AsList(pullback)) or Length(rightRows) <> Length(leftRows)
        or Length(Set(List([1..Length(leftRows)], position ->
            [leftRows[position],rightRows[position]]))) <> Length(leftRows) then
        Error("incomplete or repeated projection pair");
    fi;
    for index in [1..Length(leftRows)] do
        source := positive[leftRows[index]];
        target := negative[rightRows[index]];
        if source[1] <> target[1] then Error("mixed rule scopes"); fi;
        problem := problems[source[1]];
        fields := Filtered([1..7], field -> source[field+1] <> target[field+1]);
        problem.count := problem.count+1;
        if IsEmpty(fields) then
            problem.unresolved := problem.unresolved+1;
        else
            AddSet(problem.differences,fields);
        fi;
    od;
end;

V21Batch := function(stream,header)
    local problems,base,positive,negative,index,side,entries,readout,first,
          otherStart,chunk,other,problem,fields,mask,products;
    problems := List([1..header[1]], unused->rec(differences:=[],count:=0,unresolved:=0));
    base := FinSet1(Length(problems));
    positive := [];
    negative := [];
    for index in [1..header[1]] do
        for side in [positive,negative] do
            entries := ReadV21Numbers(stream);
            if Length(entries) <> 1 or entries[1] < 1 then Error("missing witness"); fi;
            for first in [1..entries[1]] do
                readout := ReadV21Numbers(stream);
                if Length(readout) <> 7 then Error("malformed readout"); fi;
                Add(side,Concatenation([index],readout));
            od;
        od;
    od;
    # Bound only the intermediate direct product. No evidence is discarded.
    products := 0;
    for first in [1,65..1+64*QuoInt(Length(positive)-1,64)] do
        chunk := positive{[first..Minimum(first+63,Length(positive))]};
        for otherStart in [1,65..1+64*QuoInt(Length(negative)-1,64)] do
            other := negative{[otherStart..Minimum(otherStart+63,Length(negative))]};
            if chunk[1][1] <= other[Length(other)][1] and other[1][1] <= chunk[Length(chunk)][1] then
                V21Fiber(chunk,other,base,problems);
                products := products+1;
            fi;
        od;
    od;
    Print("covers ",Length(problems)," ",products,"\n");
    for problem in problems do
        fields := First(V21Subsets, candidate -> ForAll(problem.differences,
            difference -> not IsEmpty(Intersection(candidate,difference))));
        mask := Sum(fields,field->2^(field-1));
        Print(mask," ",problem.count," ",problem.unresolved,"\n");
    od;
end;

V21Run := function()
    local stream,header;
    stream := InputTextUser();
    Print("ready ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        header := ReadV21Numbers(stream);
        if header=fail or header=[0] then break; fi;
        if Length(header)<>1 or header[1]<1 then Error("bad request"); fi;
        V21Batch(stream,header);
    od;
    Print("finished\n");
    CloseStream(stream);
end;
V21Run();
QUIT_GAP(0);
