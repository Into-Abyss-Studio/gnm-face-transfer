# GNM Face Transfer

Bake facial expressions onto a VRChat avatar head in Blender. Fit the face once, then try **10 expressions** and **55 individual controls** as editable shape keys. The extension runs locally with a compact surface derived from Google’s GNM v4 OpenXR Head. Your mesh stays on your computer.

**[Download the Blender extension · v0.1.0](https://github.com/Into-Abyss-Studio/gnm-face-transfer/raw/refs/heads/main/gnm_face-0.1.0.zip)** · [Fitted example](https://github.com/Into-Abyss-Studio/gnm-face-transfer/raw/refs/heads/main/Shino%20-%20GNM%20Face.blend) · [Practice file](https://github.com/Into-Abyss-Studio/gnm-face-transfer/raw/refs/heads/main/examples/Shino%20-%20Base.blend) · [Full guide](GUIDE.md)

| | Grin | Wink | Surprise |
| --- | :---: | :---: | :---: |
| **GNM** | ![GNM reference grinning](docs/gnm-grin.webp) | ![GNM reference winking](docs/gnm-wink.webp) | ![GNM reference surprised](docs/gnm-surprise.webp) |
| **Shino** | ![Shino grinning](docs/avatar-grin.webp) | ![Shino winking](docs/avatar-wink.webp) | ![Shino surprised](docs/avatar-surprise.webp) |

*Blender renders from the same control weights on two different meshes. Grin and Wink combine multiple keys. Shino’s existing blink and mouth shapes help the lids and lips meet.*

## Install in Blender

1. Download **`gnm_face-0.1.0.zip`** using the extension link above. Leave it zipped. If you used GitHub’s **Code → Download ZIP**, extract that outer archive first and find `gnm_face-0.1.0.zip` inside.
2. In Blender, go to **Edit → Preferences → Get Extensions**. Open the menu in the upper right and choose **Install from Disk**. Select `gnm_face-0.1.0.zip` and confirm.
3. In **Preferences → Add-ons**, search for **GNM Face Transfer** and make sure it is enabled.
4. Move the pointer over the **3D Viewport** and press **N** if the sidebar is hidden. Open the **GNM Face** tab and select a mesh.

Tested on **Blender 5.3.0 for Windows**. The extension declares Blender 4.2 or newer. Use 5.3 for the sample files. No separate Python install, model download or online service is required.

## Try Shino first

Open **Shino - GNM Face.blend**. The **Face** mesh starts at neutral with 41 original keys and 65 generated keys. Let Material Preview finish loading.

- In **GNM Face → Preview keys → Poses**, click the triangle beside **Smile**. Drag a slider to change its strength.
- For the grin above, keep **Smile** at 1.0, switch to **Controls** and drag **jaw_drop** to 0.55. Clicking another triangle would solo that key.
- Click **Reset GNM Sliders** to return to neutral. This leaves the original keys alone.

For the interactive comparison, [download the full project ZIP](https://github.com/Into-Abyss-Studio/gnm-face-transfer/archive/refs/heads/main.zip) and extract it. Open **Compare expressions.html** in a browser to switch between the front and three-quarter views or compare a pose with neutral. The ZIP includes both examples and the smaller **gnm_face-0.1.0.zip** installer.

For a first bake, use **examples/Shino - Base.blend**, which contains only the original keys.

## Try your own avatar

1. Save a separate copy of your project. In **Object Mode**, select the mesh containing the face, with the head upright and the rig at rest.
2. In **GNM Face**, click **Make Working Copy**. This hides the original in the current view layer. The copy shares the rig and materials and starts with rendering disabled.
3. Start with **Automatic**, **Forward → Auto** and **Skin slot → −1**. Click **Check Fit**. Confirm the chosen material and direction. On the practice file, expect slot 7 and +Y.
4. Under **Transfer motion**, set **Create → One shape** and **Shape → Smile**. Click **Bake Shape Keys**. Use the preview triangle and inspect the mouth, teeth and eyelids from several angles.
5. If the result looks good, choose **10 expressions** or **All 65 keys** and bake again. Existing names are skipped. Use a new **Take** label to compare another version. Reset the sliders before exporting.

| If you see this | Try this |
| --- | --- |
| Automatic fit fails or picks the wrong face | Choose the skin material with the eyedropper. Use [six manual landmarks](GUIDE.md#if-automatic-cannot-find-the-face) if the openings are ambiguous. |
| Clothing or teeth move | Set a face-only vertex group in **Mask**. Zero-weight vertices stay still. Disable **Include face details** to isolate a single material. |
| Preview is missing or looks frozen | Select the baked mesh in Object Mode, expand **Preview keys**, clear the filter and unpin the active shape key. Check any drivers on the mesh. |
| A smile looks too strong | Reduce **Overall** or **Motion settings → Lower face** and bake a new take. |

## What transfers to VRChat

You get relative shape keys on the selected mesh. For FBX, export only the intended mesh and rig, leave **Apply Modifiers** off and check blendshapes in Unity. Review render visibility and drivers if you keep a working copy. Set up your own animation clips, visemes, expression mapping or tracking in Unity.

This is a prototype tested on one stylized head. Other meshes may need manual fitting or sculpting. Separate objects, gaze and tongue motion require additional rigging. Live tracking, Unity import and VRChat upload are outside the tested workflow.

## Documentation and source

- [User guide](GUIDE.md) covers manual fitting, masks, contact controls, alternate takes and importing a single OpenXR frame from JSON.
- [Technical notes](Technical%20notes.md) explain the upstream code, surface reduction, rebuild steps and test procedure.
- [Verification results](Verification.json) include 31 checks, the full example rebake and a Blender FBX round trip.
- [Extension source](gnm_face/) and [build and test tools](tools/) are included. The install ZIP matches the extension source.

If you report a problem, include your Blender version, the selected fit mode, the **Check Fit** message and what happened. Keep private or licensed avatar assets out of public issues.

## Credits and licenses

The extension code is [GPL-3.0-or-later](LICENSE). The bundled surface is derived from [Google GNM](https://github.com/google/GNM/tree/9873e611a3f2d6abb929a468d06880893bb2b16e) and the [GNM v4 model](https://huggingface.co/google/gnm-v4) under [Apache 2.0](gnm_face/Apache-2.0.txt). The example uses [pixiv’s CC0 beta Sendagaya Shino](https://vroid.pixiv.help/hc/en-us/articles/360013482714-Sendagaya-Shino). See [NOTICE](NOTICE.txt) for attribution and modifications. This project is independent of Google, pixiv and VRChat.
