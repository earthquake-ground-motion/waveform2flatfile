"""A minimal name -> object registry used for pluggable sources and IMs.

New download/ingest sources and new intensity measures register themselves
under a name; the TOML configuration selects them by that name.
"""

from collections.abc import Callable, Iterator


class Registry[T]:
    """Objects of one kind (`kind`, e.g. "source") registered by name."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._items: dict = {}  # name -> T

    def register(self, name: str) -> Callable[[T], T]:
        """Decorator registering an object under `name`."""

        def decorator(obj: T) -> T:
            if name in self._items:
                raise ValueError(f"{self.kind} '{name}' is already registered")
            self._items[name] = obj
            return obj

        return decorator

    def get(self, name: str) -> T:
        """The object registered as `name`; `KeyError` listing the names otherwise."""
        try:
            return self._items[name]
        except KeyError:
            raise KeyError(
                f"unknown {self.kind} '{name}'. Available: {', '.join(sorted(self._items))}"
            ) from None

    def __contains__(self, name: object) -> bool:
        return name in self._items

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._items))
