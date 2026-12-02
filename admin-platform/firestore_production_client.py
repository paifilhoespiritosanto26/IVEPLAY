"""Production client preparation only; importing this module performs no cloud operations."""
import os
from firestore_production_config import validate_environment

def build_production_client(env=None, *, credentials_loader=None, client_factory=None):
    """Validate configuration and ADC project before constructing a client.

    No bootstrap, document reads, writes, or deployment are performed here.
    The runtime service identity must separately be provisioned with least privilege.
    """
    config = validate_environment(os.environ if env is None else env)
    if credentials_loader is None:
        from google.auth import default
        credentials_loader = default
    credentials, detected_project = credentials_loader(
        scopes=["https://www.googleapis.com/auth/datastore"])
    if detected_project != config.project:
        raise ValueError("Credential discovery project does not match configured project")
    if credentials is None:
        raise ValueError("Application credentials required")
    credential_project = getattr(credentials, "project_id", None)
    if credential_project is not None and credential_project != config.project:
        raise ValueError("Credential project does not match configured project")
    if client_factory is None:
        from google.cloud.firestore import Client
        client_factory = Client
    return client_factory(project=config.project, database=config.database,
                          credentials=credentials)
