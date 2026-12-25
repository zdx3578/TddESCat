SetPrintFormattingStatus("*stdout*",false);
Print("GAP ",GAPInfo.Version,"\n");
for package in ["FinSetsForCAP","CAP","Toposes","CartesianCategories","MonoidalCategories",
                "CompilerForCAP","ActionsForCAP","LazyCategories",
                "FunctorCategories","SliceCategories","LocalesForCAP","GroupsAsCategoriesForCAP",
                "AttributeCategoryForCAP","GeneralizedMorphismsForCAP"] do
    loaded:=LoadPackage(package,false);
    if loaded=true then
        Print("load ",package," ",InstalledPackageVersion(package),"\n");
    else
        Print("load ",package," ",loaded," candidates ",Length(PackageInfo(package)),"\n");
    fi;
od;
for name in ["CapFunctor","ApplyFunctor","NaturalTransformation","IdentityFunctor","ApplyNaturalTransformation",
             "LeftActionsCategory","CapJitPrecompileCategory","CapJitCompiledCAPOperationAsEnhancedSyntaxTree","CapJitCompiledFunction","CapJitCompiledFunctionAsEnhancedSyntaxTree",
             "FunctorCategory","LazyCategory","SliceCategory","PosetOfCategory"] do
    Print("bound ",name," ",IsBoundGlobal(name),"\n");
od;
for name in ["SubobjectClassifier","ClassifyingMorphismOfSubobject","SubobjectOfClassifyingMorphism","TruthMorphismOfAnd",
             "TruthMorphismOfOr","TruthMorphismOfImplies","TruthMorphismOfNot","PowerObject","PowerObjectFunctorial",
             "ExponentialOnObjects","ExponentialOnMorphisms","DirectProduct",
             "DirectProductToExponentialLeftAdjunctMorphism","ExponentialToDirectProductLeftAdjunctMorphism","CartesianLambdaIntroduction","CartesianLambdaElimination",
             "CartesianLeftEvaluationMorphism","IsMonomorphism","ImageObject","PushoutComplement",
             "EmbeddingOfEqualizer","FiberProduct","Pushout","Coequalizer","KernelObject"] do
    if IsBoundGlobal(name) then
        Print("can ",name," ",CanCompute(SkeletalFinSets1,name),"\n");
    else
        Print("unbound ",name,"\n");
    fi;
od;
Print("finalized ",IsFinalized(SkeletalFinSets1),"\n");
Print("monoidal ",IsMonoidalCategory(SkeletalFinSets1),"\n");
Print("additive-determined ",HasIsAdditiveCategory(SkeletalFinSets1),"\n");
if HasIsAdditiveCategory(SkeletalFinSets1) then
    Print("additive ",IsAdditiveCategory(SkeletalFinSets1),"\n");
fi;
QUIT;
