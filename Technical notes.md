# GNM Face Transfer · implementation and verification

## What Google provides

The inspection used [google/GNM at 9873e61](https://github.com/google/GNM/tree/9873e611a3f2d6abb929a468d06880893bb2b16e), Python package version 3.0.0, and [GNM OpenXR Head 4.0](https://huggingface.co/google/gnm-v4/blob/e79c193317f634d9d608118cd15035fe7ed69a03/v4_0/gnm_openxr_head.npz). The package version and head version refer to different things.

- [gnm_numpy.py](https://github.com/google/GNM/blob/9873e611a3f2d6abb929a468d06880893bb2b16e/gnm/shape/gnm_numpy.py) exposes the NumPy model. [gnm_xnp.py](https://github.com/google/GNM/blob/9873e611a3f2d6abb929a468d06880893bb2b16e/gnm/shape/gnm_xnp.py) implements the forward pass. [gnm_common.py](https://github.com/google/GNM/blob/9873e611a3f2d6abb929a468d06880893bb2b16e/gnm/shape/gnm_common.py) applies the linear expression and identity bases before posing.
- [Google’s conversion code](https://github.com/google/GNM/tree/9873e611a3f2d6abb929a468d06880893bb2b16e/gnm/shape/conversion) separates the PCA head from the named OpenXR controls. GNM Prediction produces head parameters. Its mapper can produce the 68-channel frame accepted by the extension. Camera pose, body motion and identity are deliberately left out of this transfer.
- The downloaded file’s SHA-256 matched the official Hugging Face LFS digest `92b12b276fa9612c529ff58ff68847691ba31ec3551f498f8f7e32a5dc544229`. The full reference has 17,821 vertices, 35,324 triangles, 126 identity parameters and 68 expression controls.
- The build tool evaluated the upstream model with one active channel at a time and subtracted the neutral mesh. For all 68 channels, the maximum absolute discrepancy from the stored expression basis was 1.49 × 10⁻⁸ model units. The distributed surface retains the 11,460 exterior skin vertices, 22,636 triangles, 55 expression fields, sparse landmark coordinates and original channel order.

## What the add-on contributes

**Correspondence.** Automatic mode welds coincident UV splits for boundary detection only. It scores candidate eye and mouth rings on each material, then chooses a face frame and estimates the nose and chin. Manual mode builds a frame from the selected landmarks. Both methods operate in transformed coordinates and convert offsets back to mesh space when baking.

**Fit.** A regularized 3D biharmonic spline fits the neutral reference to target landmarks with additional outer support points. The nearest point on that surface provides a triangle and barycentric coordinates for each candidate vertex. Rim points use independent arc-length matching of upper and lower curves. GNM v4’s inner lip edges overlap slightly in rest position, so the source side that travels farther during jaw drop identifies the lower lip.

**Motion.** The target keeps its own Basis. GNM displacements are interpolated and scaled by feature proportions and artist settings. A spatial falloff limits motion behind the face, beyond the temples and below the chin. The optional vertex mask excludes zero-weight vertices. Automatic mode also compensates for aperture size on blinks. The example uses the original left and right blinks and the original A mouth as native contact guides. These guide the local seal, while GNM supplies the wider facial motion. The presets are authored mixes. They are not labeled emotion predictions from Google.

**Local protection.** The optional correction pass uses projected triangle area and edge length to reduce folds. It can change linearity between a composite key and a sum of individually baked keys. The add-on skips name collisions, rejects absolute shape keys and shared meshes, builds coordinates before writing, and rolls back keys added during a failed write. The working copy retains the rig relationship and shared materials.

## Test scope

| Test | Observed result |
| --- | --- |
| Blender 5.3.0, Windows | Extension built, validated, installed and enabled in an isolated profile. A regular installation also stayed enabled after a restart. |
| CC0 beta Sendagaya Shino | 2,339 vertices in Face. Skin slot 7, forward +Y. 1,839 candidate vertices including extra layers. |
| Original data | 41 original non-Basis keys, 10 new poses, 55 new controls. Geometry and original key values survived an additional bake with a nonzero original expression. |
| Local skin audit | Each new shape was evaluated separately at 1. No skin triangle normal reversed relative to Basis and no skin edge exceeded 2.5 times its original length. The maximum rounded ratio was 2.35. |
| Repeatability | The packaged extension recreated all 107 key blocks including Basis from the practice file with exactly matching float32 coordinates. Both examples reopened at neutral with their images packed. |
| FBX | A mesh-only Blender export and import kept all 106 non-Basis names. The largest absolute difference in per-key peak displacement was below 4 × 10⁻⁹ scene units. |
| Manual checks | Inspected the textured example, changed Smile and used Undo in Blender. Tested the angle switch, neutral toggle and wink weights in Chrome. |

The included verification JSON contains the installed-extension checks and per-key measurements. The triangle test specifically covers the skin material in the example. It does not check self-intersection, collisions with eyelashes or teeth, combinations of sliders, runtime performance or Unity import. A large orientation change can also result from intentional motion.

## Reproduce the build

The install ZIP contains the complete add-on code and offline surface. The same files are in `gnm_face` alongside `tools`. For an extension-only rebuild, run these commands from the project root with Blender available on PATH. Build in a fresh copy to preserve the distributed archive.

```powershell
blender --command extension build --source-dir gnm_face --output-file gnm_face-0.1.0.zip
blender --command extension validate gnm_face-0.1.0.zip
```

To regenerate the surface, check out the pinned Google source under `.work/GNM`. Put the pinned OpenXR model at `.work/gnm_openxr_head.npz`. Use an isolated Python 3.13 environment with NumPy, SciPy, absl-py, etils[epath,enp], typing_extensions, immutabledict, jaxtyping, opt-einsum and typeguard 2.13.3. Run `python tools/build_source.py` and rebuild the ZIP. The build script checks the source revision and model digest before evaluation.

For the sample generator, save [the pinned CC0 beta VRM](https://raw.githubusercontent.com/madjin/vrm-samples/e16eb187100149a315ad92c3c9968f1d5baa6c7d/vroid/beta/Sendagaya_Shino.vrm) as `.work/shino.glb`. The file already has a GLB container. Its SHA-256 is `1e177c1a7b14f783a9c48395831db8616260d3bddd4154cb2784b779adca49b5`. The generator checks the hash and the embedded CC0 license and restores shape-key names from the VRM primitive metadata.

Use a clean build folder. The following batch commands recreate the examples, tests and preview, replacing files of the same names. Keep the extension repository separate from your production profile.

```powershell
$env:BLENDER_USER_RESOURCES = Join-Path (Get-Location) '.work/test_profile'
$env:BLENDER_USER_EXTENSIONS = Join-Path $env:BLENDER_USER_RESOURCES 'extensions'
$env:BLENDER_USER_CONFIG = Join-Path $env:BLENDER_USER_RESOURCES 'config'
blender -b --factory-startup --command extension install-file --repo user_default --enable --no-prefs gnm_face-0.1.0.zip
blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python tools/demo.py -- fixture save
blender -b --factory-startup --disable-autoexec .work/import.blend --python-exit-code 1 --python tools/test_blender.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python tools/test_examples.py
blender -b --factory-startup --disable-autoexec 'Shino - GNM Face.blend' --python-exit-code 1 --python tools/audit.py
blender -b --factory-startup --disable-autoexec 'Shino - GNM Face.blend' --python-exit-code 1 --python tools/test_fbx.py
blender -b --factory-startup --disable-autoexec 'Shino - GNM Face.blend' --python-exit-code 1 --python tools/render_gallery.py
python tools/gallery.py
python tools/package.py
```

The add-on is independent of Google, pixiv and VRChat. Credits, change notices and license texts are in the extension ZIP.
