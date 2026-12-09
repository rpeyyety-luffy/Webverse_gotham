"""The Hazard Analyzer: asks Claude (an AI by Anthropic) which hazard a citizen's photo shows.

There is only one AI call per photo or video. If anything goes wrong (no API key, no internet,
the AI declines), analyze_hazard() returns None and the citizen simply picks the type themselves.
"""
import base64
import json
import logging
import os

import anthropic

from .models import CATEGORY_CHOICES

logger = logging.getLogger(__name__)

MODEL = 'claude-opus-5-5'
CATEGORIES = [value for value, label in CATEGORY_CHOICES]
MAX_IMAGES = 4               # a photo is 1 image; a video becomes 4 still frames
MAX_IMAGE_BYTES = 1_000_000  # the browser shrinks images first, so real ones are ~150 KB

# The instructions the AI gets with every photo
INSTRUCTIONS = f"""You help an emergency reporting app in Pune, India.
A citizen sent one photo, or a few still frames from one video, of what they think is an emergency.
Decide which ONE category best matches the hazard you can actually see.

Categories: {', '.join(CATEGORIES)}.
- Medical: an injured, collapsed or unconscious person, with no other hazard visible.
- Gas Leak/Industrial: gas cylinder leaks, chemical spills, factory smoke or fumes.
- Other: anything else, OR when no hazard is visible, OR the image is too unclear to tell.

confidence: a number from 0 to 100 for how sure you are, based only on what is visible.
description: one plain sentence, at most 20 words, describing the visible hazard,
for example "Thick smoke and flames coming from the top floor of a shop."
Do not describe anyone's face or identity, and do not include names or vehicle number plates."""

# The exact shape the AI's answer must have (the API enforces this for us)
ANSWER_SCHEMA = {
    'type': 'object',
    'properties': {
        'category': {'type': 'string', 'enum': CATEGORIES},
        'confidence': {'type': 'integer'},
        'description': {'type': 'string'},
    },
    'required': ['category', 'confidence', 'description'],
    'additionalProperties': False,
}


def ai_is_enabled():
    """True if an Anthropic API key is set, so the AI can be used."""
    return bool(os.environ.get('ANTHROPIC_API_KEY'))


def check_ai_answer(data):
    """Make the AI's answer safe to use: a known category, confidence 0–100, a short description."""
    category = data.get('category')
    if category not in CATEGORIES:
        category = 'Other'
    try:
        confidence = int(data.get('confidence', 0))
    except (TypeError, ValueError):
        confidence = 0
    confidence = max(0, min(100, confidence))  # keep it between 0 and 100
    description = str(data.get('description', '')).strip()[:200]
    return {'category': category, 'confidence': confidence, 'description': description}


def analyze_hazard(images):
    """Send up to 4 JPEG images (as bytes) to Claude. Returns the checked answer, or None if it fails."""
    if not images or not ai_is_enabled():
        return None

    # Each image goes in as base64 text, followed by the instructions
    content = [
        {'type': 'image',
         'source': {'type': 'base64', 'media_type': 'image/jpeg',
                    'data': base64.standard_b64encode(image).decode('ascii')}}
        for image in images[:MAX_IMAGES]
    ]
    content.append({'type': 'text', 'text': INSTRUCTIONS})

    try:
        client = anthropic.Anthropic(timeout=30, max_retries=1)  # don't keep the citizen waiting long
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            messages=[{'role': 'user', 'content': content}],
            # effort "low" = quick answer; "format" forces the JSON shape above
            output_config={'effort': 'low', 'format': {'type': 'json_schema', 'schema': ANSWER_SCHEMA}},
            # If the main model declines a photo, Anthropic retries it on a backup model automatically
            betas=['server-side-fallback-2026-07-01'],
            fallbacks='default',
        )
    except anthropic.AuthenticationError:
        logger.warning('Hazard AI: the ANTHROPIC_API_KEY is wrong.')
        return None
    except anthropic.RateLimitError:
        logger.warning('Hazard AI: rate limited by Anthropic.')
        return None
    except anthropic.APIStatusError as error:
        logger.warning('Hazard AI: API error %s: %s', error.status_code, error.message)
        return None
    except anthropic.APIConnectionError:
        logger.warning('Hazard AI: could not reach Anthropic (network/timeout).')
        return None

    # "end_turn" means a normal, complete answer (not a refusal or a cut-off)
    if response.stop_reason != 'end_turn':
        logger.warning('Hazard AI: no answer (stop_reason=%s).', response.stop_reason)
        return None

    text = next((block.text for block in response.content if block.type == 'text'), '')
    try:
        return check_ai_answer(json.loads(text))
    except (json.JSONDecodeError, AttributeError):
        logger.warning('Hazard AI: answer was not valid JSON.')
        return None
