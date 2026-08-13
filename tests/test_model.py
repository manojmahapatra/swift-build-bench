import unittest

from swiftbuildbench.model import (
    GRAPH_SHAPES,
    ModuleGraph,
    ModuleNode,
    WorkloadSpec,
    generate_graph,
    transitive_dependencies,
)


class ModuleGraphTests(unittest.TestCase):
    def test_all_graph_shapes_are_complete_forward_dags(self) -> None:
        for shape in GRAPH_SHAPES:
            with self.subTest(shape=shape):
                spec = WorkloadSpec(module_count=97, graph_shape=shape, max_dependencies=5)
                graph = generate_graph(spec)
                graph.validate()
                self.assertEqual(set(range(97)), transitive_dependencies(graph, graph.roots))
                for node in graph.nodes:
                    self.assertTrue(all(dependency > node.index for dependency in node.dependencies))
                    self.assertLessEqual(len(node.dependencies), spec.max_dependencies)

    def test_generation_is_deterministic(self) -> None:
        spec = WorkloadSpec(module_count=40, graph_shape="random_dag", seed=1234)
        self.assertEqual(generate_graph(spec), generate_graph(spec))
        self.assertEqual(spec.fingerprint, WorkloadSpec(**spec.__dict__).fingerprint)

    def test_fingerprint_changes_with_spec(self) -> None:
        first = WorkloadSpec(module_count=20)
        second = WorkloadSpec(module_count=21)
        self.assertNotEqual(first.fingerprint, second.fingerprint)

    def test_scenario_modules_use_reverse_dependency_semantics(self) -> None:
        graph = ModuleGraph(
            nodes=(
                ModuleNode(0, (1, 2)),
                ModuleNode(1, (3,)),
                ModuleNode(2, (4,)),
                ModuleNode(3, (5,)),
                ModuleNode(4, (5,)),
                ModuleNode(5, ()),
            ),
            roots=(0,),
        )
        self.assertEqual(0, graph.leaf_module())
        self.assertEqual(5, graph.shared_module())
        self.assertEqual([0, 1, 1, 2, 2, 5], graph.transitive_reverse_dependency_counts())


if __name__ == "__main__":
    unittest.main()
