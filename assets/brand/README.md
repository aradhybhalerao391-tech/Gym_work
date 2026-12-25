# Brand source assets

These files are the supplied originals. Do not overwrite them.

| File | Dimensions | SHA-256 | Notes |
| --- | --- | --- | --- |
| `source/logo.jpeg` | 830 × 830 | `712BF285BE618FBD214090D1206537E924A6607D9823ED88DAE6FB3A63F82C9C` | Circular gold lion emblem on a dark disc. Original artwork. |
| `source/tshirt-front.jpeg` | 900 × 1600 | `1CCFDBDFCEDA5410D4B54ECD1D9C1CDAF5A7BE7D48B00A6179C8B7D49D8D04DB` | Black tee, small gold crowned lion on wearer's left chest. Raw photograph with floor, shadows, and a camera stamp. |
| `source/tshirt-back.jpeg` | 900 × 1600 | `3DA25830679EC3A7C042ECC46DF309D1C6F41C6713ED0351E76D4A84FEE84190` | Black tee with a large gold ROYAL GYM back print. The garment is upside down in the photograph; the image also contains feet, floor, shadows, and a camera stamp. |

## Usage rules

- Preserve the original bytes. Generate derivatives in a separate, reviewed location.
- Do not publish the raw shirt photographs as finished product imagery without cropping/rectifying the garment and removing private surroundings.
- The logo may be used for the full brand moment and, after a reviewed crop, for a simplified emblem/navbar/favicon. Preserve the lion, crown, stars, ring, and ROYAL GYM identity.
- The T-shirt front and back remain raw source photographs, not finished product imagery. The supplied UV-mapped T-shirt GLB is bundled as an optimized derivative at `apps/member/public/merchandise/royal-gym-tee.glb`; the source model bytes are not overwritten.
- The current shirt photographs cannot establish side seams, fit, or depth. Do not claim a realistic 3D product from them.
- Keep the palette independent of source-pixel colors; use the documented design tokens.

## Known asset gaps

- No cleaned transparent logo derivative.
- No cropped/rectified front and back print textures.
- No cleaned/rectified front and back photo derivatives.
- No verified sizes, stock, or product copy beyond the photographs.
- No facility, trainer, or location photography. Do not invent them.

## Review checklist

- Crown tips and mane edges are clean at 16/32/64 px.
- Gold lettering is legible and not clipped.
- The ring and star marks are preserved in the full logo.
- The front chest print is not distorted.
- The back print is rotated upright and perspective-corrected.
- No floor, feet, shadow, camera stamp, or personal reflection remains in a public derivative.
- The 3D mesh is visibly a garment, not a flat plane or primitive.
