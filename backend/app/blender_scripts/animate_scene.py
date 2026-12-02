"""Trusted StoryForge animation runner. Input is schema-validated JSON, never Python/story text."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def _contract_path() -> Path:
    if "--" not in sys.argv:
        raise RuntimeError("Missing StoryForge animation contract argument.")
    return Path(sys.argv[sys.argv.index("--") + 1]).resolve(strict=True)


def _inside(path: str, root: Path) -> Path:
    target = Path(path).resolve()
    if not target.is_relative_to(root):
        raise RuntimeError("An output path escaped the animation job directory.")
    return target


def _import_asset(path: Path, extension: str, display_name: str) -> list:
    before = set(bpy.data.objects)
    if extension == ".blend":
        with bpy.data.libraries.load(str(path), link=False) as (source, target):
            target.objects = list(source.objects)
        for item in target.objects:
            if item is not None:
                bpy.context.scene.collection.objects.link(item)
    elif extension in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif extension == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif extension == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            bpy.ops.import_scene.obj(filepath=str(path))
    else:
        raise RuntimeError("Unsupported character or location asset type.")
    imported = [obj for obj in bpy.data.objects if obj not in before]
    if not imported:
        raise RuntimeError(f"Blender imported no objects from {display_name}.")
    collection = bpy.data.collections.new(f"StoryForge {display_name}")
    bpy.context.scene.collection.children.link(collection)
    for obj in imported:
        for existing in list(obj.users_collection):
            existing.objects.unlink(obj)
        collection.objects.link(obj)
    return imported


def _root_for(objects: list, name: str, position: tuple, rotation: tuple):
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    root.empty_display_type = "PLAIN_AXES"
    root.location = position
    root.rotation_euler = tuple(math.radians(value) for value in rotation)
    for obj in objects:
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world
    return root


def _make_stage(location_objects: list):
    if not any(obj.type == "MESH" for obj in location_objects):
        bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, -0.05))
        bpy.context.object.name = "StoryForge fallback stage floor"
    bpy.ops.object.light_add(type="AREA", location=(0, -3, 5))
    key = bpy.context.object
    key.name = "StoryForge key light"
    key.data.energy = 800
    key.data.shape = "DISK"
    key.data.size = 5
    bpy.ops.object.light_add(type="AREA", location=(4, 2, 3))
    fill = bpy.context.object
    fill.name = "StoryForge fill light"
    fill.data.energy = 300
    fill.data.size = 4


def _camera(motion: str, first: int, last: int, target: Vector):
    camera_data = bpy.data.cameras.new("StoryForge animation camera")
    camera = bpy.data.objects.new("StoryForge animation camera", camera_data)
    bpy.context.scene.collection.objects.link(camera)
    scene = bpy.context.scene
    scene.camera = camera

    def aim(point: Vector):
        camera.rotation_euler = (point - camera.location).to_track_quat("-Z", "Y").to_euler()

    camera.data.lens = 48
    camera.location = target + Vector((5.8, -8.5, 4.6))
    aim(target + Vector((0, 0, 1.1)))
    camera.keyframe_insert(data_path="location", frame=first)
    camera.keyframe_insert(data_path="rotation_euler", frame=first)
    if motion == "dolly_in":
        camera.location = target + Vector((3.8, -6.0, 3.2))
        aim(target + Vector((0, 0, 1.1)))
    elif motion == "pan":
        camera.location += Vector((1.3, 0, 0))
        aim(target + Vector((0.8, 0, 1.1)))
    elif motion == "orbit":
        camera.location = target + Vector((-5.8, -8.5, 4.6))
        aim(target + Vector((0, 0, 1.1)))
    camera.keyframe_insert(data_path="location", frame=last)
    camera.keyframe_insert(data_path="rotation_euler", frame=last)
    return camera


def _animate(root, objects: list, action: str, first: int, last: int, position: tuple, rotation: tuple):
    root.location = position
    root.rotation_euler = tuple(math.radians(value) for value in rotation)
    root.keyframe_insert(data_path="location", frame=first)
    root.keyframe_insert(data_path="rotation_euler", frame=first)
    midpoint = (first + last) // 2
    step = 0.08 if action != "run" else 0.16
    if action == "idle":
        root.location.z += 0.05
        root.keyframe_insert(data_path="location", frame=midpoint)
        root.location.z = position[2]
    elif action in {"walk", "run"}:
        root.location.x += 0.6 if action == "walk" else 1.0
        root.location.z += step
        root.keyframe_insert(data_path="location", frame=midpoint)
        root.location.z = position[2]
    elif action == "gesture":
        root.rotation_euler.z += math.radians(10)
        root.keyframe_insert(data_path="rotation_euler", frame=midpoint)
        root.rotation_euler = tuple(math.radians(value) for value in rotation)
    root.keyframe_insert(data_path="location", frame=last)
    root.keyframe_insert(data_path="rotation_euler", frame=last)
    # A basic loop on recognizable humanoid bones supplements root motion.
    pose_bones = []
    for obj in objects:
        if obj.type != "ARMATURE":
            continue
        for bone in obj.pose.bones:
            normalized = bone.name.casefold().replace(" ", "_")
            if any(word in normalized for word in ("thigh", "upper_arm", "forearm", "leg", "arm")):
                pose_bones.append(bone)
    if action in {"walk", "run"} and pose_bones:
        scale = 0.22 if action == "walk" else 0.38
        for index, bone in enumerate(pose_bones):
            sign = -1 if index % 2 else 1
            bone.rotation_mode = "XYZ"
            bone.rotation_euler.x = sign * scale
            bone.keyframe_insert(data_path="rotation_euler", frame=first)
            bone.rotation_euler.x = -sign * scale
            bone.keyframe_insert(data_path="rotation_euler", frame=midpoint)
            bone.rotation_euler.x = sign * scale
            bone.keyframe_insert(data_path="rotation_euler", frame=last)
    elif action == "gesture" and pose_bones:
        arm = next((bone for bone in pose_bones if "arm" in bone.name.casefold()), pose_bones[0])
        arm.rotation_mode = "XYZ"
        arm.rotation_euler.y += math.radians(35)
        arm.keyframe_insert(data_path="rotation_euler", frame=midpoint)
    return "rigged_bone_cycle" if pose_bones and action in {"walk", "run", "gesture"} else "root_motion_only"


def _expression(objects: list, expression: str, first: int, last: int) -> bool:
    if expression == "neutral":
        return False
    candidates = {"smile": ("smile", "happy"), "sad": ("sad",), "angry": ("angry",), "surprised": ("surprise", "wide")}
    supported = False
    for obj in objects:
        if not obj.data or not hasattr(obj.data, "shape_keys") or obj.data.shape_keys is None:
            continue
        for key in obj.data.shape_keys.key_blocks:
            if key.name.casefold() == "basis":
                continue
            if any(word in key.name.casefold() for word in candidates[expression]):
                key.value = 0.0
                key.keyframe_insert(data_path="value", frame=first)
                key.value = 0.7
                key.keyframe_insert(data_path="value", frame=last)
                supported = True
    return supported


def main() -> None:
    source = _contract_path()
    contract = json.loads(source.read_text(encoding="utf-8"))
    required = {"schema_version", "output_dir", "blend_path", "preview_start_path", "preview_end_path", "manifest_path",
        "character_path", "character_extension", "location_path", "location_extension", "action", "duration_seconds", "fps", "camera_motion", "width", "height", "expression", "position", "rotation_degrees"}
    if not isinstance(contract, dict) or not required.issubset(contract) or contract["schema_version"] != 1:
        raise RuntimeError("Animation contract is missing required schema fields.")
    output = Path(contract["output_dir"]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    paths = {key: _inside(contract[key], output) for key in ("blend_path", "preview_start_path", "preview_end_path", "manifest_path")}
    character_path = Path(contract["character_path"]).resolve(strict=True)
    location_path = Path(contract["location_path"]).resolve(strict=True)
    if not character_path.is_file() or not location_path.is_file() or character_path == location_path:
        raise RuntimeError("Character and location must be distinct existing files.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    character = _import_asset(character_path, contract["character_extension"], "Character")
    location = _import_asset(location_path, contract["location_extension"], "Location")
    if not any(obj.type == "MESH" for obj in character):
        raise RuntimeError("The character asset did not provide a mesh object.")
    _make_stage(location)
    root = _root_for(character, "StoryForge Character Root", tuple(contract["position"]), tuple(contract["rotation_degrees"]))
    scene = bpy.context.scene
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except TypeError:
        scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = int(contract["width"])
    scene.render.resolution_y = int(contract["height"])
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.world.color = (0.06, 0.06, 0.06)
    first = 1
    last = max(2, int(contract["duration_seconds"]) * int(contract["fps"]))
    scene.frame_start, scene.frame_end, scene.render.fps = first, last, int(contract["fps"])
    action_method = _animate(root, character, contract["action"], first, last, tuple(contract["position"]), tuple(contract["rotation_degrees"]))
    facial_supported = _expression(character, contract["expression"], first, last)
    camera = _camera(contract["camera_motion"], first, last, root.location.copy())
    scene.frame_set(first)
    scene.render.filepath = str(paths["preview_start_path"])
    bpy.ops.render.render(write_still=True)
    scene.frame_set(last)
    scene.render.filepath = str(paths["preview_end_path"])
    bpy.ops.render.render(write_still=True)
    scene.frame_set(first)
    character_mesh_count = sum(o.type == "MESH" for o in character)
    rig_detected = any(o.type == "ARMATURE" for o in character)
    bpy.ops.wm.save_as_mainfile(filepath=str(paths["blend_path"]))
    bpy.ops.wm.open_mainfile(filepath=str(paths["blend_path"]))
    if bpy.context.scene.camera is None or not any(obj.name == "StoryForge Character Root" for obj in bpy.data.objects):
        raise RuntimeError("Saved Blender scene did not reopen with its camera and character root.")
    manifest = {"schema_version": 1, "status": "completed", "blender_version": bpy.app.version_string,
        "scene_version": contract["scene_version"], "action": contract["action"], "action_method": action_method,
        "character_imported": character_mesh_count > 0, "location_imported": True, "character_mesh_count": character_mesh_count,
        "rig_detected": rig_detected, "scene_reopened": True, "camera_motion": contract["camera_motion"],
        "camera_keyframes": 2, "facial_expression_supported": facial_supported, "lip_sync": False,
        "duration_seconds": contract["duration_seconds"], "fps": contract["fps"], "resolution": [contract["width"], contract["height"]],
        "blend_path": str(paths["blend_path"]), "preview_start_path": str(paths["preview_start_path"]), "preview_end_path": str(paths["preview_end_path"])}
    paths["manifest_path"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
