# 只审核已观察的有限图，不发令。每个问题给出发前列和答案列。
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);
Print(GAPInfo.Version," ",GAPInfo.PackagesLoaded.cap[2]," ",GAPInfo.PackagesLoaded.finsetsforcap[2],"\n");
ReviewIncidence := function(stream)
    local parse,number,index,attribute,answer,points,projection,target,valid,action;
    parse := function()
        local values;
        values := List(SplitString(ReadLine(stream),""," \t\n\r"),Int);
        if IsEmpty(values) or fail in values then Error("missing data"); fi;
        return values;
    end;
    number := parse()[1];
    for index in [1..number] do
        attribute := parse(); answer := parse();
        if Length(attribute) <> Length(answer) then Error("row count"); fi;
        points := FinSet1(Length(attribute));
        projection := CoastrictionToImage(MapOfFinSets(points,attribute,FinSet1(Maximum(attribute))));
        target := MapOfFinSets(points,answer,FinSet1(Maximum(answer)));
        valid := IsColiftable(projection,target);
        if valid then
            action := Colift(projection,target);
            if PreCompose(projection,action) <> target then Error("not a factor"); fi;
        fi;
        Print(Cardinality(Range(projection))," ",valid,"\n");
    od;
end;
ReviewIncidence(InputTextUser());
QUIT_GAP(0);
