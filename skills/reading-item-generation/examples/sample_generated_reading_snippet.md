# Example: Deep-Sea Glass Sponges (Structural Illustration)

This short illustrative snippet demonstrates valid Layer 1 rules for a `single_passage` item (`target_band: 6.5`).

## Excerpt
Deep-sea glass sponges construct lattice skeletons out of silica needles harvested from cold abyssal currents. Marine engineers study these woven cylinders because their diagonal struts resist bending far better than solid glass rods of equal weight.

## Question & Key Patterns

- **Item A (Completion — `word_limit: 2`, `allow_number: false`):**
  - Prompt: *Glass sponges build lattice skeletons from _____ extracted from cold currents.*
  - Accepted: `["silica needles"]` (exact 2-word verbatim phrase, no digits).
  - Evidence: *"Deep-sea glass sponges construct lattice skeletons out of silica needles harvested from cold abyssal currents."*

- **Item B (Selection — `true_false_not_given`):**
  - Prompt: *Solid glass rods resist bending more effectively than woven sponge cylinders of the same weight.*
  - Accepted: `["FALSE"]`.
  - Evidence: *"their diagonal struts resist bending far better than solid glass rods of equal weight."*

- **Item C (Selection — `NOT GIVEN` rule):**
  - Prompt: *Commercial shipbuilders have already adopted sponge-inspired hulls on cargo vessels.*
  - Accepted: `["NOT GIVEN"]`.
  - Evidence: `null` *(required for every `NOT GIVEN` answer)*.
