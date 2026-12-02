"""Offline production configuration validation; does not connect or deploy."""
import re
from dataclasses import dataclass

@dataclass(frozen=True)
class ProductionConfig:
    project: str
    database: str

def validate_environment(env):
    """Require explicit matching project identifiers; reject emulator configuration."""
    if "FIRESTORE_EMULATOR_HOST" in env or "DATASTORE_EMULATOR_HOST" in env:
        raise ValueError("Emulator configuration is forbidden in production")
    project = env.get("IVEPLAY_FIRESTORE_PROJECT", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or project.startswith("demo-"):
        raise ValueError("An explicit non-demo project is required")
    if env.get("GOOGLE_CLOUD_PROJECT") != project:
        raise ValueError("Cloud project must match the approved IVEPLAY project")
    if env.get("GCLOUD_PROJECT", project) != project:
        raise ValueError("Conflicting cloud project configuration")
    if env.get("IVEPLAY_FIRESTORE_DATABASE") != "(default)":
        raise ValueError("Explicit default database selection required")
    return ProductionConfig(project, "(default)")
