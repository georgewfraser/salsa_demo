from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")


@dataclass(frozen=True)
class QueryKey:
    func: Callable[..., Any]
    args: tuple[Any, ...]
    kwargs_items: tuple[tuple[str, Any], ...]


@dataclass(frozen=True)
class InputDep:
    name: str


@dataclass(frozen=True)
class QueryDep:
    key: QueryKey


Dependency = InputDep | QueryDep


@dataclass
class InputSlot:
    value: float
    changed_at: int


@dataclass
class MemoEntry:
    value: Any
    changed_at: int
    last_validated_at: int
    dependencies: tuple[Dependency, ...]


@dataclass
class ActiveQueryFrame:
    key: QueryKey
    dependencies: list[Dependency]


class Runtime:
    def __init__(self) -> None:
        self._revision = 0
        self._inputs: dict[str, InputSlot] = {}
        self._memo: dict[QueryKey, MemoEntry] = {}
        self._active_frames: list[ActiveQueryFrame] = []
        self._execute_counts: dict[QueryKey, int] = defaultdict(int)

    @property
    def revision(self) -> int:
        return self._revision

    def set_input(self, name: str, value: float) -> None:
        current = self._inputs.get(name)
        if current and current.value == value:
            return
        self._revision += 1
        self._inputs[name] = InputSlot(value=value, changed_at=self._revision)

    def read_input(self, name: str) -> float:
        slot = self._inputs.get(name)
        if slot is None:
            raise KeyError(f"Unknown input {name!r}")
        self._record_dependency(InputDep(name))
        return slot.value

    def query(self, key: QueryKey) -> Any:
        value = self._execute_query(key)
        self._record_dependency(QueryDep(key))
        return value

    def memo_for(self, key: QueryKey) -> MemoEntry | None:
        return self._memo.get(key)

    def execute_count(self, key: QueryKey) -> int:
        return self._execute_counts[key]

    def _execute_query(self, key: QueryKey) -> Any:
        memo = self._memo.get(key)
        if memo and self._memo_is_valid(memo):
            return memo.value
        return self._recompute_query(key, memo)

    def _memo_is_valid(self, memo: MemoEntry) -> bool:
        if memo.last_validated_at == self._revision:
            return True

        for dependency in memo.dependencies:
            if self._dependency_changed_after(dependency, memo.last_validated_at):
                return False

        memo.last_validated_at = self._revision
        return True

    def _dependency_changed_after(self, dependency: Dependency, revision: int) -> bool:
        if isinstance(dependency, InputDep):
            slot = self._inputs.get(dependency.name)
            if slot is None:
                raise KeyError(f"Input disappeared: {dependency.name!r}")
            return slot.changed_at > revision

        dep_changed_at = self._query_changed_at(dependency.key)
        return dep_changed_at > revision

    def _query_changed_at(self, key: QueryKey) -> int:
        self._execute_query(key)
        memo = self._memo.get(key)
        if memo is None:
            raise RuntimeError(f"Query did not produce a memo: {key}")
        return memo.changed_at

    def _recompute_query(self, key: QueryKey, previous: MemoEntry | None) -> Any:
        if any(frame.key == key for frame in self._active_frames):
            raise RuntimeError(f"Cycle detected while evaluating {key}")

        frame = ActiveQueryFrame(key=key, dependencies=[])
        self._active_frames.append(frame)
        try:
            kwargs = dict(key.kwargs_items)
            value = key.func(*key.args, **kwargs)
        finally:
            self._active_frames.pop()

        unique_dependencies = tuple(dict.fromkeys(frame.dependencies))

        changed_at = self._revision
        if previous is not None and previous.value == value:
            # Backdate: unchanged query results keep original changed_at.
            changed_at = previous.changed_at

        self._memo[key] = MemoEntry(
            value=value,
            changed_at=changed_at,
            last_validated_at=self._revision,
            dependencies=unique_dependencies,
        )
        self._execute_counts[key] += 1
        return value

    def _record_dependency(self, dependency: Dependency) -> None:
        if self._active_frames:
            self._active_frames[-1].dependencies.append(dependency)


_runtime = Runtime()


def _ensure_hashable_call(func: Callable[..., Any], args: tuple[Any, ...], kwargs_items: tuple[tuple[str, Any], ...]) -> None:
    try:
        hash(args)
        hash(kwargs_items)
    except TypeError as exc:
        raise TypeError(f"Arguments to memoized function {func.__name__} must be hashable") from exc


def _call_key(func: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any]) -> QueryKey:
    kwargs_items = tuple(sorted(kwargs.items()))
    _ensure_hashable_call(func, args, kwargs_items)
    return QueryKey(func=func, args=args, kwargs_items=kwargs_items)


def _unwrap(func: Callable[..., Any]) -> Callable[..., Any]:
    original = getattr(func, "__salsa_original__", None)
    if original is None:
        return func
    return original


def reset_runtime() -> None:
    global _runtime
    _runtime = Runtime()


def current_revision() -> int:
    return _runtime.revision


def set_input(name: str, value: float) -> None:
    _runtime.set_input(name, value)


def read_input(name: str) -> float:
    return _runtime.read_input(name)


def memo_entry(func: Callable[..., Any], *args: Any, **kwargs: Any) -> MemoEntry | None:
    key = _call_key(_unwrap(func), args, kwargs)
    return _runtime.memo_for(key)


def execute_count(func: Callable[..., Any], *args: Any, **kwargs: Any) -> int:
    key = _call_key(_unwrap(func), args, kwargs)
    return _runtime.execute_count(key)


def memoized(func: Callable[P, R]) -> Callable[P, R]:
    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        key = _call_key(func, args, dict(kwargs))
        return _runtime.query(key)

    setattr(wrapper, "__salsa_original__", func)
    return wrapper
