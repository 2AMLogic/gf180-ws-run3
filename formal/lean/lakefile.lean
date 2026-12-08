import Lake
open Lake DSL

package «trng-nist-proofs» where
  leanOptions := #[
    ⟨`autoImplicit, false⟩
  ]

@[default_target]
lean_lib «TrngNistProofs» where
  roots := #[`TrngNistProofs]
