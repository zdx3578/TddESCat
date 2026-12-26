# Only dense finite maps cross the process boundary. The last map is
# the observed answer, never an input to the construction of the quotient.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

QuotientReadRow := function(stream, width)
    local line, row;
    line := ReadLine(stream);
    if line=fail then Error("truncated quotient request"); fi;
    row := List(SplitString(line,""," \t\n\r"),Int);
    if Length(row)<>width or fail in row then Error("invalid quotient row"); fi;
    return row;
end;

QuotientReadMap := function(stream, points, count)
    local labels;
    labels := QuotientReadRow(stream,count);
    if Minimum(labels)<1 or Maximum(labels)>count or Set(labels)<>[1..Maximum(labels)] then
        Error("non-dense finite map");
    fi;
    return MapOfFinSets(points,labels,FinSet1(Maximum(labels)));
end;

QuotientFactor := function(stream, count, width)
    local points, support, column, paired, indices, representatives, retract,
          identity, quotient, classes, answers, action, position, first, class;
    points := FinSet1(count);
    # The empty joint reading is the unique map into the singleton.
    support := MapOfFinSets(points,List([1..count],position->1),FinSet1(1));
    for position in [1..width] do
        column := QuotientReadMap(stream,points,count);
        paired := UniversalMorphismIntoDirectProduct(
            [Range(support),Range(column)],[support,column]);
        support := CoastrictionToImage(paired);
        if PreCompose(support,ImageEmbedding(paired))<>paired then
            Error("joint reading changed during image compression");
        fi;
    od;
    # Coequalize each observed row with the first row in its joint class.
    # There is no extension to unobserved tuples in the product.
    indices := AsList(support);
    representatives := [];
    for position in [1..count] do
        class := indices[position];
        if not IsBound(representatives[class]) then representatives[class] := position; fi;
    od;
    retract := MapOfFinSets(points,representatives{indices},points);
    identity := MapOfFinSets(points,[1..count],points);
    quotient := ProjectionOntoCoequalizer([identity,retract]);
    classes := AsList(quotient);
    if PreCompose(retract,quotient)<>quotient or
       Set(classes)<>[1..Length(representatives)] or
       Cardinality(Range(quotient))<>Length(representatives) then
        Error("joint image and quotient disagree");
    fi;
    answers := QuotientReadMap(stream,points,count);
    if IsColiftable(quotient,answers) then
        action := Colift(quotient,answers);
        if PreCompose(quotient,action)<>answers then Error("non-commuting quotient action"); fi;
        return Concatenation([Length(representatives),0,0],classes,AsList(action));
    fi;
    for position in [1..count] do
        first := representatives[indices[position]];
        if AsList(answers)[first]<>AsList(answers)[position] then
            return Concatenation([Length(representatives),first,position],classes);
        fi;
    od;
    Error("missing quotient obstruction");
end;

QuotientServe := function()
    local stream, header, response, calls;
    stream := InputTextUser();
    calls := 0;
    Print("quotient-ready ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version,
          " ",PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        header := QuotientReadRow(stream,2);
        if header=[0,0] then break; fi;
        if header[1]<1 or header[2]<0 then Error("invalid quotient dimensions"); fi;
        response := QuotientFactor(stream,header[1],header[2]);
        Print("factor ",JoinStringsWithSeparator(List(response,String)," "),"\n");
        calls := calls+1;
    od;
    Print("quotient-finished ",calls,"\n");
    CloseStream(stream);
end;
QuotientServe();
QUIT_GAP(0);
