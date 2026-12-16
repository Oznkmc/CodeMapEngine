import os
import shutil
import tempfile
import unittest

from fastapi import HTTPException

from backend.app import main
from backend.app.git_fetcher import GitFetcher, InvalidRepoUrlError
from backend.app.graph.builder import GraphBuilder, NodeNotFoundError


class GraphBuilderTests(unittest.TestCase):
    def test_adds_nodes_from_parsed_data(self):
        builder = GraphBuilder()
        dummy_data = {
            "classes": ["UserService", "OrderModel"],
            "functions": ["create_user", "delete_order"]
        }
        builder.add_parsed_data(dummy_data)

        # İlişkileri kuralım (API -> Veritabanı Modeli / Sınıf)
        builder.add_relationship("create_user", "UserService", relation_type="calls")
        builder.add_relationship("delete_order", "OrderModel", relation_type="modifies")

        summary = builder.get_graph_summary()

        # 4 düğüm ve 2 ilişki (edge) olmalı
        self.assertEqual(summary["nodes"], 4)
        self.assertEqual(summary["edges"], 2)

        print("\n--- Graf Özeti ---")
        print("Düğümler:", summary["node_list"])
        print("İlişkiler (Kenarlar):", summary["edge_list"])

    def test_blast_radius_calculation(self):
        builder = GraphBuilder()

        # 1. Düğümleri Sisteme Yükle
        dummy_data = {
            "classes": ["UserModel", "UserService"],
            "functions": ["create_user", "get_user"]
        }
        builder.add_parsed_data(dummy_data)

        # 2. Üç Katmanlı Mimari İlişkisini Kur (API -> Servis -> Veritabanı)
        builder.add_relationship("create_user", "UserService", relation_type="calls")
        builder.add_relationship("get_user", "UserService", relation_type="calls")
        builder.add_relationship("UserService", "UserModel", relation_type="uses")

        # 3. Zafiyet Yayılımı (Contagion) Simülasyonunu Başlat
        # "UserModel tablosunda bir kolon silinirse kimler etkilenir?"
        affected_by_model = builder.get_affected_nodes("UserModel")

        # "UserService iş mantığında bir hata çıkarsa kimler etkilenir?"
        affected_by_service = builder.get_affected_nodes("UserService")

        print("\n--- API ImpactGuard (Blast-Radius) Simülasyonu ---")
        print(f"UserModel değişirse etkilenecek (çökecek) yapılar: {affected_by_model}")
        print(f"UserService değişirse etkilenecek (çökecek) yapılar: {affected_by_service}")

        # 4. Doğrulamalar
        self.assertIn("UserService", affected_by_model)
        self.assertIn("create_user", affected_by_model)
        self.assertIn("get_user", affected_by_model)

        self.assertIn("get_user", affected_by_service)
        self.assertNotIn("UserModel", affected_by_service)

    def test_cognitive_overload_pruning(self):
        builder = GraphBuilder()

        # 1. Sisteme karmaşık bir yapı yüklüyoruz (İlgili ve İlgisiz düğümler bir arada)
        dummy_data = {
            "classes": ["UserModel", "UserService", "PaymentModel", "PaymentService"],
            "functions": ["create_user", "process_payment"]
        }
        builder.add_parsed_data(dummy_data)

        # 2. İlişkileri kuralım
        # Kullanıcı Modülü Zinciri (Blast-Radius içinde kalacaklar)
        builder.add_relationship("create_user", "UserService", relation_type="calls")
        builder.add_relationship("UserService", "UserModel", relation_type="uses")

        # Ödeme Modülü Zinciri (İlgisiz kısım, budanması gerekiyor)
        builder.add_relationship("process_payment", "PaymentService", relation_type="calls")
        builder.add_relationship("PaymentService", "PaymentModel", relation_type="uses")

        # Budamadan önceki düğüm sayısını kontrol edelim (Toplam 6 düğüm olmalı)
        self.assertEqual(builder.get_graph_summary()["nodes"], 6)

        # 3. Akıllı Budama (Pruning) İşlemini Başlat
        builder.prune_unaffected_nodes("UserModel")

        summary_after_pruning = builder.get_graph_summary()
        remaining_nodes = [node[0] for node in summary_after_pruning["node_list"]]

        print("\n--- Bilişsel Yük Yönetimi (Pruning) Simülasyonu ---")
        print(f"Budamadan sonra kalan düğümler (Sadece odaklanılması gerekenler): {remaining_nodes}")

        # 4. Doğrulamalar
        self.assertEqual(summary_after_pruning["nodes"], 3)
        self.assertIn("UserModel", remaining_nodes)
        self.assertIn("UserService", remaining_nodes)
        self.assertIn("create_user", remaining_nodes)

        # İlgisiz ödeme (Payment) modülü grafikten tamamen silinmiş olmalı
        self.assertNotIn("PaymentModel", remaining_nodes)
        self.assertNotIn("PaymentService", remaining_nodes)
        self.assertNotIn("process_payment", remaining_nodes)


    def test_unknown_node_raises_clear_error(self):
        builder = GraphBuilder()
        builder.add_parsed_data({"classes": ["UserModel"]})

        with self.assertRaises(NodeNotFoundError):
            builder.prune_unaffected_nodes("YokBoyle")
        with self.assertRaises(NodeNotFoundError):
            builder.find_nodes("YokBoyle")
        # Hata sonrası graf bozulmamalı
        self.assertEqual(builder.get_graph_summary()["nodes"], 1)

    def test_find_nodes_by_short_and_qualified_name(self):
        builder = GraphBuilder()
        builder.add_parsed_data({
            "files": ["a.py", "b.py"],
            "classes": ["a.py::Service"],
            "functions": ["a.py::Service.run", "b.py::run"],
        })

        self.assertEqual(builder.find_nodes("a.py"), ["a.py"])
        self.assertEqual(builder.find_nodes("Service.run"), ["a.py::Service.run"])
        self.assertEqual(builder.find_nodes("run"), ["a.py::Service.run", "b.py::run"])
        self.assertEqual(builder.graph.nodes["a.py"]["node_type"], "file")


class AnalyzeEndpointTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        with open(os.path.join(self.repo, "m.py"), "w", encoding="utf-8") as f:
            f.write("class Model:\n    pass\n\ndef use():\n    Model()\n\ndef other():\n    pass\n")

        self.cleaned = []
        self._clone = main.GitFetcher.clone_repository
        self._cleanup = main.GitFetcher.cleanup
        main.GitFetcher.clone_repository = staticmethod(lambda url: self.repo)
        main.GitFetcher.cleanup = staticmethod(self.cleaned.append)

    def tearDown(self):
        main.GitFetcher.clone_repository = self._clone
        main.GitFetcher.cleanup = self._cleanup
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_focus_prunes_and_reports_focus_nodes(self):
        result = main.analyze_impact(main.AnalyzeRequest(repo_url="x", target_node="Model"))

        self.assertEqual(result["focus_nodes"], ["m.py::Model"])
        ids = {node for node, _ in result["graph_data"]["node_list"]}
        self.assertEqual(ids, {"m.py::Model", "m.py::use", "m.py"})
        self.assertEqual(self.cleaned, [self.repo])  # geçici klasör silindi

    def test_unknown_focus_returns_404_and_cleans_up(self):
        with self.assertRaises(HTTPException) as ctx:
            main.analyze_impact(main.AnalyzeRequest(repo_url="x", target_node="YokBoyle"))
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(self.cleaned, [self.repo])

    def test_invalid_url_returns_400(self):
        main.GitFetcher.clone_repository = self._clone
        with self.assertRaises(HTTPException) as ctx:
            main.analyze_impact(main.AnalyzeRequest(repo_url="file:///etc/passwd"))
        self.assertEqual(ctx.exception.status_code, 400)


class GitFetcherTests(unittest.TestCase):
    def test_only_public_github_https_urls_are_accepted(self):
        self.assertEqual(
            GitFetcher.normalize_url("https://github.com/octocat/Hello-World/"),
            "https://github.com/octocat/Hello-World.git",
        )
        for bad in ["C:/Windows", "file:///etc/passwd", "ext::sh -c id",
                    "https://evil.com/a/b", "https://github.com/a/..", "../repo"]:
            with self.assertRaises(InvalidRepoUrlError, msg=bad):
                GitFetcher.normalize_url(bad)


# Çalıştırma bloğu en altta, girintisiz:
if __name__ == "__main__":
    unittest.main()
