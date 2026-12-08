import Lake
open Lake DSL

package «trng-nist-proofs» where
  leanOptions := #[
    ⟨`autoImplicit, false⟩
  ]

@[default_target]
lean_lib «TrngNistProofs» where
  roots := #[`TrngNistProofs]

@[default_target]
lean_lib «SlotBProofs» where
  roots := #[`SlotBProofs]

@[default_target]
lean_lib «MetrologyProofs» where
  roots := #[`MetrologyProofs]
