# A historical signature is shared by both legs. A second diagram may
# refine these labels with a proposed prediction, never with its outcome.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

ControlRead := function(stream)
    local line, xs;
    line := ReadLine(stream);
    if line = fail then Error("truncated finite correspondence"); fi;
    xs := List(SplitString(line,""," \r\t\n"),Int);
    if fail in xs or IsEmpty(xs) then Error("invalid integer wire"); fi;
    return xs;
end;

ControlBinding := function(move, a, b)
    local n, space, palette, op, back, legs, p, q, agreement, classes, translated;
    n := Length(move);
    if Set(move) <> [1..n] or Length(a) <> n or Length(b) <> n
       or Minimum(a) < 1 or Set(a) <> Set(b) or Maximum(a) > n then
        Error("unmatched signature");
    fi;
    space := FinSet1(n);
    palette := FinSet1(Maximum(a));
    op := MapOfFinSets(space,move,space);
    back := MapOfFinSets(space,List([1..n],i->Position(move,i)),space);
    legs := [MapOfFinSets(space,a,palette),MapOfFinSets(space,b,palette)];
    p := ProjectionInFactorOfFiberProduct(legs,1);
    q := ProjectionInFactorOfFiberProduct(legs,2);
    if PreCompose(p,legs[1]) <> PreCompose(q,legs[2]) then Error("invalid square"); fi;
    agreement := EmbeddingOfEqualizer([legs[1],PreCompose(op,legs[2])]);
    translated := PreCompose(q,back);
    classes := ProjectionOntoCoequalizer([p,translated]);
    if PreCompose(p,classes) <> PreCompose(translated,classes) then Error("invalid quotient"); fi;
    return Concatenation([Length(AsList(p)),Length(AsList(agreement))],
        AsList(p),AsList(q),AsList(agreement),AsList(classes));
end;

ControlServe := function()
    local stream, move, a, b;
    stream := InputTextUser();
    Print("versions ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        move := ControlRead(stream);
        if move=[0] then break; fi;
        a := ControlRead(stream);
        b := ControlRead(stream);
        Print("binding ",JoinStringsWithSeparator(List(ControlBinding(move,a,b),String)," "),"\n");
    od;
    Print("done\n");
end;
ControlServe();
QUIT;
