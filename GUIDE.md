# GNM Face Transfer · Blender prototype 0.1.0

Bake expressions from Google’s GNM v4 OpenXR Head onto an existing avatar as editable, relative shape keys. The extension runs inside Blender with the included surface file. It requires no network, account, GPU inference runtime or separate Python installation.

## Try the fitted example

- Open **Compare expressions.html** in a browser to see the reference and target side by side. Switch between the front and three-quarter views. **Show neutral** lets you check subtle changes. The arrow keys change poses.
- Open **Shino - GNM Face.blend** in Blender 5.3. Select **Face** if it is no longer selected. The example includes the model’s 41 original keys plus 65 generated keys. The viewport starts in Material Preview. Let the shaders finish compiling.
- Without the extension, open **Object Data Properties → Shape Keys**. Change **GNM • Smile** from 0 to 1. Add **GNM • jaw_drop** at 0.55 for the grin from the comparison page. Return both sliders to zero for neutral.
- With the extension enabled, open the **GNM Face** tab in the 3D Viewport sidebar. Press **N** if the sidebar is hidden. The triangle beside a slider previews that pose and zeroes the other generated sliders. **Reset GNM Sliders** leaves the original keys alone. Unpin the active key and turn off unrelated expressions to see a clean comparison.

## Install the extension

In Blender, open **Edit → Preferences → Get Extensions**, use the top-right menu and choose **Install from Disk**. Pick **gnm_face-0.1.0.zip** intact. Enable **GNM Face Transfer** if necessary. The ZIP is a Blender extension, so select the inner extension ZIP if you downloaded the complete kit.

The extension was tested on Windows with Blender 5.3.0. The manifest permits Blender 4.2 and newer. Other versions have not been verified. The example was saved in Blender 5.3.

## Transfer to your own mesh

To practice the entire bake without touching a production file, start with **examples/Shino - Base.blend**. It contains the 41 original keys and no generated keys.

1. Save a version of your file. Select one local mesh in Object Mode. Use a neutral Basis and an upright rest pose. The add-on reads base geometry before modifiers and armature posing.
2. Choose **Make Working Copy** if you want an isolated trial. This duplicates the mesh at the same position, keeps the armature link, hides the original in this view layer and disables the copy for rendering. To keep the copy for production, review driver targets and render visibility. Export only the intended mesh and rig.
3. Leave **Automatic** and **Skin slot** at −1, then click **Check Fit**. The detector looks for two eye openings and a mouth boundary on one material. It checks four horizontal directions with world Z up. For the example it finds slot 7, facing +Y. The coverage percentage counts candidate vertices within 15% of the inter-eye distance from the fitted reference. It is a proximity measurement, not an accuracy score.
4. If the skin shares a mesh with clothing or teeth, choose a **Mask** vertex group. Weight 0 protects a vertex. Weight 1 enables full motion. The skin slot and mask intersect. **Include face details** adds materials with recognized English naming patterns for eyebrows, lashes, lids, eye whites and FaceMouth on the same object. Turn it off to limit the effect to the selected slot. Separate mesh objects do not follow automatically.
5. Start with **One shape → Smile** or **10 expressions**. Click **Bake Shape Keys**. The extension appends keys with the prefix **GNM •** and sets their values to zero. It skips existing names. Give **Take** a new label such as **soft** to compare another version. The preview section appears above the fit settings and can be collapsed.
6. Inspect the face from both sides, especially at eyelid contact and the lip seam. Test speaking and smiling together. Lower the relevant strength or change the mask before generating a new take. Use Blender Undo to reverse a bake.

### If Automatic cannot find the face

Use **Manual** for a closed surface, unusual topology or a rotated head. Choose an explicit zero-based skin slot or a painted vertex group on a multi-material mesh. The eyedropper copies the active material slot number. Choose Basis and enter Edit Mode in vertex selection mode. Enable overlays if they are hidden.

Select a point or a small group of vertices and press the corresponding landmark button. The tool stores the mean of that selection. Deselect before each new point. Use **the avatar’s** right and left. Facing the avatar, its left is on your right.

- Set each eye center using the central upper and lower lid vertices together.
- Set both mouth corners, the nose tip and the bottom of the chin.
- Under **Extra landmarks**, set the middle of each lip seam and each upper and lower lid separately for a closer fit.

Return to Object Mode and choose **Check Fit**. Stored indices are specific to this mesh. Clear and replace the landmarks after a topology change. The six-point fallback gives less detail at the rims than automatic contour matching. A painted mouth or eyelid with no supporting geometry cannot be opened by a shape key.

## Motion settings and what the keys mean

| Option | Effect |
| --- | --- |
| Overall | Multiplies all target displacements. Start at 1.00. |
| Eyes and brows | Controls lid and brow movements. |
| Lower face | Controls cheek, nose, jaw and lip movements. |
| Depth | Scales GNM motion toward and away from the viewer. Reduce it if a flat face protrudes. |
| Native contact | Uses recognized existing blink and mouth-open shapes as local guides. Set to 0 to evaluate the transfer without artist keys. At 1 the central eyelids can follow the original blink completely, while the jaw guide blends up to 85% at the lips. |
| Reduce skin folds | Iteratively corrects local skin triangle reversals and extreme edge stretch. This cannot guarantee collision-free poses, especially in combinations. |

**10 expressions** contains Smile, two Smirks, Frown, Surprise, Focus, Pucker, Blink, Jaw open and Cheek puff. **15 essentials** is a subset of **55 controls**. **All 65 keys** includes the 10 expressions and 55 individual skin controls. Grin and Wink in the comparison page demonstrate combinations of these sliders.

The individual names follow the GNM v4 OpenXR model. **lips_toward** closes the mouth against **jaw_drop**. Driving it by itself at full strength can invert the lips. Its solo preview also enables the matching jaw key if present. The 8 eye-look and 5 tongue channels are excluded. Plan separate eye and tongue rigging.

### Bake one GNM frame

Choose **GNM pose from JSON** and enter a unique name. Paste one 68-number JSON array in the original v4 OpenXR model order or a dictionary of named weights, for example

```json
{"lip_corner_puller_l":0.75,"lip_corner_puller_r":0.75,"cheek_raiser_l":0.3,"cheek_raiser_r":0.3,"jaw_drop":0.4}
```

Weights must be finite numbers from 0 to 1. Unsupported gaze and tongue weights are ignored and counted. The add-on rejects unknown names, duplicates, empty motion and incorrect vector lengths. For outputs of the separate GNM Prediction pipeline, first use Google’s [PCA-to-OpenXR conversion](https://github.com/google/GNM/tree/9873e611a3f2d6abb929a468d06880893bb2b16e/gnm/shape/conversion). Serialize a single mapped frame with `json.dumps(openxr_parameters.tolist())`. Raw 383-dimensional PCA vectors are a different parameter space.

## Scope and handoff

The fitted file is a Blender test avatar converted from VRM via glTF. It contains packed images, an armature and a portrait camera. The original VRM runtime configuration, spring bones and exact toon shading are outside this example. The file is not ready for direct VRChat upload.

For FBX, reset previews, select only the intended mesh and armature and leave **Apply Modifiers** off to retain the tested shape-key path. Check the imported blendshapes in Unity. Map the desired keys to your avatar system explicitly. OpenXR channel names alone do not configure Unified Expressions, VRChat visemes, an FX controller or live face tracking. Keep the shapes you use and review the final mesh cost.

The test involved a single publicly available stylized avatar. Eyelashes, contact surfaces, geometry outside the skin slot, extreme proportions and combinations of controls still need artist review. The package does not include a webcam or video inference pipeline.

## Credits

The [Google GNM source](https://github.com/google/GNM/tree/9873e611a3f2d6abb929a468d06880893bb2b16e) and [v4 weights](https://huggingface.co/google/gnm-v4) are under Apache 2.0. The example is [pixiv’s CC0 Sendagaya Shino](https://vroid.pixiv.help/hc/en-us/articles/360013482714-Sendagaya-Shino). The extension code is GPL-3.0-or-later. The distribution includes the licenses, modifications and attribution in the extension ZIP.
