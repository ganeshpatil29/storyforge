import json


STORY_PROMPT = """Create an original story package from the brief below. Respect all creative constraints and character requirements. Write every creative field in the requested language, including scenes, narration, and dialogue. Preserve names and culturally specific terms. Do not invent claims about model/provider behavior. Make the plot coherent for the target duration and audience. Return all required schema fields, with no extra keys.

Brief (JSON):
{brief}
"""


SECTION_PROMPT = """Regenerate only the requested screenplay/story section for this existing story. Keep continuity with the brief and the current version. Write the section in the brief's language. Return a JSON object containing only the requested field and conforming to its field schema. Do not rewrite other sections.

Brief (JSON):
{brief}

Current story (JSON):
{content}

Requested section: {section}
"""


def story_prompt(brief: dict) -> str:
    return STORY_PROMPT.format(brief=json.dumps(brief, ensure_ascii=False, indent=2))


def section_prompt(brief: dict, content: dict, section: str) -> str:
    return SECTION_PROMPT.format(
        brief=json.dumps(brief, ensure_ascii=False, indent=2),
        content=json.dumps(content, ensure_ascii=False, indent=2),
        section=section,
    )
