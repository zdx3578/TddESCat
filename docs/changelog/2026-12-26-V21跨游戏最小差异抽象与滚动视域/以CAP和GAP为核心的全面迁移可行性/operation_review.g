# 检查实际有限集合范畴的能力，权重只描述当前方法选择。
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);
ReviewCategory := CapCategory(FinSet1(2));
for OperationName in ["PreCompose","EmbeddingOfEqualizer","ProjectionInFactorOfFiberProduct",
        "ProjectionOntoCoequalizer","UniversalMorphismIntoDirectProduct","ImageEmbedding",
        "CoastrictionToImage","IsColiftable","Colift"] do
    if not CanCompute(ReviewCategory,OperationName) then Error("missing requested operation"); fi;
    Print(OperationName," ",OperationWeight(ReviewCategory,OperationName),"\n");
od;
ReviewSource := FinSet1(2);
ReviewInput := MapOfFinSets(ReviewSource,[1,1],FinSet1(2));
ReviewOutput := MapOfFinSets(ReviewSource,[2,2],FinSet1(2));
ReviewImage := CoastrictionToImage(ReviewInput);
Print("unrestricted ",AsList(Colift(ReviewInput,ReviewOutput)),"\n");
Print("observed ",AsList(Colift(ReviewImage,ReviewOutput)),"\n");
if PreCompose(ReviewImage,Colift(ReviewImage,ReviewOutput)) <> ReviewOutput then Error("factor"); fi;
if IsColiftable(ReviewImage,MapOfFinSets(ReviewSource,[1,2],FinSet1(2))) then Error("conflict"); fi;
QUIT_GAP(0);
