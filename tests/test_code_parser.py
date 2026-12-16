import os
import tempfile
import textwrap
import unittest

from backend.app.code_parser import CodeParser


def write_files(root: str, files: dict) -> None:
    for rel_path, content in files.items():
        path = os.path.join(root, *rel_path.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(content).lstrip())


class CodeParserTests(unittest.TestCase):
    def parse(self, files: dict):
        with tempfile.TemporaryDirectory() as root:
            write_files(root, files)
            parsed, relations = CodeParser().parse_directory(root)
        edges = {(r["source"], r["target"], r["relation_type"]) for r in relations}
        return parsed, edges

    def test_python_classes_functions_and_calls(self):
        parsed, edges = self.parse({
            "helpers.py": """
                def save():
                    pass
            """,
            "service.py": """
                from helpers import save

                class Service:
                    def run(self):
                        save()
                        print("x")
            """,
        })

        self.assertEqual(parsed["files"], ["helpers.py", "service.py"])
        self.assertEqual(parsed["classes"], ["service.py::Service"])
        self.assertCountEqual(
            parsed["functions"], ["helpers.py::save", "service.py::Service.run"]
        )
        self.assertIn(("service.py", "helpers.py", "imports_file"), edges)
        self.assertIn(("service.py", "service.py::Service", "contains"), edges)
        self.assertIn(("service.py::Service", "service.py::Service.run", "contains"), edges)
        self.assertIn(("service.py::Service.run", "helpers.py::save", "calls"), edges)
        # Yerleşik fonksiyonlar (print) haritaya eklenmez
        self.assertFalse(any(t.endswith("print") for _, t, _ in edges))

    def test_same_names_in_different_files_stay_separate(self):
        parsed, edges = self.parse({
            "a.py": """
                def helper():
                    pass

                def use():
                    helper()
            """,
            "b.py": """
                class helper:
                    pass

                def use():
                    helper()
            """,
        })

        self.assertIn("a.py::helper", parsed["functions"])
        self.assertIn("b.py::helper", parsed["classes"])
        # Her dosya kendi tanımını çağırır
        self.assertIn(("a.py::use", "a.py::helper", "calls"), edges)
        self.assertIn(("b.py::use", "b.py::helper", "calls"), edges)
        self.assertNotIn(("a.py::use", "b.py::helper", "calls"), edges)

    def test_python_relative_and_package_imports(self):
        _, edges = self.parse({
            "pkg/__init__.py": "",
            "pkg/models.py": "class User: pass\n",
            "pkg/api.py": """
                from .models import User
                from . import models
                import pkg.models
                import os
            """,
        })

        imports = {(s, t) for s, t, r in edges if r == "imports_file"}
        # "from . import models" paketin __init__.py dosyasını da yükler
        self.assertEqual(
            imports, {("pkg/api.py", "pkg/models.py"), ("pkg/api.py", "pkg/__init__.py")}
        )

    def test_javascript_imports_reexports_and_components(self):
        parsed, edges = self.parse({
            "src/App.jsx": """
                import Header from './components/Header';
                import React from 'react';
                export { util } from './util';
                const legacy = require('./legacy');

                const App = () => {
                  helper();
                  return <div><Header /></div>;
                };
                function helper() { return 1; }
                export default App;
            """,
            "src/components/Header.jsx": "export default function Header() { return <h1>hi</h1>; }\n",
            "src/util.js": "export const util = () => 1;\n",
            "src/legacy.js": "module.exports = {};\n",
        })

        self.assertIn("src/App.jsx::App", parsed["functions"])
        self.assertIn(("src/App.jsx", "src/components/Header.jsx", "imports_file"), edges)
        self.assertIn(("src/App.jsx", "src/util.js", "imports_file"), edges)
        self.assertIn(("src/App.jsx", "src/legacy.js", "imports_file"), edges)
        self.assertIn(("src/App.jsx::App", "src/App.jsx::helper", "calls"), edges)
        self.assertIn(
            ("src/App.jsx::App", "src/components/Header.jsx::Header", "renders_component"), edges
        )

    def test_typescript_and_tsx(self):
        parsed, edges = self.parse({
            "src/main.tsx": """
                import App from './App.tsx'
                import { User } from './models'
                const root = <App />;
                function load(u: User): void { new Service(); }
            """,
            "src/App.tsx": "export default function App() { return <div />; }\n",
            "src/models.ts": """
                export interface User { name: string }
                export class Service extends Base {}
                abstract class Base {}
            """,
            "src/types.d.ts": "declare const x: number;\n",
        })

        self.assertNotIn("src/types.d.ts", parsed["files"])
        self.assertIn("src/models.ts::User", parsed["classes"])
        self.assertIn(("src/main.tsx", "src/App.tsx", "imports_file"), edges)
        self.assertIn(("src/main.tsx", "src/models.ts", "imports_file"), edges)
        self.assertIn(("src/main.tsx", "src/App.tsx::App", "renders_component"), edges)
        self.assertIn(("src/main.tsx::load", "src/models.ts::User", "uses"), edges)
        self.assertIn(("src/main.tsx::load", "src/models.ts::Service", "calls"), edges)
        self.assertIn(("src/models.ts::Service", "src/models.ts::Base", "inherits"), edges)

    def test_csharp_types_inheritance_and_usage(self):
        parsed, edges = self.parse({
            "Domain/BaseEntity.cs": """
                namespace App.Domain.Common;
                public abstract class BaseEntity { public int Id { get; set; } }
            """,
            "Domain/Product.cs": """
                using App.Domain.Common;
                namespace App.Domain.Entities;
                public class Product : BaseEntity, ITenant {
                    public Category Category { get; set; }
                }
                public interface ITenant {}
                public enum Category { A }
            """,
            "Data/Db.cs": """
                using App.Domain.Entities;
                namespace App.Data
                {
                    public class Db {
                        public DbSet<Product> Products { get; set; }
                        public void Seed() { var p = new Product(); Save(p); }
                        private void Save(Product p) {}
                    }
                }
            """,
            "Data/Db.Designer.cs": "public class Generated {}\n",
            "obj/Debug/Gen.cs": "public class Built {}\n",
        })

        self.assertNotIn("Data/Db.Designer.cs", parsed["files"])
        self.assertNotIn("obj/Debug/Gen.cs", parsed["files"])
        self.assertIn("Domain/Product.cs::ITenant", parsed["classes"])
        self.assertIn("Data/Db.cs::Db.Seed", parsed["functions"])
        self.assertIn(("Domain/Product.cs::Product", "Domain/BaseEntity.cs::BaseEntity", "inherits"), edges)
        self.assertIn(("Domain/Product.cs::Product", "Domain/Product.cs::ITenant", "inherits"), edges)
        self.assertIn(("Domain/Product.cs::Product", "Domain/Product.cs::Category", "uses"), edges)
        self.assertIn(("Data/Db.cs::Db", "Domain/Product.cs::Product", "uses"), edges)
        self.assertIn(("Data/Db.cs::Db.Seed", "Domain/Product.cs::Product", "calls"), edges)
        self.assertIn(("Data/Db.cs::Db.Seed", "Data/Db.cs::Db.Save", "calls"), edges)

    def test_invalid_source_does_not_stop_analysis(self):
        parsed, _ = self.parse({
            "broken.py": "class User:\n    def broken(\n",
            "ok.py": "def fine():\n    pass\n",
        })

        self.assertIn("broken.py::User", parsed["classes"])
        self.assertIn("ok.py::fine", parsed["functions"])

    def test_every_relation_points_to_a_known_node(self):
        parsed, edges = self.parse({
            "a.py": "import json\n\ndef f():\n    json.dumps({})\n    len([])\n",
            "b.js": "import x from './missing';\nconsole.log(x);\n",
        })
        known = set(parsed["files"]) | set(parsed["classes"]) | set(parsed["functions"])
        for source, target, _ in edges:
            self.assertIn(source, known)
            self.assertIn(target, known)


if __name__ == "__main__":
    unittest.main()
