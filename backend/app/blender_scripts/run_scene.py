"""Trusted StoryForge Blender runner. Invoked only with a validated JSON contract."""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Vector


ALLOWED_TEMPLATES = {"test_scene", "studio_stage"}
ALLOWED_IMPORTS = {".blend", ".glb", ".gltf", ".fbx", ".obj"}


def _contract_path() -> Path:
    if "--" not in sys.argv:
        raise ValueError("StoryForge contract argument is missing.")
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 1:
        raise ValueError("The trusted Blender runner accepts exactly one contract path.")
    return Path(args[0]).resolve(strict=True)


def _read_contract(path: Path) -> dict:
    if path.suffix.lower() != ".json" or path.stat().st_size > 1024 * 1024:
        raise ValueError("Blender contract must be a JSON file no larger than 1 MiB.")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("Unsupported StoryForge Blender contract version.")
    required = {"schema_version", "template", "output_dir", "blend_path", "preview_path", "width", "height", "asset_imports"}
    if set(value) != required:
        raise ValueError("StoryForge Blender contract fields do not match the supported schema.")
    if value["template"] not in ALLOWED_TEMPLATES:
        raise ValueError("Unsupported Blender scene template.")
    if not isinstance(value["width"], int) or not 64 <= value["width"] <= 1280 or not isinstance(value["height"], int) or not 64 <= value["height"] <= 1280:
        raise ValueError("Render dimensions are outside the supported range.")
    if not isinstance(value["asset_imports"], list) or len(value["asset_imports"]) > 20:
        raise ValueError("Asset import list is invalid.")
    output_dir = Path(value["output_dir"]).resolve()
    for key in ("blend_path", "preview_path"):
        output = Path(value[key]).resolve()
        if not output.is_relative_to(output_dir):
            raise ValueError("Blender output path escapes its job directory.")
    for item in value["asset_imports"]:
        if not isinstance(item, dict) or set(item) != {"source_path", "extension", "role", "display_name"}:
            raise ValueError("Asset import entry does not match the supported schema.")
        source = Path(item["source_path"]).resolve(strict=True)
        if source.suffix.lower() not in ALLOWED_IMPORTS or source.suffix.lower() != item["extension"]:
            raise ValueError("Asset format is not supported by the StoryForge import template.")
        if not isinstance(item["display_name"], str) or len(item["display_name"]) > 120:
            raise ValueError("Asset display name is invalid.")
        if item["role"] not in {"character", "location", "prop"}:
            raise ValueError("Asset role is invalid.")
    return value


def _material(name: str, color: tuple[float, float, float, float], metallic: float = 0.0, roughness: float = 0.55):
    material = bpy.data.materials.new(name=name)
    material.diffuse_color = color
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled:
        principled.inputs["Base Color"].default_value = color
        principled.inputs["Metallic"].default_value = metallic
        principled.inputs["Roughness"].default_value = roughness
    return material


def _look_at(obj, point: tuple[float, float, float]) -> None:
    direction = Vector(point) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _create_stage(template: str) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    engines = {item.identifier for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("StoryForge World")
    scene.world.color = (0.025, 0.03, 0.05)

    ground_material = _material("StoryForge · stage floor", (0.055, 0.075, 0.12, 1), metallic=0.15)
    accent_material = _material("StoryForge · accent", (0.18, 0.55, 0.82, 1), metallic=0.28)
    prop_material = _material("StoryForge · prop", (0.65, 0.36, 0.13, 1), metallic=0.18)

    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, -0.08))
    floor = bpy.context.object
    floor.name = "Stage floor"
    floor.data.materials.append(ground_material)

    if template == "test_scene":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1, location=(0, 0, 1.05))
        subject = bpy.context.object
        subject.name = "Test subject"
        subject.data.materials.append(accent_material)
        bpy.ops.mesh.primitive_cube_add(size=0.48, location=(1.35, 0.25, 0.4))
        prop = bpy.context.object
        prop.name = "Test prop"
        prop.data.materials.append(prop_material)
    else:
        bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
        stage = bpy.context.object
        stage.name = "Set blockout"
        stage.scale = (1.5, 0.22, 1)
        stage.data.materials.append(accent_material)
        bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.38, depth=1.1, location=(0, 0, 0.55))
        pedestal = bpy.context.object
        pedestal.name = "Prop pedestal"
        pedestal.data.materials.append(prop_material)

    bpy.ops.object.text_add(location=(-2.2, 0.8, 0.03), rotation=(0, 0, 0))
    label = bpy.context.object
    label.name = "StoryForge template label"
    label.data.body = "STORYFORGE  /  " + ("TEST SCENE" if template == "test_scene" else "STUDIO STAGE")
    label.data.size = 0.28
    label.data.extrude = 0.001
    label.data.materials.append(accent_material)

    bpy.ops.object.camera_add(location=(5.4, -8.4, 5.6))
    camera = bpy.context.object
    camera.name = "StoryForge preview camera"
    camera.data.lens = 48
    _look_at(camera, (0, 0, 0.8))
    bpy.context.scene.camera = camera

    light_specs = [
        ("Key · warm", (4.0, -3.5, 6.0), 950, (1.0, 0.75, 0.48), 4.0),
        ("Fill · cool", (-4.0, -1.5, 3.5), 650, (0.34, 0.58, 1.0), 3.0),
        ("Rim", (0.0, 4.0, 5.0), 1100, (0.46, 0.8, 1.0), 3.0),
    ]
    for name, location, power, color, size in light_specs:
        bpy.ops.object.light_add(type="AREA", location=location)
        light = bpy.context.object
        light.name = name
        light.data.energy = power
        light.data.color = color
        light.data.shape = "DISK"
        light.data.size = size
        _look_at(light, (0, 0, 0.7))

    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX" if "AgX" in {item.identifier for item in scene.view_settings.bl_rna.properties["view_transform"].enum_items} else scene.view_settings.view_transform
    scene.camera.data.dof.use_dof = False


def _import_asset(item: dict) -> dict:
    source = Path(item["source_path"]).resolve(strict=True)
    extension = source.suffix.lower()
    before = set(bpy.data.objects)
    if extension == ".blend":
        with bpy.data.libraries.load(str(source), link=False) as (library_from, library_to):
            library_to.objects = list(library_from.objects)
        for obj in library_to.objects:
            if obj is not None:
                bpy.context.scene.collection.objects.link(obj)
    elif extension in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(source))
    elif extension == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(source), use_image_search=False)
    elif extension == ".obj":
        if hasattr(bpy.ops.wm, "obj_import"):
            bpy.ops.wm.obj_import(filepath=str(source))
        else:
            bpy.ops.import_scene.obj(filepath=str(source))
    imported = [obj for obj in bpy.data.objects if obj not in before]
    if not imported:
        raise RuntimeError("Blender imported no objects from a registered asset.")
    collection_name = "StoryForge · " + item["role"] + " · " + item["display_name"][:120]
    collection = bpy.data.collections.new(collection_name)
    bpy.context.scene.collection.children.link(collection)
    for obj in imported:
        for prior in list(obj.users_collection):
            prior.objects.unlink(obj)
        collection.objects.link(obj)
    return {"display_name": item["display_name"], "role": item["role"], "object_count": len(imported), "source_extension": extension}


def main() -> None:
    contract_file = _contract_path()
    contract = _read_contract(contract_file)
    output_dir = Path(contract["output_dir"]).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "result.json"
    result = {"schema_version": 1, "status": "failed", "blender_version": bpy.app.version_string, "imports": [], "errors": []}
    try:
        _create_stage(contract["template"])
        for asset in contract["asset_imports"]:
            result["imports"].append(_import_asset(asset))
        scene = bpy.context.scene
        scene.render.resolution_x = contract["width"]
        scene.render.resolution_y = contract["height"]
        scene.render.filepath = str(Path(contract["preview_path"]).resolve())
        blend_path = str(Path(contract["blend_path"]).resolve())
        bpy.ops.wm.save_as_mainfile(filepath=blend_path)
        bpy.ops.render.render(write_still=True)
        result.update({"status": "completed", "blend_path": blend_path, "preview_path": scene.render.filepath,
            "resolution": [scene.render.resolution_x, scene.render.resolution_y], "scene_count": len(bpy.data.scenes),
            "object_count": len(bpy.data.objects)})
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        result["errors"].append({"type": type(exc).__name__, "message": str(exc)[:2000], "traceback": traceback.format_exc()[-12000:]})
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
