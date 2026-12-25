# Expected negative case on this setup. Run as a separate GAP process.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
if LoadPackage("ActionsForCAP",false) <> true then Error("ActionsForCAP required"); fi;
LeftActionsCategory(FinSet1(3));
Print("constructed\n");
QUIT;
