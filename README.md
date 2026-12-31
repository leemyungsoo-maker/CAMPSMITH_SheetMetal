# CAMPSMITH Sheet Metal

A FreeCAD sheet metal workbench for practical fabrication, developed by **CAMPSMITH LAB**.

[한국어 사용 설명서](README_KO.txt) · [Report an issue](https://github.com/leemyungsoo-maker/CAMPSMITH_SheetMetal/issues)

**Version 0.5.14**

CAMPSMITH Sheet Metal is an independent workbench for sharp zero-radius folding and generating nominal 2D flat patterns from folded sheet-metal models. It does not replace or modify the standard FreeCAD SheetMetal workbench.

## Features

- **Hole Pattern (Sketcher):** create constrained equal-diameter circular holes from a line, closed quadrilateral or full circle in an editable sketch.
- **Multi-Body Pocket:** cut several independent Bodies using one shared master sketch, with linked native Pockets and automatic updates.
- **Create Body / Create Sketch:** native Part Design commands available directly in the CAMPSMITH toolbar.
- **Flange:** native SheetMetal Make Wall solver, with CAMPSMITH defaults (R0, Auto Miter off, Round relief, width/depth 1 mm, Relief Cuts off).
- **Corner Round:** round convex square sheet corners using an exact quarter-arc cut through the selected thickness edge, with multi-edge selection, live preview and linked DXF output.
- **Sharp Fold:** folds a single uniform sheet along a straight sketch line with an exact zero inner radius and an outer radius equal to sheet thickness. The 3D feature remains linked to its source and bend sketch.
- **Nominal Unfold:** generates linked 2D sketches of the cut profile, positive and negative bend lines, and bend angle labels. No additional 3D unfolded solid is created.
- **Zero Bend Deduction (Inside):** uses nominal inside dimensions, without a K-factor input. For example, a U-shaped part with nominal inside dimensions of 100 + 10 + 10 mm develops to 120 mm.
- **Automatic updates:** edits to the source model trigger regeneration on document recompute. Double-click the Nominal Unfold feature to adjust relief and label options.
- **Flat Hem:** supports closed 180° hems with zero inner radius. Nominal development is the sum of the two straight-leg lengths; hem labels are signed +180° / -180°. Open, teardrop and rolled hems are not supported.
- **Optional tangent relief:** automatic diameter equal to sheet thickness, or one manual diameter D. Ordinary corners use three R=D/2 arcs; the extending side of a recognized flush-contact corner uses R=D. With relief off the extended side retains a square D/2 clearance.
- **Bend Slit:** manufacturing-only cuts along a bend, derived from nearby cutouts or manual distances, without altering the folded solid.
- **Optional folded views:** individually selectable four 1:1 orthographic projections of the original folded solid, aligned around the selected-reference-face flat pattern; sharp and silhouette edges plus hidden lines, without tangent seams. Default on for new commands.
- **Export DXF:** R2000, millimetres, 1:1 scale, with structured layers, signed bend lines and editable angle text.
- Supports selection of either an inside or outside planar reference face, including supported zero-inner-radius (R0) bends. The chosen face determines bend direction.

> **Important:** Nominal Unfold is a geometric development method, not a material-calibrated flat pattern. It does not calculate actual material stretch or press-brake bend allowance. Verify dimensions and process allowances before manufacturing.

## Installation

FreeCAD 1.0 has been used for kernel and GUI development tests, and FreeCAD 26.3 on Windows for interactive use during development. Other versions and platforms are not guaranteed. No extra Python packages are required. **Flange requires the separate SheetMetal add-on** (tested with the v0.8.31 and v0.8.32 APIs). The other commands do not require it.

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

## Flange

1. Select one or more edges on the same sheet (current Body Tip or a Part solid), then click **Flange**. Optionally select a native offset/angle reference.
2. The native SheetMetal Flange properties panel opens with live recompute. Independent defaults: Bend Radius 0 mm, Material Outside, Leg length, 90° angle, K-factor 0.4, Auto Miter off, Relief Cuts off, Round, Width 1 mm, Depth 1 mm. Thickness Outside is supported at R0 and has the same geometry as Material Outside; its stored setting is retained if the radius later changes.
3. In **Offsets**, check **Relief Cuts** to enable reliefs. **Relief at zero/small gaps** (on for new Flanges) additionally cuts eligible parent-sheet material at ends with a gap at or below the native minimum; it does not change the gap or cut a touching cover flange. Unchecking Relief Cuts disables cuts without clearing width/depth.
4. The Offsets tab displays enlarged temporary blue A and orange B markers. **Align A/B directions** (on for new Flanges) uses the first selected edge in each parallel family to align both the actual Gap/Extend geometry and markers. Turn off to use native independent directions; then with certain negative offsets, click a Gap or Extend field to see its direction. Markers follow the model in 3D and disappear when leaving Offsets or closing the task panel. Existing Flanges keep both new options off to preserve their geometry; enable them explicitly when editing.
5. Confirm to create a linked Flange feature. Double-click to edit. Each Flange retains its own Relief Cuts setting; no original SheetMetal defaults are changed.
6. Nominal Unfold preserves native reliefs and excludes the associated bends from additional tangent relief generation. Shared corners with an excluded bend retain the native geometry. Recognized flush-contact extension clearance is independent of rounded relief.

## Corner Round

1. Select one or more straight thickness-direction edges of convex 90-degree sheet corners on the same current solid Tip.
2. Click **Corner Round** and enter Radius (default 1 mm). The viewport previews the exact circular cut.
3. Confirm to create a parametric feature. Double-click to edit the radius. Cancel restores the source, visibility and previous values.
4. Use Nominal Unfold on the resulting solid. The corner arc is retained in the flat Cut sketch and DXF; modeled flange reliefs remain excluded from duplicate automatic relief.

The command cuts a quarter-arc wedge bounded by the selected edge length rather than invoking the OCC Fillet algorithm. It supports square profile corners, including the exposed tip of a contacting cover flange. It rejects concave, curved, split or interrupted thickness edges, overlapping cuts and invalid radii. It is not a general solid fillet or a bend-radius tool. Verify the selected edge and material clearance before machining.

## Sharp Fold

1. Make a sheet-metal solid. Create a sketch with one non-construction straight line on a planar sheet face, extending across its full width.
2. Select the face and Ctrl-select the sketch (either order).
3. Click **Sharp Fold**. The task panel immediately previews the fold in the 3D view. Enter Bend Angle (0.01–180°), use Flip Direction to reverse the fold, and Flip Moving Side to swap the fixed and moving regions. The preview updates as you change the options.
4. Confirm to create a parametric solid feature. In a PartDesign Body it becomes the new Tip; otherwise it is a Part feature. Double-click the feature to edit its options. Unbend displays the unchanged input model. Cancel discards the preview and restores the original model and visibility.
5. Select a face of the Sharp Fold result and use Nominal Unfold to make the 2D flat pattern.

The radius is fixed at zero; no radius or K-factor input is needed. Position is fixed to Intersection of Planes: at zero nominal bend width all bend-line positions coincide. The source face and sketch links remain editable in the feature's Data properties. No existing SheetMetal commands or defaults are modified.

## Hole Pattern (Sketcher)

1. Edit a sketch and select **one straight line**, **four connected straight sides** of a simple quadrilateral, or **one full circle**. Click **Hole Pattern** in the **CAMPSMITH Sketch Tools** toolbar in Sketcher. No modification of native Sketcher files or preferences is required.
2. The dialog detects the selection. Enter Quantity and Diameter. For a line, Quantity includes the two endpoints; Exclude both ends leaves Quantity minus two internal holes. For a full circle, Start angle sets the first hole direction and the others are evenly spaced by angle.
3. For a quadrilateral, Quantity is the total corner-inclusive hole count. Enter an even number (at least 4); for four equal sides use a multiple of 4. The total is allocated to the four sides in proportion to their lengths, preserving the same division count for equal-length sides. Each side is individually equally divided, so different-length sides can have slightly different pitch. Each corner receives exactly one circle. Open, crossed and degenerate guides are rejected.
4. The selected guide becomes construction geometry; the original guide and its dimensions are retained. Equal-length construction segments (or radial construction lines with angles) constrain the hole centers. The circles are ordinary closed geometry, all with Equal constraints and one driving Diameter. Edit the original guide length or diameter, a segment pitch (if not already constrained by the overall length), or circular Start angle to update the pattern. Quantity is fixed at creation; delete and recreate the pattern to change the count. A large resize may require checking hole clearance again.
5. The tool rejects initially overlapping/touching holes and circles overlapping existing circles. The result is native Sketcher geometry and can be used by normal Pocket or Multi-Body Pocket. No script is needed to recompute the sketch.

## Multi-Body Pocket

1. Use **Create Body** to make a separate master Body (for example, Rivet Holes). Use **Create Sketch** to draw closed profiles, e.g. circles, slots or rectangles, at the actual position of the holes.
2. Close sketch editing. Ctrl-select the master sketch in the tree and the target Bodies (or their solid faces) in any order. Do not select the master Body as a target.
3. Click **Multi-Body Pocket**. The task panel previews the native linked cuts on all selected Bodies. Choose Start (Profile plane or Offset), Direction (One side, Two sides, Symmetric), and Type (Dimension or Through all). Set the length(s), offset and Reversed as applicable. The default is Profile plane, One side, Through all; select Symmetric to cut both sides of the sketch as in previous versions. On FreeCAD versions without native Pocket start offsets, Offset is unavailable. Confirm with OK, or Cancel to restore the original model. Each target receives a native ShapeBinder and Part Design Pocket, retains the previous Tip's overall appearance, and uses **Refine off** to preserve flange contact seams. Existing Pocket features are unchanged.
4. Edit the original master sketch to change the location, size or number of holes, and recompute. Each linked Pocket updates independently. Existing Nominal Unfold features referencing the affected Bodies also update; if a change alters the reference face topology, reselect that face as necessary.
5. Each target must have a valid single-solid Tip and intersect the cutting profile. Invalid previews are reported in the task panel; correct the options or cancel the whole batch. Bodies remain separate. Undo/redo groups creation into one operation.

Use a master sketch independent of the target Bodies, to avoid circular dependencies. The ShapeBinder's TraceSupport property preserves relative Body/Part placements. If a later edit makes a pocket invalid, inspect the native feature's status before exporting its flat pattern.

## Nominal Unfold usage

1. Select a planar face of the finished, single-solid sheet-metal model.
2. Click **Nominal Unfold**.
3. Enable **Apply corner and bend-end relief** if required. **Automatic (Sheet Thickness)** is on by default and uses D=sheet thickness; turn it off to enter one manual D. This setting also controls square extension clearance when relief is off. Set the bend label height. **Generate folded views** is checked by default; set View spacing (default 20 mm), or uncheck it for a cutting-only flat pattern. Then confirm.
4. The resulting Nominal Unfold feature contains Cut, Bend (+), Bend (-), and Bend Angles. With folded views enabled, Folded Views and Hidden Lines contain the surrounding orthographic views. The Cut sketch is black in FreeCAD and all generated sketches have MakeInternals disabled. Existing features retain the flat-only setting until edited.
5. To edit the options, double-click Nominal Unfold in the tree. The original model is hidden but retained. Recompute updates the linked sketches when the source changes.
6. Select the feature or one of its child sketches and click **Export DXF**.

### DXF layers

| Layer | ACI colour | Linetype / entity |
| --- | --- | --- |
| Cut | 7 (white/black depending on background) | CONTINUOUS — flat cut and folded visible edges |
| Cut | 2 (yellow, per-entity override) | HIDDEN2 — folded hidden edges |
| Bend | 3 (green) | CONTINUOUS — positive angle |
| Bend | 3 (green) | HIDDEN2 — negative angle |
| Bend | 3 (green) | TEXT — editable bend-angle labels |
| Dimension | 1 (red) | DIMENSION geometry |
| Dimension | 2 (yellow, per-entity override) | Dimension text and Draft TEXT |

> **Cutting-only export:** folded views deliberately use the same Cut layer as the flat profile. Disable Generate folded views before exporting for a laser/CAM machine.

The FreeCAD display colour of the Cut sketch is black; the exported DXF retains ACI 7. See [sample DXF](Examples/Sample_TangentRelief.dxf) for a demonstration of the tangent relief and line types.

## Limitations

- Sharp Fold requires a single uniform-thickness sheet solid, one straight sketch line on a planar sheet face, and connected fixed and moving regions with uniform rectangular hinge cross-sections. It rejects collisions, partial folds and nonuniform or already bent cross-sections. The sketch must extend across the full fold.
- A hole passing through the fold line can produce multiple bend segments. Although Sharp Fold can make some of these solids, Nominal Unfold may not be able to develop them; fully overlapping 180° legs also may not develop.
- The Sharp Fold sketch and source must share a Body or part/container. If the selected options cannot produce a valid solid, the task panel displays the error without keeping a stale preview.

- Designed for single sheet-metal solids with uniform thickness, planar faces and cylindrical bends (and supported sharp zero-radius bends).
- Only closed R0 Flat Hems with simple rectangular bend strips are supported. Where touching surfaces fuse, the feature may use the verified opposite sheet skin. Opposing or overlapping hems, obscured cutouts, and complex or trimmed hem bend strips can prevent a complete flat pattern.
- Complex curved surfaces, closed bend loops, multiple solids and some special zero-radius topologies may be unsupported.
- Automatic relief depends on the geometry. Short edges, existing reliefs, curved cut boundaries or large diameters may prevent relief construction.
- Non-circular curves may be discretized, with a nominal approximation tolerance of 0.02 mm in the development and folded-view engines. Folded views use the built-in Part/TechDraw exact HLR APIs; complex geometry may take additional calculation time. Disable folded views if not needed.
- The reference face may need reselection after major topology changes. Invalid or incomplete development is not exported.
- Generated sketches are output, not source geometry. Direct edits to them may be overwritten on recompute. Refold is not supported.

## Changes in v0.5.14

- Fix successive Material Inside flanges on split sheet edges. For negative wall offsets, identify the slice segment that overlaps the selected straight edge rather than the first arbitrary segment of the face slice. Preserve the selected bend span, physical A/B alignment, native reliefs and the original stored gap values. Unrelated, interrupted or genuinely too-short spans are rejected rather than creating incorrect geometry.
- Regression-tested consecutive partial flanges on opposite edges, with 0 and 1 mm inner radii, both alignment and relief settings, and Nominal Unfold from both sheet skins.

## Changes in v0.5.13

- Multi-Body Pocket opens a live native Pocket preview with shared Start, Direction and Type options, retaining linked profiles, independent Bodies, Refine off and previous appearance. The whole batch is committed or canceled as one operation. Start Offset and independent side types use the newer native Pocket API.
- Fix missing Bend Slit CUT segments when automatic relief is enabled, including flat patterns represented by multiple/compounded faces.
- Export Draft Hangul text and dimension text overrides as editable Unicode-escaped DXF entities using the CSM_KOREAN style (malgun.ttf). Existing ASCII annotations and bend labels keep txt.shx; dimension lines remain red, text yellow. A target CAD needs the Korean font or a suitable font substitution; verify rendering there.

## Changes in v0.5.12

- Flange Gap A/B and Extend A/B accept zero or positive values; legacy negative offsets are preserved until edited. Simultaneous positive Gap and Extend now retain the collapsed seam as a single Cut line in Nominal Unfold, including the case with native relief cuts.
- **Bend Slit:** select a straight edge along the bend, then Ctrl-select one or more internal cutout edges on either adjacent panel. Automatic length projects the entire selected cutout boundary onto the bend axis. Alternatively select just the bend edge and set Start and Length manually. Extend A/B adds length at each end, measured from the selected edge's first endpoint toward its last. Double-click the red overlay feature to edit. The source solid is unchanged; the linked Nominal Unfold uses Cut (one line, no slot width) instead of Bend over the slit. Overlapping slits merge. A slit must leave part of the bend connected. The 3D overlay is a visual indication, not a cut in the solid.
- Nominal Unfold: select Top, Bottom, Left and Right views individually, with all four on by default. Existing layer structure remains unchanged.
- Export DXF: Ctrl-select the Nominal Unfold and the Draft Text and Dimension objects to include. The Dimension layer uses ACI 1 (red); dimension geometry is red and dimension text plus independent text uses ACI 2 (yellow). DXF contains editable DIMENSION and TEXT entities. Standard XY-plane linear, radial, diameter and angular dimensions are supported; annotation font remains txt.shx, ASCII with degree/diameter/plus-minus escapes. Non-ASCII text including Hangul is rejected rather than corrupted. Specialized Draft display styles, non-mm units and non-XY annotations are not supported; check output in the target CAD before production.

## Changes in v0.5.11

- Fixed zero-radius Thickness Outside flanges by using the geometrically equivalent Material Outside solver path without changing the stored wall position. Positive-radius behavior is unchanged.
- New Flanges use independent CAMPSMITH defaults, not the remembered SheetMetal preferences. Saved feature settings are preserved.
- Corner Round preview errors are displayed in red; successful preview messages use the normal text color.

## Changes in v0.5.10

- Multi-Body Pocket now creates native Pockets with Refine off to preserve flush-contact flange seams, covering extensions and nominal reliefs in the unfolded profile. Existing Pocket features are not changed automatically.

## Changes in v0.5.9

- Fixed Hole Pattern toolbar activation during Sketcher edit mode by registering the command with the native ForEdit flag.

## Changes in v0.5.8

- Added Hole Pattern to the Sketcher workbench using a dedicated CAMPSMITH toolbar. Native line, quadrilateral and circular arrays, with editable dimensions and shared hole diameter.
- Quadrilateral arrays allocate an even total quantity by perimeter and retain one circle at each corner. Equal side lengths share the same number of divisions.
- Multi-Body Pocket inherits each target's previous Tip appearance (uniform material/color and supported view properties). Per-face coloring is not remapped after topology changes.

## Changes in v0.5.7

- Recognize a thickness-wide, thickness-high covered-flange step with two perpendicular bend ends. When relief is enabled, replace the small hook with three tangent R=D/2 arcs and a straight D/2 clearance along the full short vertical shoulder. The original square step is unchanged when relief is disabled.
- Preserve automatic/manual diameter, bend endpoints prior to clipping, and existing regular and connected relief rules. Tested 1, 2 and 3 mm material, both reference skins, multiple diameters, sketches and DXF on FreeCAD 1.0 / SheetMetal 0.8.31.

## Changes in v0.5.6

- Recover hidden R0 flange skins at exact face-to-face contact using the complete cylindrical tangent seam, opposite planar skin and verified sheet material on both sides. This restores all bends and the full nominal outline without changing the model, gaps, or extensions.
- Support refined Part Design body mirrors of these contacting flanges, including merged continuous bend lines. Incomplete or ambiguous recovered skins still fail rather than export a partial pattern.
- Join nearby ordinary bend-end reliefs along a continuous straight/concave perimeter chain using tangent arcs of R=D/2 and connecting straight segments. Preserve the selected diameter; unsupported collisions, convex chains and contacts with other cuts still report an error.
- Test inside/outside reference faces, relief on/off, automatic and manual diameters, native body mirrors, DXF and linked sketches on FreeCAD 1.0 / SheetMetal 0.8.31. The model and native SheetMetal are not modified.

## Changes in v0.5.5

- Flange recognizes the exposed shorter edge of a sheet next to an unextended contacting flange, even when the opposite parallel edge is longer. The actual sheet thickness and selected span are preserved; no automatic gap or extension is added.
- Reject a longer outer edge that would extend into the touching flange when its native thickness inference is incorrect. Select the exposed shorter edge instead.
- Use the same edge recognition for the A/B markers. Installed SheetMetal is not modified.

## Changes in v0.5.4

- Add Corner Round with a default 1 mm radius, multi-edge selection, live preview, editable linked solid and persistent feature settings.
- Preserve quarter-circle profile corners and existing flange reliefs in Nominal Unfold and DXF. Recognize thickness-extruded round walls as cut boundaries, and allow split circular end edges of an otherwise intact R0 bend.
- Group Nominal Unfold options into Relief, Bend Labels and Folded Views without changing their calculation.
- Tested plain sheet, contacting cover flanges at R1/R2/R3, inside/outside references, model edits, DXF, save/reopen, undo and task-panel interaction in FreeCAD 1.0 / SheetMetal 0.8.31. Windows 26.3 rendering remains to be checked.

## Changes in v0.5.3

- Fix Nominal Unfold when a modeled bend-end relief shortens the retained contact seam of a covering flange. Recognize the full rectangular cap using its axial span and the actual overlapping seam segment instead of requiring equal seam/edge lengths.
- Preserve the modeled relief arcs in the outer cut outline, the extended-side D/2 clearance and tangent corner-relief radii on either reference skin. Prevent spurious interior outlines at these contacts.
- Regression tests check both reference faces, 0 and 1 mm gaps, four modeled arcs, additional automatic corner reliefs and actual sketch/DXF generation. No Flange modeling changes.

## Changes in v0.5.2

- Double the size of the temporary viewport A/B labels.
- Align actual Gap A/B and Extend A/B directions on parallel selected edges (optional; enabled for new Flange features).
- Add independent relief at eligible zero/small-gap bend ends, using the selected width, depth and shape, without moving the flange or cutting the touching cover sheet.
- Existing features retain the legacy calculation until the new options are explicitly enabled. The installed SheetMetal files and global defaults remain unchanged.
- Tested with FreeCAD 1.0 and SheetMetal 0.8.31; verify the new options and 3D presentation on Windows FreeCAD 26.3.

## Changes in v0.5.1

- Flange Offsets tab: blue A and orange B markers on the selected reference edges, using the native SheetMetal first-bend parameter direction. No saved annotation geometry; markers are non-pickable and removed when switching tabs or ending the command.
- Resolve coplanar butt-contact seams between independently bent perpendicular-axis flanges, including folds that touch a neighboring flange end. Require corresponding seams on both sheet skins and an alternate connection through actual bends. Real closed bend loops remain unsupported.
- Retain verified coplanar contact seams in folded orthographic views.
- Regression-tested with FreeCAD 1.0 and SheetMetal v0.8.31, including native directional Gap/Extend edits, placed Bodies and GUI task/scene lifecycle. Actual viewport rendering on Windows FreeCAD 26.3 is not yet verified.

## Changes in v0.5.0

- New Flange command with native live preview and independent Relief Cuts toggle; default R0, Auto Miter off, Round, width and depth 1 mm.
- Automatic or manual relief diameter. Existing Nominal Unfold features retain the previously stored manual diameter on restoration.
- For recognized perpendicular flush-contact extensions (Extend A/B equal to thickness), centre and ordinary blend R=D/2, extended-side blend R=D. With relief disabled, create only the straight D/2 clearance. Each detected end is handled independently.
- Preserve native Flange reliefs by identifying the bends produced by each feature. Coverage is limited to identifiable cylinders in the source feature chain; arbitrary downstream transformations or erased seams can prevent recognition.
- Tested in FreeCAD 1.0 with SheetMetal v0.8.31, including mixed enabled/disabled flange features, Body placement, save/reopen, linked sketch and DXF regression tests. Windows FreeCAD 26.3 GUI still requires verification.

## Changes in v0.4.2

- Add corner reliefs for thickness-wide flange extensions whose bend-line intersection lies inside the developed outline. The relief circle is centered at the bend intersection. Three tangent arcs use radius D/2, with an extended-flange straight tangent offset exactly D/2 from the bend line.
- The extended-flange corner relief requires the recognized perpendicular step geometry and a radius no greater than the flange extension. If the selected diameter cannot fit the outline, reduce it. Ordinary reliefs and relief-off patterns are unchanged.

## Changes in v0.4.1

- Preserve extended flanges at flush contacting sheet corners (for example Extend A/B equal to the sheet thickness). Distinguish the contacting end cap from the neighboring sheet skin and recover the verified extended exterior profile if the inside skin is fused.
- Retain geometrically verified coplanar contact seams in the folded views; visible lines take priority over coincident hidden lines. Ordinary fillet/tangent seams remain omitted.
- Requires the corresponding corner boundary to remain in the source BRep. Fully refined-away seams and arbitrary overlapping/partial-contact configurations cannot be inferred reliably.

## Changes in v0.4.0

- Added native Create Body and Create Sketch commands to the workbench toolbar.
- Added linked Multi-Body Pocket with symmetric Through all cut, independent target Bodies, and atomic undo/redo.
- Tested master edits, nested placements, FCStd save/reopen, and linked Nominal Unfold updates in FreeCAD 1.0.

## Changes in v0.3.2

- Optional four-direction folded views, aligned to the selected reference face, with adjustable spacing and automatic model updates.
- Suppress tangent seams while retaining silhouettes and actual hidden edges. Hidden DXF edges are ACI 2 / HIDDEN2 on Cut.
- Recolored the upstream Fold a Wall icon for Sharp Fold.

## Changes in v0.3.1

- Sharp Fold opens a native task panel with a live 3D preview for angle, direction, moving side and Unbend, including when editing an existing Sharp Fold feature.
- Cancel restores the original settings and model visibility; temporary geometry is removed.
- Nominal Unfold and DXF output remain unchanged.

## Changes in v0.3.0

- Added independent parametric Sharp Fold tool with zero inner bend radius, reversible fold/side, Unbend and editable angle. Added regression tests for solid geometry, linked Body, input sketch changes and save/reopen.
- Nominal Unfold and DXF export remain unchanged.

## Changes in v0.2.4

- Added geometric development of closed R0 Flat Hems, including signed bend labels, reliefs and DXF output. Ordinary bend calculations and DXF layers are unchanged.

## Support and license

Please use [GitHub Issues](https://github.com/leemyungsoo-maker/CAMPSMITH_SheetMetal/issues) for bug reports and suggestions. Include your FreeCAD version, operating system, steps to reproduce and error message. Share only models that you have permission to publish.

Licensed under **LGPL-2.1-or-later**. Includes an adapted component of [FreeCAD SheetMetal](https://github.com/shaise/FreeCAD_SheetMetal), originally by Alex Neufeld. See [NOTICE](NOTICE.txt), [LGPL license](LICENSE-LGPL-2.1.txt) and [GPL license](LICENSE-GPL-2.txt) for the original attribution and license texts.

Provided as-is, without warranty.
