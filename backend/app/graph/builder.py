from collections.abc import Iterable

import networkx as nx

SYMBOL_SEP = "::"


class NodeNotFoundError(KeyError):
    """Aranan düğüm grafikte yok."""

    def __init__(self, query: str):
        super().__init__(query)
        self.query = query

    def __str__(self) -> str:
        return f"'{self.query}' adında bir düğüm bulunamadı."


class GraphBuilder:
    def __init__(self):
        # Yönlü bir graf (Directed Graph) başlatıyoruz
        self.graph = nx.DiGraph()

    def add_parsed_data(self, parsed_data: dict):
        for file_id in parsed_data.get("files", []):
            self.graph.add_node(file_id, node_type="file")

        for cls_name in parsed_data.get("classes", []):
            self.graph.add_node(cls_name, node_type="class")

        for func_name in parsed_data.get("functions", []):
            self.graph.add_node(func_name, node_type="function")

        for endpoint in parsed_data.get("endpoints", []):
            attrs = {k: v for k, v in endpoint.items() if k != "id"}
            self.graph.add_node(endpoint["id"], node_type="endpoint", **attrs)

        for table in parsed_data.get("tables", []):
            attrs = {k: v for k, v in table.items() if k != "id"}
            self.graph.add_node(table["id"], node_type="table", **attrs)

        for column in parsed_data.get("columns", []):
            attrs = {k: v for k, v in column.items() if k != "id"}
            self.graph.add_node(column["id"], node_type="column", **attrs)

        for node_id, attrs in parsed_data.get("attributes", {}).items():
            if node_id in self.graph:
                self.graph.nodes[node_id].update(attrs)

        for node_id, names in parsed_data.get("annotations", {}).items():
            if node_id in self.graph:
                self.graph.nodes[node_id]["annotations"] = names

        for node_id, role in parsed_data.get("roles", {}).items():
            if node_id in self.graph:
                self.graph.nodes[node_id]["role"] = role

    def add_relationship(self, source: str, target: str, relation_type: str = "uses"):
        self.graph.add_edge(source, target, relation_type=relation_type)

    def find_nodes(self, query: str) -> list:
        """Kullanıcının yazdığı adı düğüm kimliklerine çevirir.

        Sırasıyla dener: tam kimlik ("a.py::Service.run"), nitelikli ad
        ("Service.run"), kısa ad ("run"). Aynı kısa ada sahip birden çok
        düğüm varsa hepsini döndürür.
        """
        query = query.strip()
        if query in self.graph:
            return [query]

        matches = []
        for node in self.graph.nodes:
            if SYMBOL_SEP not in node:
                continue
            qualname = node.split(SYMBOL_SEP, 1)[1]
            # "run" -> hem "b.py::run" hem "a.py::Service.run"
            if qualname == query or qualname.endswith("." + query):
                matches.append(node)

        if not matches:
            raise NodeNotFoundError(query)
        return sorted(matches)

    def get_affected_nodes(self, changed_node: str | Iterable[str]) -> list:
        """Verilen düğüm(ler) değişirse etkilenen (onlara ulaşan) tüm düğümler."""
        nodes = [changed_node] if isinstance(changed_node, str) else list(changed_node)
        affected = set()
        for node in nodes:
            if node not in self.graph:
                raise NodeNotFoundError(node)
            affected |= nx.ancestors(self.graph, node)
        return list(affected - set(nodes))

    def prune_unaffected_nodes(self, changed_node: str | Iterable[str]):
        nodes = [changed_node] if isinstance(changed_node, str) else list(changed_node)
        nodes_to_keep = set(self.get_affected_nodes(nodes)) | set(nodes)

        self.graph.remove_nodes_from([n for n in list(self.graph.nodes) if n not in nodes_to_keep])

    def get_graph_summary(self) -> dict:
        return {
            "nodes": self.graph.number_of_nodes(),
            "edges": self.graph.number_of_edges(),
            "node_list": list(self.graph.nodes(data=True)),
            "edge_list": list(self.graph.edges(data=True))
        }
