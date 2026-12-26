# One worker for the branch-local questions. No untrusted text is evaluated.
if LoadPackage("FinSetsForCAP", false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*", false);

PersistRead := function(stream)
    local line, values;
    line := ReadLine(stream);
    if line = fail then Error("truncated question"); fi;
    values := List(SplitString(line, "", " \n\r\t"), Int);
    if fail in values then Error("expected decimal labels"); fi;
    return values;
end;

# The two arrows to sites may have different domains. A missing member is
# outside the pullback. A wrong colour survives the pullback but fails the
# equalizer. The quotient applies only to two readings of the same domain.
PersistDiagram := function(a, x, b, y, quotient)
    local sites, values, left, right, legs, p, q, r, s, agreement, u, v,
          classes, result;
    sites := FinSet1(Maximum(Concatenation(a,b)));
    values := FinSet1(Maximum(Concatenation(x,y)));
    left := FinSet1(Length(a));
    right := FinSet1(Length(b));
    legs := [MapOfFinSets(left,a,sites), MapOfFinSets(right,b,sites)];
    p := ProjectionInFactorOfFiberProduct(legs,1);
    q := ProjectionInFactorOfFiberProduct(legs,2);
    if PreCompose(p,legs[1]) <> PreCompose(q,legs[2]) then Error("bad pullback"); fi;
    r := MapOfFinSets(left,x,values);
    s := MapOfFinSets(right,y,values);
    agreement := EmbeddingOfEqualizer([PreCompose(p,r),PreCompose(q,s)]);
    u := PreCompose(agreement,p);
    v := PreCompose(agreement,q);
    if PreCompose(u,r) <> PreCompose(v,s) then Error("bad equalizer"); fi;
    result := [Length(AsList(p)), Length(AsList(agreement))];
    if quotient then
        classes := ProjectionOntoCoequalizer([u,v]);
        if PreCompose(u,classes) <> PreCompose(v,classes) then Error("bad quotient"); fi;
        Append(result,AsList(classes));
    fi;
    return result;
end;

PersistServe := function()
    local stream, header, a, b, x, y, result, i;
    stream := InputTextUser();
    Print("ready ", GAPInfo.Version, " ", PackageInfo("CAP")[1].Version, " ",
          PackageInfo("FinSetsForCAP")[1].Version, "\n");
    while true do
        header := PersistRead(stream);
        if header = [0] then break; fi;
        if Length(header) <> 3 or not header[1] in [1,2] or
           Minimum(header) < 0 or Maximum(header) > 32 or header[2]+header[3]=0 then
            Error("bad question size");
        fi;
        a := PersistRead(stream);
        x := PersistRead(stream);
        if header[1] = 1 then
            b := PersistRead(stream);
            y := PersistRead(stream);
        else
            b := a;
            y := x;
        fi;
        if Length(a) <> header[2] or Length(b) <> header[3] or Length(x) <> Length(a)
           or Length(y) <> Length(b) or Minimum(Concatenation(a,x,b,y)) < 1
           or Maximum(Concatenation(a,x,b,y)) > 64 then Error("bad labels"); fi;
        result := PersistDiagram(a,x,b,y,header[1]=2);
        Print("result ",JoinStringsWithSeparator(List(result,String)," "),"\n");
    od;
    Print("finished\n");
end;

PersistServe();
QUIT;
