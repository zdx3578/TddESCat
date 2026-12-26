# Each point is a distinct possible public reading of a measured action.
# Both labels are known before dispatch. No public answer enters this process.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

QuotientLine := function(stream)
    local line, xs;
    line := ReadLine(stream);
    if line=fail then Error("truncated quotient input"); fi;
    xs := List(SplitString(line,""," \r\t\n"),Int);
    if IsEmpty(xs) or fail in xs then Error("missing integer"); fi;
    return xs;
end;

QuotientDiagram := function(readings, controls)
    local domain, measured, operation, legs, left, right, agreement, projection,
          factor, descent, eq, n, answer;
    n := Length(readings);
    if n <> Length(controls) or Set(readings) <> [1..Maximum(readings)]
       or Set(controls) <> [1..Maximum(controls)] then
        Error("invalid read or control labels");
    fi;
    domain := FinSet1(n);
    measured := MapOfFinSets(domain,readings,FinSet1(Maximum(readings)));
    operation := MapOfFinSets(domain,controls,FinSet1(Maximum(controls)));
    legs := [measured,measured];
    left := ProjectionInFactorOfFiberProduct(legs,1);
    right := ProjectionInFactorOfFiberProduct(legs,2);
    if PreCompose(left,measured) <> PreCompose(right,measured) then Error("read square"); fi;
    agreement := EmbeddingOfEqualizer([PreCompose(left,operation),PreCompose(right,operation)]);
    projection := ProjectionOntoCoequalizer([left,right]);
    if PreCompose(left,projection) <> PreCompose(right,projection) then Error("quotient square"); fi;
    eq := AsList(agreement);
    descent := [];
    if Length(eq)=Length(AsList(left)) then
        factor := UniversalMorphismFromCoequalizer([left,right],operation);
        if PreCompose(projection,factor) <> operation then Error("factorization"); fi;
        descent := AsList(factor);
    fi;
    answer := Concatenation([Length(AsList(left)),Length(eq),Length(descent)],
                            AsList(left),AsList(right),eq,AsList(projection),descent);
    Print("diagram ",JoinStringsWithSeparator(List(answer,String)," "),"\n");
end;

QuotientService := function()
    local stream, rows, targets;
    stream := InputTextUser();
    Print("versions ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        rows := QuotientLine(stream);
        if rows=[0] then break; fi;
        targets := QuotientLine(stream);
        QuotientDiagram(rows,targets);
    od;
    Print("done\n");
end;
QuotientService();
QUIT;
