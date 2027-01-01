try:
    from comfy_api.latest import ComfyExtension  # noqa: F401 -- probe only
except ImportError:
    pass  # Outside ComfyUI runtime (e.g., standalone tests)
else:
    from .nodes import comfy_entrypoint  # noqa: F401

# Frontend widgets (live level meter + A/B player + module badges) served by ComfyUI.
WEB_DIRECTORY = "./web"
