"""Closed host registry for independently admitted read providers.

No discovery, credentials, model-supplied provider identifiers or grants live in
this module. A provider must have an explicit operation contract and adapter.
"""

from dataclasses import dataclass
from importlib import import_module


@dataclass(frozen=True)
class ReadProvider:
    namespace: str
    provider: str
    runtime: str
    config_key: str
    adapter: str
    connector: str
    connection_module: str
    connection_class: str
    operations: frozenset[str]
    apps: tuple[tuple[str, str], ...]
    account_label: str
    account_aliases: tuple[str, ...]
    error_prefix: str
    subject_key: str
    sources: tuple[str, ...]
    source_prefixes: tuple[str, ...]

    def contract(self):
        return import_module("." + self.adapter, __package__)

    def connection_store(self):
        return getattr(import_module("." + self.connection_module, __package__), self.connection_class)

    @property
    def label(self):
        return (
            self.apps[0][1]
            if len(self.apps) == 1
            else self.account_label.removeprefix("Connected ").removesuffix(" account")
        )


CANVAS = ReadProvider(
    "canvas",
    "canvas",
    "canvas",
    "canvas",
    "canvas_provider",
    "CanvasConnector",
    "canvas_connection",
    "CanvasConnectionStore",
    frozenset({"canvas.courses.list", "canvas.assignments.list"}),
    (("canvas", "Canvas LMS"),),
    "Connected Canvas account",
    ("school canvas account",),
    "canvas",
    "canvas_user_id",
    ("canvas",),
    ("canvas:%",),
)
WORKSPACE = ReadProvider(
    "google-workspace-read",
    "google-workspace",
    "workspace",
    "google_workspace",
    "google_workspace_provider",
    "GoogleWorkspaceConnector",
    "google_workspace_connection",
    "WorkspaceConnectionStore",
    frozenset({"drive.search", "drive.metadata.get", "docs.read"}),
    (("drive", "Google Drive"), ("docs", "Google Docs")),
    "Connected Workspace account",
    ("workspace account",),
    "workspace",
    "google_subject",
    ("google-workspace", "google-workspace-read"),
    ("drive:%", "docs:%", "google-workspace:%", "google-workspace-read:%"),
)
GITHUB = ReadProvider(
    "github-read",
    "github",
    "github",
    "github",
    "github_provider",
    "GitHubReadConnector",
    "github_connection",
    "GitHubConnectionStore",
    frozenset({"github.repository.get", "github.issue.get", "github.pull.get"}),
    (("github", "GitHub"),),
    "Connected GitHub account",
    ("github account",),
    "github",
    "github_subject",
    ("github", "github-read"),
    ("github:%", "github-read:%"),
)
READ_PROVIDERS = (CANVAS, WORKSPACE, GITHUB)
BY_NAMESPACE = {spec.namespace: spec for spec in READ_PROVIDERS}
BY_PROVIDER = {spec.provider: spec for spec in READ_PROVIDERS}
BY_OPERATION = {name: spec for spec in READ_PROVIDERS for name in spec.operations}
READ_OPERATIONS = frozenset(BY_OPERATION)


def read_target(operation):
    """Recognize the namespace or its operation prefix, even for unknown ops."""
    if type(operation) is not str:
        return None
    if operation in BY_NAMESPACE:
        return BY_NAMESPACE[operation]
    app, dot, _ = operation.partition(".")
    if dot:
        return next((spec for spec in READ_PROVIDERS if any(app == name for name, _ in spec.apps)), None)
    return None
