"""Local models — a second pair of eyes that costs no tokens.

Two jobs, and they are different jobs.

**Saving tokens.** A full-page screenshot costs Claude on the order of a
thousand tokens to look at, and a ten-second recording costs that six times
over. A vision model running on this machine can look instead and hand back a
paragraph. Claude reads the paragraph. The image is still on disk for the
moments when it genuinely has to be seen.

**Never the source of coordinates.** Small local VLMs describe well and point
badly — they will confidently place a button a hundred pixels from where it
is. Descriptions orient; the grid overlay and Claude's own eyes aim. Nothing
in here returns a click target, on purpose.

Any OpenAI-compatible server works: Ollama, LM Studio, llama.cpp's server,
vLLM, or something private behind AGENT_EYES_MODEL_URL. Nothing is bundled and
nothing is downloaded — if a server is up, Agent Eyes finds it.
"""
from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from agent_eyes import paths

try:                                        # already a Scrapling dependency
    from curl_cffi import requests as _http
except Exception:                           # pragma: no cover - environment guard
    _http = None


class ModelError(RuntimeError):
    pass


# Ports that mean something. Anything else, point at it with AGENT_EYES_MODEL_URL.
KNOWN = [
    {"kind": "ollama", "base": "http://127.0.0.1:11434", "label": "Ollama"},
    {"kind": "openai", "base": "http://127.0.0.1:1234/v1", "label": "LM Studio"},
    {"kind": "openai", "base": "http://127.0.0.1:8080/v1", "label": "llama.cpp"},
    {"kind": "openai", "base": "http://127.0.0.1:8000/v1", "label": "vLLM"},
]

# Families that can actually see. A text model handed an image either errors or,
# worse, hallucinates a description of an image it never received.
VISION_HINTS = (
    "llava", "moondream", "bakllava", "vision", "-vl", "vl-", "minicpm-v",
    "pixtral", "internvl", "smolvlm", "cogvlm", "gemma3", "qwen2-vl", "qwen2.5-vl",
    "qwen3-vl", "phi-3-vision", "phi-4-multimodal", "mistral-small3", "granite-vision",
    "aya-vision", "idefics", "florence", "glm-4v", "molmo",
)

MAX_EDGE = 1400          # what a 7B VLM can hold without losing the plot
CONFIG_KEYS = ("vision", "text")

PROMPTS = {
    "ui": (
        "You are describing a screenshot for another AI agent that cannot see it. "
        "Describe the layout top to bottom: what sections exist, what is in each, "
        "the wording of headings and buttons, and the overall visual style "
        "(colours, spacing, typography, imagery). Be concrete and factual. "
        "Do not guess pixel coordinates. Do not editorialise."
    ),
    "design": (
        "Describe the visual design language of this screenshot for another agent: "
        "colour palette and where each colour is used, typography (weights, scale, "
        "contrast), spacing rhythm, border radius, shadow and depth, iconography "
        "style, and how components are composed. Be specific about what you see."
    ),
    "text": (
        "Transcribe all readable text in this image, in reading order. Keep the "
        "structure (headings, lists, buttons, labels). Add nothing that is not there."
    ),
    "objects": (
        "List what is depicted in this image: objects, people, scene, and any text. "
        "Be factual and brief. Say if the image is unclear rather than guessing."
    ),
}


@dataclass
class Backend:
    kind: str
    base: str
    label: str
    models: list[str] = field(default_factory=list)

    @property
    def vision(self) -> list[str]:
        return [m for m in self.models if is_vision(m)]

    def as_dict(self) -> dict:
        return {"kind": self.kind, "base": self.base, "label": self.label,
                "models": self.models, "vision": self.vision}


def is_vision(model: str) -> bool:
    m = model.lower()
    return any(h in m for h in VISION_HINTS)


def _get(url: str, timeout: int = 4):
    if _http is None:
        raise ModelError("curl_cffi is missing — reinstall Agent Eyes")
    return _http.get(url, timeout=timeout)


def _post(url: str, payload: dict, timeout: int = 300):
    if _http is None:
        raise ModelError("curl_cffi is missing — reinstall Agent Eyes")
    return _http.post(url, json=payload, timeout=timeout,
                      headers={"Content-Type": "application/json"})


def _probe(kind: str, base: str, label: str) -> Backend | None:
    try:
        if kind == "ollama":
            r = _get(f"{base}/api/tags")
            if r.status_code != 200:
                return None
            names = [m["name"] for m in r.json().get("models", [])]
        else:
            r = _get(f"{base}/models")
            if r.status_code != 200:
                return None
            names = [m["id"] for m in r.json().get("data", [])]
    except Exception:
        return None
    return Backend(kind=kind, base=base, label=label, models=sorted(names))


def detect() -> list[Backend]:
    """Find every local model server that is actually up right now."""
    found: list[Backend] = []
    custom = os.environ.get("AGENT_EYES_MODEL_URL")
    if custom:
        kind = "ollama" if custom.rstrip("/").endswith(":11434") else "openai"
        b = _probe(kind, custom.rstrip("/"), "custom (AGENT_EYES_MODEL_URL)")
        if b:
            found.append(b)
    for spec in KNOWN:
        if custom and spec["base"].startswith(custom.rstrip("/")):
            continue
        b = _probe(spec["kind"], spec["base"], spec["label"])
        if b:
            found.append(b)
    return found


# ------------------------------------------------------------------ config

def config_path() -> Path:
    return paths.home() / "models.json"


def config() -> dict:
    p = config_path()
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {}
    return {}


def save_config(cfg: dict) -> Path:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2) + "\n")
    return p


def set_model(role: str, spec: str) -> dict:
    if role not in CONFIG_KEYS:
        raise ModelError(f"role should be one of {', '.join(CONFIG_KEYS)} — got {role!r}")
    cfg = config()
    cfg[role] = spec
    save_config(cfg)
    return cfg


def resolve(spec: str | None = None, role: str = "vision") -> tuple[Backend, str]:
    """Turn 'ollama:llava:7b' — or nothing at all — into a backend and a model.

    With no spec it reads the saved choice, and failing that picks the smallest
    vision model that is already pulled. Somebody who has run `ollama pull
    llava` once should never have to configure anything.
    """
    spec = spec or config().get(role)
    backends = detect()
    if not backends:
        raise ModelError(
            "no local model server is running. Start one — `ollama serve` (then "
            "`ollama pull llava`), LM Studio, or llama.cpp — or point Agent Eyes at "
            "yours with AGENT_EYES_MODEL_URL. Everything else keeps working without it."
        )

    if spec:
        kind, _, model = spec.partition(":")
        by_kind = [b for b in backends if b.kind == kind or b.label.lower().startswith(kind)]
        if by_kind and model:
            b = by_kind[0]
            if model in b.models:
                return b, model
            near = [m for m in b.models if m.split(":")[0] == model.split(":")[0]]
            if near:
                return b, near[0]
            raise ModelError(
                f"{b.label} is running but has no model {model!r}. It has: "
                f"{', '.join(b.models) or '(none)'}"
            )
        # Not 'kind:model' — treat the whole string as a model name.
        for b in backends:
            if spec in b.models:
                return b, spec
        raise ModelError(f"no running server has a model named {spec!r}")

    if role == "vision":
        for b in backends:
            if b.vision:
                return b, sorted(b.vision, key=len)[0]
        raise ModelError(
            "a model server is running but none of its models can see. Pull one — "
            "`ollama pull llava` (4.7GB) or `ollama pull moondream` (1.7GB, fits "
            "anywhere) — then try again."
        )
    for b in backends:
        if b.models:
            return b, b.models[0]
    raise ModelError("a model server is running but has no models loaded")


# ------------------------------------------------------------------ inference

def _encode(path: Path) -> str:
    """Shrink first. A 2880x21796 full-page PNG is not a question a 7B can answer."""
    from io import BytesIO

    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        if max(im.size) > MAX_EDGE:
            scale = MAX_EDGE / max(im.size)
            im = im.resize((max(1, int(im.width * scale)),
                            max(1, int(im.height * scale))), Image.LANCZOS)
        buf = BytesIO()
        im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def _image_tokens(path: Path) -> int:
    """Roughly what Claude would have paid to look at this itself."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
        scale = min(1.0, MAX_EDGE / max(w, h))
        return int((w * scale) * (h * scale) / 750)
    except Exception:
        return 0


def _ask(backend: Backend, model: str, prompt: str, images: list[str],
         timeout: int = 300) -> str:
    if backend.kind == "ollama":
        payload = {"model": model, "stream": False,
                   "messages": [{"role": "user", "content": prompt, "images": images}]}
        r = _post(f"{backend.base}/api/chat", payload, timeout)
        if r.status_code != 200:
            raise ModelError(f"{backend.label} returned {r.status_code}: {r.text[:200]}")
        return (r.json().get("message", {}).get("content") or "").strip()

    content = [{"type": "text", "text": prompt}]
    content += [{"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in images]
    payload = {"model": model, "messages": [{"role": "user", "content": content}],
               "stream": False, "max_tokens": 1200}
    r = _post(f"{backend.base}/chat/completions", payload, timeout)
    if r.status_code != 200:
        raise ModelError(f"{backend.label} returned {r.status_code}: {r.text[:200]}")
    choices = r.json().get("choices") or []
    if not choices:
        raise ModelError(f"{backend.label} returned no answer")
    return (choices[0].get("message", {}).get("content") or "").strip()


def describe(image: Path, *, prompt: str | None = None, kind: str = "ui",
             model: str | None = None, question: str | None = None) -> dict:
    """Have a local model look at one image and write down what is there."""
    image = Path(image)
    if not image.exists():
        raise ModelError(f"no such image: {image}")
    backend, name = resolve(model, "vision")
    if not is_vision(name):
        raise ModelError(f"{name} is not a vision model — it cannot see the image. "
                         f"Pick one of: {', '.join(backend.vision) or '(none installed)'}")

    text = prompt or PROMPTS.get(kind, PROMPTS["ui"])
    if question:
        text = f"{text}\n\nThen answer this specifically: {question}"

    answer = _ask(backend, name, text, [_encode(image)])
    saved = _image_tokens(image)
    return {
        "file": str(image),
        "description": answer,
        "model": f"{backend.kind}:{name}",
        "where": backend.base,
        "kind": kind,
        "tokens_not_spent": saved,
        "cost": 0,
        "note": "Description only — do not take click coordinates from it. "
                "For clicking, use `agent-eyes screen --grid` and look yourself.",
    }


def describe_many(images: list[Path], *, kind: str = "ui",
                  model: str | None = None, question: str | None = None) -> dict:
    out, saved, errors = [], 0, []
    for img in images:
        try:
            d = describe(Path(img), kind=kind, model=model, question=question)
            saved += d["tokens_not_spent"]
            out.append({"file": d["file"], "description": d["description"]})
        except ModelError as e:
            errors.append({"file": str(img), "error": str(e)})
    if not out and errors:
        raise ModelError(errors[0]["error"])
    return {"described": out, "errors": errors, "tokens_not_spent": saved}


def watch_video(video: Path, *, count: int = 6, model: str | None = None,
                question: str | None = None) -> dict:
    """Describe a video by describing its frames, then stitching the story.

    Nothing here can watch video. What it can do is look at six stills and say
    what changed between them, which for a UI recording is the whole content.
    """
    from agent_eyes.capture import screen

    shots = screen.frames(Path(video), count)
    backend, name = resolve(model, "vision")
    steps = []
    saved = 0
    for f in shots["frames"]:
        p = Path(f["file"])
        d = describe(p, kind="ui", model=f"{backend.kind}:{name}")
        saved += d["tokens_not_spent"]
        steps.append({"at": f["at"], "file": str(p), "description": d["description"]})

    summary = ""
    if len(steps) > 1:
        joined = "\n\n".join(f"[{s['at']}s] {s['description']}" for s in steps)
        try:
            summary = _ask(
                backend, name,
                "These are timestamped descriptions of frames from one screen "
                "recording, in order. In one short paragraph, say what happens over "
                "the course of the recording and what changes between frames.\n\n"
                + joined, [])
        except ModelError:
            summary = ""

    return {"video": str(video), "duration": shots.get("duration"),
            "frames": steps, "summary": summary,
            "model": f"{backend.kind}:{name}", "tokens_not_spent": saved,
            "question": question}
