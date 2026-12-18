"""GNM Face Transfer for Blender."""

if __package__:
    try:
        import bpy
    except ModuleNotFoundError:
        bpy = None
    if bpy is not None:
        from .ui import register as register
        from .ui import unregister as unregister
