using TddESCat, Test

const NativeInformation=TddESCat.NativeActionCategory
NativeInformation.with_backend(NativeInformation.contract()) do
    include(joinpath(@__DIR__,"v21_information_routes.jl"))
end
