"""Project display metadata. Original paths remain the identity of each source."""


def read(db, prefix="project-cn:"):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='archive_options'"
    ).fetchone():
        return {}
    return {
        k[len(prefix) :]: v
        for k, v in db.execute(
            "SELECT key,value FROM archive_options WHERE key GLOB ?", (prefix + "*",)
        )
    }


def normalize(value):
    return "".join(value.casefold().split())


def scope(names, project):
    """A shared name selects all its paths without merging the projects."""
    if project in names:
        return {project}
    if not project:
        return None
    key = normalize(project)
    return {path for path, name in names.items() if normalize(name) == key} or None
