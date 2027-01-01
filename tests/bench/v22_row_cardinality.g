# Read a table of public edits. Each pair of maps has the same domain.
# The output includes both subobjects, with actual cell identities.
if LoadPackage("FinSetsForCAP",false)<>true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

CheckCardinalities := function(cat,numbers)
    local keys,from,to,cells,palette,arrow,before,after,labels,const,fibre,
          label,lost,gained,small,large,inc,onto,witness,embedding;
    if Length(numbers) mod 3<>1 or not ForAll(numbers,IsInt) then
        Error("expected id followed by complete edit triples");
    fi;
    keys:=numbers{[2,5..Length(numbers)-2]};
    from:=numbers{[3,6..Length(numbers)-1]};
    to:=numbers{[4,7..Length(numbers)]};
    if not IsSet(keys) or not IsSubset([1..4096],keys)
       or not ForAll([1..Length(keys)],i->from[i]<>to[i]) then
        Error("invalid observed occurrence");
    fi;
    labels:=Set(Concatenation(from,to));
    cells:=FinSet(cat,keys);
    palette:=FinSet(cat,labels);
    arrow:=vals->MapOfFinSets(cells,List([1..Length(keys)],i->[keys[i],vals[i]]),palette);
    before:=arrow(from);
    after:=arrow(to);
    fibre:=function(a,c)
        local e;
        e:=EmbeddingOfEqualizer([a,c]);
        if not IsMonomorphism(e) or PreCompose(e,a)<>PreCompose(e,c) then
            Error("invalid colour fibre");
        fi;
        return Set(List(AsList(Source(e)),x->e(x)));
    end;
    Print("row ",numbers[1]," ",Length(labels));
    for label in labels do
        const:=arrow(ListWithIdenticalEntries(Length(keys),label));
        lost:=fibre(before,const);
        gained:=fibre(after,const);
        # Cancel equal sites first. Check the rank inclusion for the rest.
        small:=lost;
        large:=gained;
        if Length(lost)>Length(gained) then small:=gained; large:=lost; fi;
        inc:=MapOfFinSets(FinSet(cat,small),
            List([1..Length(small)],i->[small[i],large[i]]),FinSet(cat,large));
        witness:=CoastrictionToImage(inc);
        embedding:=ImageEmbedding(inc);
        if not IsMonomorphism(inc) or not IsIsomorphism(witness)
           or PreCompose(witness,embedding)<>inc then
            Error("lost rank injection");
        fi;
        onto:=IsEpimorphism(inc);
        if onto<>IsIsomorphism(inc) or onto<>(Length(lost)=Length(gained)) then
            Error("invalid image factorization");
        fi;
        Print(" ",label," ",Length(lost)," ",Length(gained)," ",Position([false,true],onto)-1);
        for witness in Concatenation(lost,gained) do Print(" ",witness); od;
    od;
    Print("\n");
end;

ReadCardinalities := function(stream)
    local line,cat;
    cat:=CategoryOfFiniteSets();
    DeactivateCachingOfCategory(cat);
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then break; fi;
        CheckCardinalities(cat,List(SplitString(line,""," \n\t\r"),Int));
    od;
end;
ReadCardinalities(InputTextUser());
QUIT;
