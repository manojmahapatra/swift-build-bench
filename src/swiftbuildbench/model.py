from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import random
from typing import Iterable


GRAPH_SHAPES = ("chain", "balanced", "high_fanout", "layered", "random_dag")
WORKLOAD_GENERATOR_VERSION = "0.1.4"


@dataclass(frozen=True)
class WorkloadSpec:
    module_count: int = 1_000
    sources_per_module: int = 3
    declarations_per_source: int = 8
    graph_shape: str = "layered"
    max_dependencies: int = 4
    seed: int = 2_026_081_000
    project_name: str = "SwiftBuildBench"

    def validate(self) -> None:
        if self.module_count < 2:
            raise ValueError("module_count must be at least 2")
        if self.sources_per_module < 1:
            raise ValueError("sources_per_module must be at least 1")
        if self.declarations_per_source < 1:
            raise ValueError("declarations_per_source must be at least 1")
        if self.graph_shape not in GRAPH_SHAPES:
            raise ValueError(f"graph_shape must be one of {GRAPH_SHAPES}")
        if self.max_dependencies < 1:
            raise ValueError("max_dependencies must be at least 1")
        if not self.project_name.isidentifier():
            raise ValueError("project_name must be a valid identifier")

    @property
    def fingerprint(self) -> str:
        encoded = json.dumps(
            {"generator_version": WORKLOAD_GENERATOR_VERSION, "spec": asdict(self)},
            sort_keys=True,
        ).encode()
        return hashlib.sha256(encoded).hexdigest()[:16]


@dataclass(frozen=True)
class ModuleNode:
    index: int
    dependencies: tuple[int, ...]

    @property
    def name(self) -> str:
        return f"Module{self.index:04d}"


@dataclass(frozen=True)
class ModuleGraph:
    nodes: tuple[ModuleNode, ...]
    roots: tuple[int, ...]

    def dependencies_of(self, index: int) -> tuple[int, ...]:
        return self.nodes[index].dependencies

    def reverse_dependency_counts(self) -> list[int]:
        counts = [0] * len(self.nodes)
        for node in self.nodes:
            for dependency in node.dependencies:
                counts[dependency] += 1
        return counts

    def transitive_reverse_dependency_counts(self) -> list[int]:
        reverse_dependencies = [set() for _ in self.nodes]
        for node in self.nodes:
            for dependency in node.dependencies:
                reverse_dependencies[dependency].add(node.index)

        counts = []
        for index in range(len(self.nodes)):
            visited: set[int] = set()
            frontier = list(reverse_dependencies[index])
            while frontier:
                dependent = frontier.pop()
                if dependent in visited:
                    continue
                visited.add(dependent)
                frontier.extend(reverse_dependencies[dependent])
            counts.append(len(visited))
        return counts

    def shared_module(self) -> int:
        direct_counts = self.reverse_dependency_counts()
        transitive_counts = self.transitive_reverse_dependency_counts()
        return max(
            range(len(self.nodes)),
            key=lambda index: (transitive_counts[index], direct_counts[index], -index),
        )

    def leaf_module(self) -> int:
        reverse_counts = self.reverse_dependency_counts()
        leaves = [index for index, count in enumerate(reverse_counts) if count == 0]
        return leaves[0]

    def edge_count(self) -> int:
        return sum(len(node.dependencies) for node in self.nodes)

    def validate(self) -> None:
        node_count = len(self.nodes)
        if tuple(node.index for node in self.nodes) != tuple(range(node_count)):
            raise ValueError("module indices must be contiguous")
        for node in self.nodes:
            for dependency in node.dependencies:
                if dependency <= node.index or dependency >= node_count:
                    raise ValueError(
                        f"edge {node.index}->{dependency} violates forward-only DAG ordering"
                    )
        reachable = set(self.roots)
        frontier = list(self.roots)
        while frontier:
            current = frontier.pop()
            for dependency in self.nodes[current].dependencies:
                if dependency not in reachable:
                    reachable.add(dependency)
                    frontier.append(dependency)
        if len(reachable) != node_count:
            missing = sorted(set(range(node_count)) - reachable)
            raise ValueError(f"graph has unreachable modules: {missing[:10]}")


def _tree_graph(module_count: int, fanout: int) -> ModuleGraph:
    nodes = []
    for index in range(module_count):
        first_child = fanout * index + 1
        dependencies = tuple(
            child for child in range(first_child, first_child + fanout) if child < module_count
        )
        nodes.append(ModuleNode(index, dependencies))
    return ModuleGraph(tuple(nodes), (0,))


def _layered_graph(spec: WorkloadSpec) -> ModuleGraph:
    rng = random.Random(spec.seed)
    width = max(2, math.ceil(math.sqrt(spec.module_count)))
    levels = [
        list(range(start, min(start + width, spec.module_count)))
        for start in range(0, spec.module_count, width)
    ]
    dependencies: list[set[int]] = [set() for _ in range(spec.module_count)]
    for level_index in range(len(levels) - 1):
        parents = levels[level_index]
        children = levels[level_index + 1]
        for offset, child in enumerate(children):
            dependencies[parents[offset % len(parents)]].add(child)
        for parent in parents:
            remaining_candidates = sorted(set(children) - dependencies[parent])
            desired = min(
                spec.max_dependencies - len(dependencies[parent]), len(remaining_candidates)
            )
            if desired > 0:
                dependencies[parent].update(rng.sample(remaining_candidates, desired))
    nodes = tuple(
        ModuleNode(index, tuple(sorted(module_dependencies)))
        for index, module_dependencies in enumerate(dependencies)
    )
    return ModuleGraph(nodes, tuple(levels[0]))


def _random_dag(spec: WorkloadSpec) -> ModuleGraph:
    rng = random.Random(spec.seed)
    dependencies: list[set[int]] = [set() for _ in range(spec.module_count)]
    for index in range(spec.module_count - 1):
        candidates = list(range(index + 1, spec.module_count))
        desired = min(rng.randint(1, spec.max_dependencies), len(candidates))
        dependencies[index].update(rng.sample(candidates, desired))
    referenced = {dependency for values in dependencies for dependency in values}
    roots = tuple(index for index in range(spec.module_count) if index not in referenced)
    nodes = tuple(
        ModuleNode(index, tuple(sorted(module_dependencies)))
        for index, module_dependencies in enumerate(dependencies)
    )
    return ModuleGraph(nodes, roots)


def generate_graph(spec: WorkloadSpec) -> ModuleGraph:
    spec.validate()
    if spec.graph_shape == "chain":
        graph = ModuleGraph(
            tuple(
                ModuleNode(index, (index + 1,) if index + 1 < spec.module_count else ())
                for index in range(spec.module_count)
            ),
            (0,),
        )
    elif spec.graph_shape == "balanced":
        graph = _tree_graph(spec.module_count, 2)
    elif spec.graph_shape == "high_fanout":
        graph = _tree_graph(spec.module_count, spec.max_dependencies)
    elif spec.graph_shape == "layered":
        graph = _layered_graph(spec)
    else:
        graph = _random_dag(spec)
    graph.validate()
    return graph


def transitive_dependencies(graph: ModuleGraph, roots: Iterable[int]) -> set[int]:
    visited = set(roots)
    frontier = list(roots)
    while frontier:
        current = frontier.pop()
        for dependency in graph.dependencies_of(current):
            if dependency not in visited:
                visited.add(dependency)
                frontier.append(dependency)
    return visited
