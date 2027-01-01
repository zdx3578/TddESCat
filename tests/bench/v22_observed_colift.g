# Cross-check a finite implication on the observed (read, answer) relation.
# Codes are local to one table. No numeric operation on observations.
if LoadPackage("FinSetsForCAP", false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*", false);
V22CheckTable := function(a)
    local n, d, x, y, f, g, p, h, cells, i;
    n:=a[1];
    if n<1 or Length(a)<>2*n+1 or Minimum(a)<1 then Error("invalid relation"); fi;
    cells:=[1..n];
    x:=a{[2..n+1]};
    y:=a{[n+2..2*n+1]};
    d:=FinSet(cells);
    f:=MapOfFinSets(d,List(cells,i->[i,x[i]]),FinSet(Set(x)));
    g:=MapOfFinSets(d,List(cells,i->[i,y[i]]),FinSet(Set(y)));
    p:=CoastrictionToImage(f);
    if PreCompose(p,ImageEmbedding(f))<>f or
        Set(List(cells,i->p(i)))<>Set(AsList(Range(p))) then Error("invalid image"); fi;
    if not IsColiftable(p,g) then
        if Length(Set(x))=Length(Set(List(cells,i->[x[i],y[i]]))) then
            Error("spurious nonfunction");
        fi;
        Print("reject\n");
        return;
    fi;
    h:=Colift(p,g);
    if PreCompose(p,h)<>g then Error("noncommuting factorization"); fi;
    for i in cells do
        if h(p(i))<>y[i] or f(i)<>x[i] or g(i)<>y[i] then Error("non-pointwise map"); fi;
    od;
    Print("factor ",JoinStringsWithSeparator(List(cells,i->String(h(p(i))))," "),"\n");
end;
V22ReadTables := function()
    local input, row;
    input:=InputTextUser();
    Print("ready ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
        PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        row:=ReadLine(input);
        if row=fail then Error("unexpected end of stream"); fi;
        if row="end\n" then break; fi;
        V22CheckTable(List(SplitString(row," \n"), Int));
    od;
end;
V22ReadTables();
QUIT_GAP(0);
