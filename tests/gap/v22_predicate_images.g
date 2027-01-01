# Run from the repository root, in addition to the regular package suite.
SetPackagePath("ActionCognition",Filename(DirectoryCurrent(),"gap/ActionCognition/"));
if LoadPackage("ActionCognition",false)<>true then Error("missing ActionCognition"); fi;
ReadPackage("ActionCognition","tst/predicate_regions.g");
ACTestPredicateImages(Combinations([1..9]));
QUIT_GAP(0);
