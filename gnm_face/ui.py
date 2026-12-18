"""Operators and N-panel. All edits are explicit, single undo steps."""

import json

import bmesh
import bpy
import numpy as np
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from . import bridge, fit, recipes

CONTROLS = [(n, n.replace("_", " ").capitalize(), n) for n in fit.source()["names"].tolist()]
CHOICES = [(n, n, "Composite expression") for n in recipes.PRESETS] + CONTROLS


class GNM_Settings(bpy.types.PropertyGroup):
    method: EnumProperty(
        name="Fit",
        items=[
            ("AUTO", "Automatic", "Find eye and mouth openings on the skin"),
            ("MANUAL", "Manual", "Select facial landmarks in Edit Mode"),
        ],
    )
    front: EnumProperty(
        name="Forward",
        items=[("AUTO", "Auto", "Detect horizontal facing direction")]
        + [(k, k, "World forward axis") for k in fit.FRONTS],
    )
    slot: IntProperty(
        name="Skin slot",
        default=-1,
        min=-1,
        description="Zero-based material index. -1 searches all materials in Auto or uses all masked vertices in Manual",
    )
    group: StringProperty(
        name="Mask",
        description="Optional vertex group. Zero weight protects a vertex from every key",
    )
    layers: BoolProperty(
        name="Include face details",
        default=True,
        description="Add named brow, lash, eyeliner, lid, FaceMouth and EyeWhite materials to a skin slot",
    )
    pins: StringProperty(options={"HIDDEN"})
    topology: StringProperty(options={"HIDDEN"})
    info: StringProperty(options={"SKIP_SAVE"})
    detail: BoolProperty(name="Extra landmarks")
    pack: EnumProperty(
        name="Create",
        items=[
            ("POSES", "10 expressions", "Composite moods and mouth poses"),
            ("ONE", "One shape", "Choose a composite or a single channel"),
            ("POSE_JSON", "GNM pose from JSON", "One frame of GNM v4 OpenXR coefficients"),
            ("STARTER", "15 essentials", "Blinks, brows, jaw, smiles, frowns and puckers"),
            ("CONTROLS", "55 controls", "Named GNM OpenXR skin channels"),
            ("ALL", "All 65 keys", "Generate expressions and controls"),
        ],
    )
    single: EnumProperty(name="Shape", items=CHOICES)
    pose_json: StringProperty(
        name="JSON",
        maxlen=32768,
        description="One GNM v4 OpenXR array or named weights from 0 to 1",
    )
    pose_name: StringProperty(name="Name", default="Custom pose", maxlen=32)
    take: StringProperty(
        name="Take",
        maxlen=16,
        description="Optional suffix to bake another version without replacing earlier keys",
    )
    strength: FloatProperty(name="Overall", default=1.0, min=0.01, max=2.0, precision=2)
    upper: FloatProperty(name="Eyes and brows", default=1.0, min=0.0, max=2.0, precision=2)
    lower: FloatProperty(name="Lower face", default=1.0, min=0.0, max=2.0, precision=2)
    depth: FloatProperty(
        name="Depth",
        default=0.75,
        min=0.0,
        max=1.5,
        precision=2,
        description="Scale forward and back GNM motion",
    )
    contact: FloatProperty(
        name="Native contact",
        default=1.0,
        min=0.0,
        max=1.0,
        precision=2,
        description="Blend existing blink and open-mouth shapes at eyelids and lips. Zero for GNM alone",
    )
    advanced: BoolProperty(name="Motion settings")
    guard: BoolProperty(
        name="Reduce skin folds",
        default=True,
        description="Correct local triangle reversals and extreme stretch on the skin",
    )
    show_keys: BoolProperty(name="Preview keys", default=True)
    filter_keys: StringProperty(name="Filter", options={"SKIP_SAVE"})
    key_tab: EnumProperty(
        name="Show",
        items=[
            ("POSES", "Poses", "Composite and custom shapes"),
            ("CONTROLS", "Controls", "Individual channels"),
            ("ALL", "All", "Every generated key"),
        ],
    )


class GNM_Op:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return (
            context.object is not None
            and context.object.type == "MESH"
            and context.mode == "OBJECT"
        )

    def execute(self, context):
        try:
            return self.run(context, context.object, context.object.gnm_face)
        except (ValueError, RuntimeError, OSError, IndexError, np.linalg.LinAlgError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class GNM_OT_copy(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.working_copy"
    bl_label = "Make Working Copy"
    bl_description = "Duplicate the mesh in place, hide the original in this view layer and exclude the copy from rendering"

    def run(self, context, obj, p):
        bridge.validate(obj)
        new = obj.copy()
        new.data = obj.data.copy()
        new.name = obj.name + " • GNM"
        context.collection.objects.link(new)
        new.hide_render = True
        new.hide_set(False)
        obj.select_set(False)
        obj.hide_set(True)
        new.select_set(True)
        context.view_layer.objects.active = new
        self.report(
            {"INFO"},
            "Original hidden in viewport. Copy is viewport only until you enable rendering.",
        )
        return {"FINISHED"}


class GNM_OT_pin(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.set_pin"
    bl_label = "Store Landmark"
    bl_description = (
        "Assign the center of the current vertex selection. Left and right are the character’s"
    )
    pin: StringProperty()

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.object and context.object.type == "MESH"

    def run(self, context, obj, p):
        if self.pin not in fit.LABELS:
            raise fit.FitError("Choose a landmark.")
        if len(context.objects_in_mode) > 1:
            raise fit.FitError("Edit just one mesh at a time.")
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.index_update()
        selected = [v.index for v in bm.verts if v.select and not v.hide]
        if not 1 <= len(selected) <= 256:
            raise fit.FitError("Select 1–256 vertices for this landmark.")
        obj.update_from_editmode()
        signature = bridge.topology(obj.data)
        pins = bridge.pins_of(obj)
        if pins and p.topology != signature:
            raise fit.FitError("Topology changed. Clear landmarks before proceeding.")
        pins[self.pin] = selected
        p.pins = json.dumps(pins)
        p.topology = signature
        p.method = "MANUAL"
        p.info = ""
        return {"FINISHED"}


class GNM_OT_clear(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.clear_pins"
    bl_label = "Clear Landmarks"
    bl_description = "Forget stored vertex selections on this object"

    @classmethod
    def poll(cls, context):
        return (
            context.object
            and context.object.type == "MESH"
            and context.mode in ("EDIT_MESH", "OBJECT")
        )

    def run(self, context, obj, p):
        p.pins = ""
        p.topology = ""
        p.info = ""
        return {"FINISHED"}


class GNM_OT_check(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.check"
    bl_label = "Check Fit"
    bl_description = "Identify features and report coverage without creating keys"

    def run(self, context, obj, p):
        p.info = ""
        result, mask, _, _, world, _, _ = bridge.analyze(obj)
        coords = world @ result.rotation
        keep = (mask > 0) & (bridge.transfer.influence(coords, result) > 0)
        _, _, distance = bridge.transfer.correspond(coords[keep], result)
        ratio = int(round(100 * np.mean(distance <= 0.15)))
        target = f"Slot {result.material} • {result.direction}" if p.method == "AUTO" else "Manual"
        p.info = f"{target} • {len(distance):,} vertices\n{ratio}% near the fitted skin"
        if ratio < 70:
            self.report(
                {"WARNING"}, "Low surface coverage. Review the mask or landmarks before baking."
            )
        else:
            self.report({"INFO"}, p.info.replace("\n", ", "))
        return {"FINISHED"}


class GNM_OT_bake(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.bake"
    bl_label = "Bake Shape Keys"
    bl_description = "Append editable keys to this mesh from Basis. Existing names are skipped"

    def run(self, context, obj, p):
        stats = bridge.bake(obj)
        p.info = (
            f"Added {stats['added']} • skipped {stats['skipped']}\n"
            f"{stats['candidates']:,} vertices • {len(stats['contacts'])} native guides"
        )
        if stats["ignored"]:
            p.info += f"\nIgnored {len(stats['ignored'])} gaze/tongue weights"
        p.key_tab = (
            "ALL"
            if p.pack == "ONE"
            else "CONTROLS"
            if p.pack in ("CONTROLS", "STARTER")
            else "POSES"
        )
        p.filter_keys = ""
        self.report({"INFO"}, p.info.replace("\n", ", "))
        return {"FINISHED"}


class GNM_OT_preview(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.preview"
    bl_label = "Solo GNM Key"
    bl_description = "Zero the other GNM sliders and show this shape. Other artist keys stay as set"
    key: StringProperty(default="")

    def run(self, context, obj, p):
        names = bridge.managed(obj)
        if self.key and self.key not in names:
            raise fit.FitError("Choose a generated GNM key.")
        if obj.data.users > 1 or obj.data.library:
            raise fit.FitError("Use a local, single-user mesh for preview.")
        if obj.show_only_shape_key:
            raise fit.FitError("Unpin the current shape key before previewing.")
        pair = ""
        if self.key.startswith(bridge.PREFIX + "lips_toward"):
            pair = self.key.replace("lips_toward", "jaw_drop", 1)
            if pair not in names:
                self.report(
                    {"WARNING"}, "Lips toward is a closing corrective. Pair it with jaw_drop."
                )
        for name in names:
            obj.data.shape_keys.key_blocks[name].value = float(name in (self.key, pair))
        return {"FINISHED"}


def fold(layout, p, attr):
    opened = getattr(p, attr)
    layout.prop(p, attr, emboss=False, icon="TRIA_DOWN" if opened else "TRIA_RIGHT")
    return opened


class GNM_PT_panel(bpy.types.Panel):
    bl_label = "GNM Face Transfer"
    bl_idname = "GNM_PT_face_transfer"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "GNM Face"

    def draw(self, context):
        layout = self.layout
        obj = context.object
        if not obj or obj.type != "MESH" or context.mode not in ("OBJECT", "EDIT_MESH"):
            layout.label(text="Select a mesh to begin.", icon="MESH_DATA")
            return
        p = obj.gnm_face
        edit = context.mode == "EDIT_MESH"
        layout.label(text=obj.name, icon="MESH_DATA")
        if not edit:
            self.draw_preview(obj, p)
            layout.operator("gnm_face.working_copy", icon="DUPLICATE")
        box = layout.box()
        box.label(text="1   Fit the face")
        box.row(align=True).prop(p, "method", expand=True)
        if p.method == "AUTO":
            box.prop(p, "front")
        else:
            pins = bridge.pins_of(obj)
            if edit:
                box.label(text="Select vertices, then assign.")
                box.label(text="Use the avatar’s left and right.")
            else:
                box.label(text="Tab into Edit Mode to set points.")
            for i, k in enumerate(fit.LABELS):
                if i == 6 and not fold(box, p, "detail"):
                    break
                op = box.operator(
                    "gnm_face.set_pin",
                    text=fit.LABELS[k],
                    icon="CHECKMARK" if k in pins else "RADIOBUT_OFF",
                )
                op.pin = k
            if pins:
                box.operator("gnm_face.clear_pins", icon="LOOP_BACK")
        row = box.row(align=True)
        row.prop(p, "slot")
        if obj.active_material:
            row.operator("gnm_face.use_material", text="", icon="EYEDROPPER")
        if 0 <= p.slot < len(obj.material_slots):
            box.label(text=obj.material_slots[p.slot].name, icon="MATERIAL")
        elif p.slot < 0:
            box.label(
                text="−1 searches all slots" if p.method == "AUTO" else "−1 uses the whole mask"
            )
        box.prop_search(p, "group", obj, "vertex_groups", icon="GROUP_VERTEX")
        box.prop(p, "layers")
        if edit:
            layout.label(text="Return to Object Mode to bake.")
            return
        box.operator("gnm_face.check", icon="VIEWZOOM")
        if p.info:
            for line in p.info.splitlines():
                box.label(text=line)
        box = layout.box()
        box.label(text="2   Transfer motion")
        box.prop(p, "pack")
        if p.pack == "ONE":
            box.prop(p, "single")
        if p.pack == "POSE_JSON":
            box.prop(p, "pose_name")
            box.prop(p, "pose_json")
            box.label(text="68 values or named weights")
        box.prop(p, "strength", slider=True)
        if fold(box, p, "advanced"):
            for n in ("upper", "lower", "depth", "contact"):
                box.prop(p, n, slider=True)
            box.prop(p, "guard")
        box.prop(p, "take")
        box.label(text="New take for a second version.")
        row = box.row()
        row.scale_y = 1.35
        row.operator("gnm_face.bake", icon="SHAPEKEY_DATA")

    def draw_preview(self, obj, p):
        layout = self.layout
        managed = bridge.managed(obj)
        if not managed:
            return
        box = layout.box()
        if fold(box, p, "show_keys"):
            if obj.data.users > 1 or obj.library or obj.data.library:
                box.label(text="Use a single-user copy.")
                return
            box.operator("gnm_face.preview", text="Reset GNM Sliders", icon="LOOP_BACK").key = ""
            control_names = set(fit.source()["names"].tolist())
            control = {n: n[len(bridge.PREFIX) :].split(" [")[0] in control_names for n in managed}
            mixed = any(control.values()) and not all(control.values())
            if mixed:
                box.row(align=True).prop(p, "key_tab", expand=True)
            if len(managed) > 10:
                box.prop(p, "filter_keys", icon="VIEWZOOM")
            for name in managed:
                label = name[len(bridge.PREFIX) :]
                if mixed and p.key_tab != "ALL" and control[name] != (p.key_tab == "CONTROLS"):
                    continue
                if len(managed) > 10 and p.filter_keys.casefold() not in label.casefold():
                    continue
                if label.startswith("lips_toward"):
                    box.label(text="Pair with jaw_drop", icon="INFO")
                row = box.row(align=True)
                row.prop(obj.data.shape_keys.key_blocks[name], "value", text=label, slider=True)
                row.operator("gnm_face.preview", text="", icon="PLAY").key = name


class GNM_OT_material(GNM_Op, bpy.types.Operator):
    bl_idname = "gnm_face.use_material"
    bl_label = "Use Active Material"
    bl_description = "Use the object’s current active material as the skin slot"

    def run(self, context, obj, p):
        p.slot = obj.active_material_index
        p.info = ""
        return {"FINISHED"}


CLASSES = (
    GNM_Settings,
    GNM_OT_copy,
    GNM_OT_pin,
    GNM_OT_clear,
    GNM_OT_material,
    GNM_OT_check,
    GNM_OT_bake,
    GNM_OT_preview,
    GNM_PT_panel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.gnm_face = PointerProperty(type=GNM_Settings)


def unregister():
    del bpy.types.Object.gnm_face
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    fit.source.cache_clear()
