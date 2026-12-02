def test_character_costume_location_assets_dependencies_and_approval(client):
    project = client.post("/api/v1/projects", json={"name": "Creative Bible"}).json()["data"]

    character_response = client.post(f"/api/v1/projects/{project['id']}/characters", json={"name": "Mira", "role": "Protagonist", "description": "A careful investigator", "appearance": "Short dark hair", "clothing": "Indigo jacket", "personality": "Observant", "age_range": "30s", "voice_assignment": "Voice A", "rig_information": "Biped rig v1", "continuity_notes": "Keep the scar above the left brow."})
    assert character_response.status_code == 201
    character = character_response.json()["data"]
    assert character["version"]["profile"]["continuity_notes"] == "Keep the scar above the left brow."
    edited = client.patch(f"/api/v1/characters/{character['id']}", json={"appearance": "Short dark hair; small silver scar"}).json()["data"]
    assert edited["current_version"] == 2
    assert [version["version_number"] for version in edited["history"]] == [2, 1]

    costume = client.post(f"/api/v1/characters/{character['id']}/costumes", json={"name": "Field clothes", "clothing": "Indigo jacket and boots", "color_palette": "Indigo, charcoal"}).json()["data"]
    costume_v2 = client.patch(f"/api/v1/costumes/{costume['id']}", json={"clothing": "Weatherproof indigo jacket and boots"}).json()["data"]
    assert costume_v2["current_version"] == 2
    assert [version["version_number"] for version in costume_v2["history"]] == [2, 1]

    location_response = client.post(f"/api/v1/projects/{project['id']}/locations", json={"name": "Old observatory", "description": "A hilltop research station", "environment_type": "Interior / observatory", "lighting": "Cool moonlight and warm desk lamps", "props": ["brass telescope", "star chart"]})
    assert location_response.status_code == 201
    location = location_response.json()["data"]

    image = client.post(f"/api/v1/projects/{project['id']}/assets?filename=mira-reference.png", content=b"\x89PNG\r\n\x1a\nreference-bytes", headers={"content-type": "image/png"}).json()["data"]
    image_version = client.get(f"/api/v1/assets/{image['id']}/versions").json()["data"][0]
    blend = client.post(f"/api/v1/projects/{project['id']}/assets?filename=observatory.blend", content=b"BLENDER-v300 project bytes", headers={"content-type": "application/octet-stream"}).json()["data"]
    blend_version = client.get(f"/api/v1/assets/{blend['id']}/versions").json()["data"][0]

    assigned_image = client.post("/api/v1/creative-assets", json={"owner_type": "character", "owner_id": character["id"], "owner_version_id": edited["version"]["id"], "asset_version_id": image_version["id"], "purpose": "reference_image"}).json()["data"]
    assert assigned_image["asset_type"] == "image"
    assert assigned_image["purpose"] == "reference_image"
    assert assigned_image["assigned_asset_version"] == 1

    assigned_blend = client.post("/api/v1/creative-assets", json={"owner_type": "location", "owner_id": location["id"], "owner_version_id": location["version"]["id"], "asset_version_id": blend_version["id"], "purpose": "blender_asset"}).json()["data"]
    assert assigned_blend["asset_type"] == "blender"
    location_v2 = client.patch(f"/api/v1/locations/{location['id']}", json={"lighting": "Dawn light through dusty glass"}).json()["data"]
    assert location_v2["current_version"] == 2
    assert len(location_v2["assets"]) == 1
    character_v3 = client.patch(f"/api/v1/characters/{character['id']}", json={"personality": "Patient, observant, and dryly funny"}).json()["data"]
    assert character_v3["current_version"] == 3
    assert len(character_v3["assets"]) == 1
    assert client.delete(f"/api/v1/assets/{blend['id']}").status_code == 409
    wrong_purpose = client.post("/api/v1/creative-assets", json={"owner_type": "location", "owner_id": location["id"], "owner_version_id": location_v2["version"]["id"], "asset_version_id": blend_version["id"], "purpose": "reference_image"})
    assert wrong_purpose.status_code == 422

    dependency = client.post("/api/v1/creative/dependencies", json={"source_type": "character", "source_id": character["id"], "target_type": "location", "target_id": location["id"], "relation": "investigates"})
    assert dependency.status_code == 201
    assert dependency.json()["data"]["target_name"] == "Old observatory"
    cycle = client.post("/api/v1/creative/dependencies", json={"source_type": "location", "source_id": location["id"], "target_type": "character", "target_id": character["id"], "relation": "depends on"})
    assert cycle.status_code == 409

    old_version_id = character_v3["version"]["id"]
    old_approval = client.post(f"/api/v1/creative/character/{character['id']}/versions/{old_version_id}/approval")
    assert old_approval.status_code == 201
    approval_id = old_approval.json()["data"]["id"]
    character_v4 = client.patch(f"/api/v1/characters/{character['id']}", json={"continuity_notes": "The brow scar remains visible in all lighting."}).json()["data"]
    stale = client.get(f"/api/v1/approvals?project_id={project['id']}").json()["data"]
    assert next(item for item in stale if item["id"] == approval_id)["decision"] == "stale"
    version_id = character_v4["version"]["id"]
    approval = client.post(f"/api/v1/creative/character/{character['id']}/versions/{version_id}/approval")
    assert approval.status_code == 201
    approval_id = approval.json()["data"]["id"]
    decided = client.post(f"/api/v1/approvals/{approval_id}/decision", json={"decision": "approved"})
    assert decided.status_code == 200
    assert decided.json()["data"]["character_version_id"] == version_id
    assert decided.json()["data"]["decision"] == "approved"

    old_version_approval = client.post(f"/api/v1/creative/character/{character['id']}/versions/{edited['version']['id']}/approval")
    assert old_version_approval.status_code == 409
