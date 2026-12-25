# Does progress factor through this selection of pre-action attributes?
if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);
CheckProjection:=function(source,observations,success)
    local representatives,mapping,domain,labels,selected,legs,quotient,read,agreement;
    representatives:=List(observations,row->Position(observations,row));
    domain:=FinSet1(Length(observations));
    labels:=MapOfFinSets(domain,success,FinSet1(2));
    mapping:=MapOfFinSets(domain,representatives,domain);
    agreement:=EmbeddingOfEqualizer([labels,PreCompose(mapping,labels)]);
    if Cardinality(Source(agreement))<>Length(observations) then
        Print("rejected ",source,"\n");
        return;
    fi;
    legs:=[IdentityMorphism(domain),mapping];
    quotient:=ProjectionOntoCoequalizer(legs);
    read:=UniversalMorphismFromCoequalizer(legs,labels);
    if PreCompose(quotient,read)<>labels then Error("inconsistent classifier"); fi;
    Print("admitted ",source," ",Cardinality(Range(quotient)),"\n");
end;
Run:=function(stream)
    local line,header,code,observed,truth;
    while true do
        line:=ReadLine(stream);
        if line=fail then break; fi;
        header:=List(SplitString(line,""," \n\r\t"),Int);
        code:=header[1];
        observed:=List([1..header[2]],index->ReadLine(stream));
        truth:=List(SplitString(ReadLine(stream),""," \n\r\t"),Int);
        CheckProjection(code,observed,truth);
    od;
end;
Run(InputTextUser());
QUIT;
