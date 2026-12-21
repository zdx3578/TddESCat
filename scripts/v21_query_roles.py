"""Restore public numeric read scopes without changing sealed query attempts."""
from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import digest


def check_role_protocol(session, batch=None):
    key = "query_role_version"
    if key in session:
        require(type(session[key]) is int and session[key] == 1 and session.get("effect_query_version") == 2,
                "Unsupported role library protocol")
    if batch is not None:
        require(("role_library" in batch) == (key in session), "Changed role library protocol")


class QueryRoles:
    """Validate stored bodies once. Each use must still match its actual frame and predecessor."""

    def __init__(self, batch):
        self.active = "role_library" in batch
        if not self.active:
            return
        library = batch["role_library"]
        require(isinstance(library, dict) and library.keys() == {"version", "roles", "languages", "states"}
                and type(library["version"]) is int and library["version"] == 1
                and batch.get("effect_query_version") == 2, "Malformed query role library")
        for kind in ("roles", "languages", "states"):
            records = library[kind]
            require(isinstance(records, dict) and all(
                isinstance(body, dict) and digest(body) == key for key, body in records.items()
            ), "Changed query role material")
        roles = library["roles"]
        self.states = library["states"]
        self.languages = {}
        used = set()
        for key, refs in library["languages"].items():
            require(all(type(ref) is str and ref in roles for ref in refs.values()), "Missing query role")
            self.languages[key] = {name: roles[ref] for name, ref in refs.items()}
            used.update(refs.values())
        require(used == roles.keys(), "Unreferenced query role")
        self.unused_languages = set(self.languages)
        self.unused_states = set(self.states)

    def restore(self, rejection):
        evidence = rejection["evidence"]
        if not self.active or evidence is None:
            return rejection
        effects = []
        for effect in evidence["effects"]:
            if "contract" in effect:
                scope = effect["contract"]
                require(isinstance(scope, dict) and "search" in effect, "Unbound query scope")
                language, state = scope.get("language"), scope.get("state")
                require(type(language) is str and language in self.languages
                        and type(state) is str and state in self.states, "Missing public query scope")
                self.unused_languages.discard(language)
                self.unused_states.discard(state)
                effect = dict(effect, contract=dict(scope, language=self.languages[language], state=self.states[state]))
            effects.append(effect)
        return dict(rejection, evidence=dict(evidence, effects=effects))

    def finish(self):
        if self.active:
            require(not self.unused_languages and not self.unused_states, "Unreferenced query scope")
