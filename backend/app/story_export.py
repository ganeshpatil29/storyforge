from __future__ import annotations

from html import escape


def _bullets(values: list[str]) -> str:
    return "\n".join(f"- {item}" for item in values) or "- (None)"


def story_markdown(title: str, content: dict, version_number: int) -> str:
    lines = [f"# {title}", f"\n*Story version {version_number}*", "", "## Concept", content["concept"], "", "## Logline", content["logline"], "", "## Synopsis", content["synopsis"], "", "## Plot structure"]
    for beat in content["plot_structure"]:
        lines.extend([f"### {beat['act']}: {beat['title']}", beat["summary"], ""])
    lines.append("## Characters")
    for character in content["characters"]:
        lines.extend([f"### {character['name']} — {character['role']}", character["description"], f"Motivation: {character['motivation']}", ""])
    lines.extend(["## Central conflict", content["conflict"], "", "## Twists", _bullets(content["twists"]), "", "## Climax", content["climax"], "", "## Ending", content["ending"], "", "# Screenplay and scene breakdown"])
    for scene in content["scenes"]:
        lines.extend([f"## Scene {scene['number']}: {scene['heading']}", scene["summary"], ""])
        for narration in scene["narration_blocks"]:
            lines.extend([f"**Narration ({narration['purpose']})**", narration["text"], ""])
        for dialogue in scene["dialogue"]:
            direction = f" *({dialogue['stage_direction']})*" if dialogue["stage_direction"] else ""
            lines.append(f"**{dialogue['character']}**{direction}: {dialogue['line']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def story_html(title: str, content: dict, version_number: int, language: str = "und") -> str:
    def p(value: str) -> str:
        return f"<p>{escape(value).replace(chr(10), '<br>')}</p>"

    parts = [f"<!doctype html><html lang=\"{escape(language, quote=True)}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">", f"<title>{escape(title)}</title><style>body{{font:16px/1.65 Georgia,serif;max-width:850px;margin:40px auto;padding:0 24px;color:#222}}h1,h2,h3{{font-family:system-ui,sans-serif}}.meta{{color:#666}}.dialogue{{margin-left:2em}}</style></head><body><header>", f"<h1>{escape(title)}</h1><p class=\"meta\">Story version {version_number}</p></header>"]
    for key, heading in (("concept", "Concept"), ("logline", "Logline"), ("synopsis", "Synopsis"), ("conflict", "Central conflict"), ("climax", "Climax"), ("ending", "Ending")):
        parts.extend([f"<section><h2>{heading}</h2>", p(content[key]), "</section>"])
    parts.append("<section><h2>Plot structure</h2>")
    for beat in content["plot_structure"]:
        parts.extend([f"<h3>{escape(beat['act'])}: {escape(beat['title'])}</h3>", p(beat["summary"])])
    parts.append("</section><section><h2>Characters</h2>")
    for character in content["characters"]:
        parts.extend([f"<h3>{escape(character['name'])} — {escape(character['role'])}</h3>", p(character["description"]), f"<p><strong>Motivation:</strong> {escape(character['motivation'])}</p>"])
    parts.append("</section><section><h2>Twists</h2><ul>")
    parts.extend(f"<li>{escape(item)}</li>" for item in content["twists"])
    parts.append("</ul></section><section><h1>Screenplay and scene breakdown</h1>")
    for scene in content["scenes"]:
        parts.extend([f"<article><h2>Scene {scene['number']}: {escape(scene['heading'])}</h2>", p(scene["summary"])])
        for narration in scene["narration_blocks"]:
            parts.extend([f"<p><strong>Narration ({escape(narration['purpose'])})</strong></p>", p(narration["text"])])
        for dialogue in scene["dialogue"]:
            direction = f" <em>({escape(dialogue['stage_direction'])})</em>" if dialogue["stage_direction"] else ""
            parts.append(f"<p class=\"dialogue\"><strong>{escape(dialogue['character'])}{direction}:</strong> {escape(dialogue['line'])}</p>")
        parts.append("</article>")
    parts.append("</section></body></html>")
    return "".join(parts)
