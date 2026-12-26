SetPackageInfo(rec(
    PackageName := "ActionCognition",
    Subtitle := "Finite actions on observed public evidence",
    Version := "22.0.0",
    Date := "2026-12-27",
    License := "NOASSERTION",
    ArchiveURL := "https://github.com/zdx3578/TddESCat/archive/refs/heads/impl/2026-12-26-v22-cap-gap-cognition",
    ArchiveFormats := ".tar.gz",
    README_URL := "https://github.com/zdx3578/TddESCat/tree/impl/2026-12-26-v22-cap-gap-cognition/docs",
    PackageInfoURL := "https://raw.githubusercontent.com/zdx3578/TddESCat/impl/2026-12-26-v22-cap-gap-cognition/gap/ActionCognition/PackageInfo.g",
    AbstractHTML := "Restricted finite actions, counterexamples and decision transactions.",
    Persons := [rec(LastName:="TddESCat", IsAuthor:=true, IsMaintainer:=true,
                    WWWHome:="https://github.com/zdx3578/TddESCat")],
    Status := "dev",
    PackageWWWHome := "https://github.com/zdx3578/TddESCat",
    Dependencies := rec(
        GAP := ">= 4.16.1",
        NeededOtherPackages := [["CAP",">= 2026.12-24"],["FinSetsForCAP",">= 2026.12-05"]],
        SuggestedOtherPackages := [], ExternalConditions := []),
    AvailabilityTest := ReturnTrue,
    TestFile := "tst/testall.g"
));
