# MediaAccessibility color filter functions

Checked 2026-12-22 on macOS (Darwin 24.6, arm64). Apple publishes no documentation
for these functions. An update can break them.

## How this was found

No setter was called. Sources:

1. `dyld_info -exports` and `-disassemble` on
   `/System/Library/Frameworks/MediaAccessibility.framework/MediaAccessibility`
   (static reading of the machine code, setters included).
2. Calling getters and reading exported constants from Python.

## Signatures

`category` and `type` are 64-bit integers. Prefix for all: `MADisplayFilterPref`.

| Function | Signature | Evidence |
|---|---|---|
| `GetType` | `long (long category)` | x0 used as category, returns the low set bit of the stored number masked by the possible types |
| `SetType` | `void (long category, long type)` | x1 stored with CFNumber type 4 (SInt64) |
| `GetCategoryEnabled` | `bool (long category)` | returns stored number != 0 |
| `SetCategoryEnabled` | `void (long category, bool)` | `cmp w21, #0` on the second argument |
| `Get{Red,Green,Blue}ColorCorrectionIntensity` | `double (void)` | result in d0, stored with CFNumber type 16 (CGFloat) |
| `Set{Red,Green,Blue}ColorCorrectionIntensity` | `void (double)` | takes d0, clamps to 0 to 1 |

## Categories and type codes

Proven by `MADisplayFilterCopySystemFilter`, which builds the screen filter from
these values:

- Category 1 is the color category. `PossibleTypesForCategory(1)` returned 127.
- Type bit 1 = grayscale, 2 = red correction, 4 = green correction,
  8 = blue correction, 16 = single color. Bits 2, 4 and 8 each use the matching
  Red, Green or Blue intensity.
- Categories 2 to 5 are other display filters (single types 64, 128, 256, 512).
  Colorblind Tuner does not touch them.

Getter values on this Mac with the filter unset: enabled false, type 4,
intensities 0.5.

## Intensity range

The getters report anything under 0.25 as 0.25, and the exported constants
`kMADisplayFilterPref*ColorIntensityMin` / `Max` are 0.25 and 1.0. Colorblind Tuner
therefore never tries strengths below 0.25.

## Not proven

- That this works on every Mac. On one Mac (the version above), `colorblind-tuner
  --check-filter` set the filter and put the old setting back. `MacFilter` reads every
  value back and raises if it did not stick.
- That the System Settings Intensity slider runs from 0.25 (left) to 1.0 (right).
  The manual steps assume it.
