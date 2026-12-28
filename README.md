# CAMPSMITH Sheet Metal

A FreeCAD sheet metal workbench for practical fabrication, developed by **CAMPSMITH LAB**.

[한국어 사용 설명서](README_KO.txt) · [Report an issue](https://github.com/leemyungsoo-maker/CAMPSMITH_SheetMetal/issues)

**Version 0.2.4**

CAMPSMITH Sheet Metal is an independent workbench for generating nominal 2D flat patterns from folded sheet-metal models. It does not replace or modify the standard FreeCAD SheetMetal workbench.

## Features

- **Nominal Unfold:** generates linked 2D sketches of the cut profile, positive and negative bend lines, and bend angle labels. No additional 3D unfolded solid is created.
- **Zero Bend Deduction (Inside):** uses nominal inside dimensions, without a K-factor input. For example, a U-shaped part with nominal inside dimensions of 100 + 10 + 10 mm develops to 120 mm.
- **Automatic updates:** edits to the source model trigger regeneration on document recompute. Double-click the Nominal Unfold feature to adjust relief and label options.
- **Flat Hem:** supports closed 180° hems with zero inner radius. Nominal development is the sum of the two straight-leg lengths; hem labels are signed +180° / -180°. Open, teardrop and rolled hems are not supported.
- **Optional tangent relief:** three tangent circular arcs at eligible inside corners and straight-edge bend ends, with user-defined diameter. A diameter of 2 mm gives three R1 mm arcs.
- **Export DXF:** R2000, millimetres, 1:1 scale, with structured layers, signed bend lines and editable angle text.
- Supports selection of either an inside or outside planar reference face, including supported zero-inner-radius (R0) bends. The chosen face determines bend direction.

> **Important:** Nominal Unfold is a geometric development method, not a material-calibrated flat pattern. It does not calculate actual material stretch or press-brake bend allowance. Verify dimensions and process allowances before manufacturing.

## Installation

FreeCAD 1.0 has been used for kernel and GUI development tests, and FreeCAD 26.3 on Windows for interactive use during development. Other versions and platforms are not guaranteed. No extra Python packages are required.

### FreeCAD Addon Manager (custom repository)

1. Open the FreeCAD Addon Manager.
2. Open its settings/preferences and add a custom repository:
   https://github.com/leemyungsoo-maker/CAMPSMITH_SheetMetal
   If prompted for a branch, use main.
3. Refresh the list, install CAMPSMITH Sheet Metal, and restart FreeCAD.

This repository is independently distributed, not assumed to be listed in the official Addon index.

### Manual installation

1. Download the source ZIP from **Code → Download ZIP**.
2. Extract it and rename the extracted folder to CAMPSMITH_SheetMetal.
3. Close FreeCAD. Copy that folder into the Mod folder inside FreeCAD's user data directory. To locate that directory, run App.getUserAppDataDir() in FreeCAD's Python console.
4. Confirm that Mod/CAMPSMITH_SheetMetal/InitGui.py exists, then restart FreeCAD and select **CAMPSMITH Sheet Metal** in the workbench selector.

If replacing a manual installation, back up and remove the old workbench folder first; do not keep duplicate copies installed.

## Usage

1. Select a planar face of the finished, single-solid sheet-metal model.
2. Click **Nominal Unfold**.
3. Enable **Apply corner and bend-end relief** if required. Set the relief diameter and bend label height, then confirm.
4. The resulting Nominal Unfold feature contains four 2D sketches: Cut, Bend (+), Bend (-), and Bend Angles. The Cut sketch is black in FreeCAD and all generated sketches have MakeInternals disabled.
5. To edit the options, double-click Nominal Unfold in the tree. The original model is hidden but retained. Recompute updates the linked sketches when the source changes.
6. Select the feature or one of its child sketches and click **Export DXF**.

### DXF layers

| Layer | ACI colour | Linetype / entity |
| --- | --- | --- |
| Cut | 7 (white/black depending on background) | CONTINUOUS |
| Bend | 3 (green) | CONTINUOUS — positive angle |
| Bend | 3 (green) | HIDDEN2 — negative angle |
| Bend | 3 (green) | TEXT — editable bend-angle labels |

The FreeCAD display colour of the Cut sketch is black; the exported DXF retains ACI 7. See [sample DXF](Examples/Sample_TangentRelief.dxf) for a demonstration of the tangent relief and line types.

## Limitations

- Designed for single sheet-metal solids with uniform thickness, planar faces and cylindrical bends (and supported sharp zero-radius bends).
- Only closed R0 Flat Hems with simple rectangular bend strips are supported. Where touching surfaces fuse, the feature may use the verified opposite sheet skin. Opposing or overlapping hems, obscured cutouts, and complex or trimmed hem bend strips can prevent a complete flat pattern.
- Complex curved surfaces, closed bend loops, multiple solids and some special zero-radius topologies may be unsupported.
- Automatic relief depends on the geometry. Short edges, existing reliefs, curved cut boundaries or large diameters may prevent relief construction.
- Non-circular curves may be discretized, with a nominal approximation tolerance of 0.02 mm in the development engine.
- The reference face may need reselection after major topology changes. Invalid or incomplete development is not exported.
- Generated sketches are output, not source geometry. Direct edits to them may be overwritten on recompute. Refold is not supported.

## Changes in v0.2.4

- Added geometric development of closed R0 Flat Hems, including signed bend labels, reliefs and DXF output. Ordinary bend calculations and DXF layers are unchanged.

## Support and license

Please use [GitHub Issues](https://github.com/leemyungsoo-maker/CAMPSMITH_SheetMetal/issues) for bug reports and suggestions. Include your FreeCAD version, operating system, steps to reproduce and error message. Share only models that you have permission to publish.

Licensed under **LGPL-2.1-or-later**. Includes an adapted component of [FreeCAD SheetMetal](https://github.com/shaise/FreeCAD_SheetMetal), originally by Alex Neufeld. See [NOTICE](NOTICE.txt), [LGPL license](LICENSE-LGPL-2.1.txt) and [GPL license](LICENSE-GPL-2.txt) for the original attribution and license texts.

Provided as-is, without warranty.
