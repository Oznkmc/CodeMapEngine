"""LAAST katmanı testleri: adaptörler, bağlayıcı, dil bağımsızlığı, JSON, CLI."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from backend.app.code_parser import CodeParser
from backend.app.laast.__main__ import main as cli_main
from backend.app.laast.linker import link
from backend.app.laast.model import (
    FunctionKind,
    LFunction,
    LModule,
    LType,
    RefKind,
    TypeKind,
    iter_symbols,
)
from backend.app.laast.serialize import to_dict
from tests.test_code_parser import write_files


def build(files: dict):
    with tempfile.TemporaryDirectory() as root:
        write_files(root, files)
        project = CodeParser().parse_laast(root)
    parsed, relations = link(project)
    edges = {(r["source"], r["target"], r["relation_type"]) for r in relations}
    return project, parsed, edges


def module(project, module_id: str) -> LModule:
    return next(m for m in project.modules if m.id == module_id)


def symbol(project, symbol_id: str) -> LType | LFunction:
    for m in project.modules:
        for _, s in iter_symbols(m):
            if s.id == symbol_id:
                return s
    raise AssertionError(f"{symbol_id} bulunamadı")


def refs(container, kind=None):
    return [(r.kind, r.qualifier, r.name) for r in container.references if kind is None or r.kind == kind]


class PythonAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, cls.parsed, cls.edges = build({
            "pkg/__init__.py": "",
            "pkg/models.py": "class User: pass\n",
            "pkg/api.py": """
                from fastapi import FastAPI
                from .models import User
                import requests

                app = FastAPI()

                class BaseRepo: pass

                class Repo(BaseRepo, metaclass=Meta):
                    table: str = "users"
                    cache = {}

                    def __init__(self, db: Database, *args, retries: int = 3, **kw):
                        self.db = db

                @app.get("/users/{id}", tags=["users"])
                @cached
                def get_user(id: int) -> User:
                    return requests.get(f"http://svc/users/{id}")

                @app.get("")
                def root(): pass
            """,
        })

    def test_module_and_imports(self):
        m = module(self.project, "pkg/api.py")
        self.assertEqual(m.language, "python")
        self.assertFalse(m.has_errors)
        self.assertEqual(
            [(i.raw, i.target) for i in m.imports],
            [("fastapi", None), (".models", "pkg/models.py"), ("requests", None)],
        )

    def test_class_inheritance_fields_and_constructor(self):
        repo = symbol(self.project, "pkg/api.py::Repo")
        self.assertEqual(repo.kind, TypeKind.CLASS)
        # metaclass anahtar kelimeli argümandır, kalıtım değildir
        self.assertEqual(refs(repo, RefKind.INHERIT), [(RefKind.INHERIT, "", "BaseRepo")])
        self.assertEqual([(f.name, f.type_names) for f in repo.fields], [("table", ["str"]), ("cache", [])])

        init = symbol(self.project, "pkg/api.py::Repo.__init__")
        self.assertEqual(init.kind, FunctionKind.CONSTRUCTOR)
        self.assertEqual(
            [(p.name, p.type_names) for p in init.parameters],
            [("self", []), ("db", ["Database"]), ("args", []), ("retries", ["int"]), ("kw", [])],
        )
        self.assertIn(("pkg/api.py::Repo", "pkg/api.py::BaseRepo", "inherits"), self.edges)

    def test_decorators_become_annotations(self):
        func = symbol(self.project, "pkg/api.py::get_user")
        self.assertEqual(func.kind, FunctionKind.FUNCTION)
        route, cached = func.annotations
        self.assertEqual(route.name, "app.get")
        self.assertEqual(route.arguments[0].value, "/users/{id}")
        self.assertTrue(route.arguments[0].is_string)
        self.assertEqual(route.arguments[1].name, "tags")
        self.assertEqual(cached.name, "cached")
        self.assertEqual(cached.arguments, [])

    def test_calls_keep_string_arguments_and_type_hints(self):
        func = symbol(self.project, "pkg/api.py::get_user")
        call = next(r for r in func.references if r.kind == RefKind.CALL)
        self.assertEqual((call.qualifier, call.name), ("requests", "get"))
        self.assertEqual(call.arguments[0].value, "http://svc/users/{id}")
        self.assertIn((RefKind.TYPE_USE, "", "User"), refs(func))
        self.assertIn(("pkg/api.py::get_user", "pkg/models.py::User", "uses"), self.edges)

    def test_empty_string_argument_survives_serialization(self):
        data = to_dict(self.project)
        api = next(m for m in data["modules"] if m["id"] == "pkg/api.py")
        root = next(f for f in api["functions"] if f["name"] == "root")
        self.assertEqual(root["annotations"][0]["arguments"], [{"value": "", "is_string": True}])

    def test_syntax_errors_are_flagged_not_fatal(self):
        project, parsed, _ = build({"broken.py": "class User:\n    def broken(\n"})
        self.assertTrue(project.modules[0].has_errors)
        self.assertIn("broken.py::User", parsed["classes"])


class TypeScriptAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, cls.parsed, cls.edges = build({
            "src/users.controller.ts": """
                import axios from 'axios';
                import { User } from './models';
                const legacy = require('./legacy');

                @Controller('users')
                export class UserController extends Base {
                  private repo: UserRepo;

                  @Get(':id')
                  find(id: string, page = 1): User {
                    fetch(`/api/users/${id}`);
                    return axios.get('/api/v2/users');
                  }
                }
            """,
            "src/models.ts": """
                export interface User { name: string }
                export class Base {}
                export class UserRepo {}
            """,
            "src/legacy.js": "module.exports = {};\n",
        })
        cls.module = module(cls.project, "src/users.controller.ts")

    def test_imports_including_require(self):
        self.assertEqual(self.module.language, "typescript")
        self.assertEqual(
            [(i.raw, i.target) for i in self.module.imports],
            [("axios", None), ("./models", "src/models.ts"), ("./legacy", "src/legacy.js")],
        )

    def test_decorators_fields_and_parameters(self):
        cls = symbol(self.project, "src/users.controller.ts::UserController")
        self.assertEqual([(a.name, a.arguments[0].value) for a in cls.annotations], [("Controller", "users")])
        self.assertEqual([(f.name, f.type_names) for f in cls.fields], [("repo", ["UserRepo"])])

        find = symbol(self.project, "src/users.controller.ts::UserController.find")
        self.assertEqual(find.kind, FunctionKind.METHOD)
        self.assertEqual([(a.name, a.arguments[0].value) for a in find.annotations], [("Get", ":id")])
        self.assertEqual([p.name for p in find.parameters], ["id", "page"])

    def test_http_client_calls_keep_url_arguments(self):
        find = symbol(self.project, "src/users.controller.ts::UserController.find")
        calls = {(r.qualifier, r.name): r for r in find.references if r.kind == RefKind.CALL}
        self.assertEqual(calls[("", "fetch")].arguments[0].value, "/api/users/${id}")
        self.assertEqual(calls[("axios", "get")].arguments[0].value, "/api/v2/users")

    def test_links(self):
        self.assertIn(
            ("src/users.controller.ts::UserController", "src/models.ts::Base", "inherits"), self.edges
        )
        self.assertIn(
            ("src/users.controller.ts::UserController", "src/models.ts::UserRepo", "uses"), self.edges
        )
        self.assertIn(
            ("src/users.controller.ts::UserController.find", "src/models.ts::User", "uses"), self.edges
        )


class CSharpAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, cls.parsed, cls.edges = build({
            "Api/OrdersController.cs": """
                using Shop.Domain;
                namespace Shop.Api;

                [ApiController]
                [Route("api/orders")]
                public class OrdersController : ControllerBase
                {
                    private readonly OrderRepository _repo, _backup;
                    public Order Latest { get; set; }

                    public OrdersController(OrderRepository repo) { _repo = repo; }

                    [HttpGet("{id}", Name = "GetOrder")]
                    public Order Get(int id) => _repo.Find(id);
                }
            """,
            "Domain/Order.cs": """
                namespace Shop.Domain;
                public class Order {}
                public class OrderRepository { public Order Find(int id) => new Order(); }
            """,
        })

    def test_namespace_usings_and_fields(self):
        m = module(self.project, "Api/OrdersController.cs")
        self.assertEqual(m.namespace, "Shop.Api")
        self.assertEqual(m.visible_namespaces, ["Shop.Domain"])
        ctrl = symbol(self.project, "Api/OrdersController.cs::OrdersController")
        self.assertEqual(
            [(f.name, f.type_names) for f in ctrl.fields],
            [("_repo", ["OrderRepository"]), ("_backup", ["OrderRepository"]), ("Latest", ["Order"])],
        )

    def test_attributes_with_named_arguments(self):
        ctrl = symbol(self.project, "Api/OrdersController.cs::OrdersController")
        self.assertEqual([a.name for a in ctrl.annotations], ["ApiController", "Route"])
        self.assertEqual(ctrl.annotations[1].arguments[0].value, "api/orders")

        get = symbol(self.project, "Api/OrdersController.cs::OrdersController.Get")
        (http_get,) = get.annotations
        self.assertEqual(
            [(a.name, a.value, a.is_string) for a in http_get.arguments],
            [(None, "{id}", True), ("Name", "GetOrder", True)],
        )

    def test_constructor_return_type_and_links(self):
        ctor = symbol(self.project, "Api/OrdersController.cs::OrdersController.OrdersController")
        self.assertEqual(ctor.kind, FunctionKind.CONSTRUCTOR)
        get = "Api/OrdersController.cs::OrdersController.Get"
        self.assertIn((get, "Domain/Order.cs::Order", "uses"), self.edges)  # dönüş türü
        self.assertIn((get, "Domain/Order.cs::OrderRepository.Find", "calls"), self.edges)
        find = "Domain/Order.cs::OrderRepository.Find"
        self.assertIn((find, "Domain/Order.cs::Order", "calls"), self.edges)


class JavaAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, cls.parsed, cls.edges = build({
            "src/com/shop/api/OrderController.java": """
                package com.shop.api;

                import com.shop.domain.Order;
                import com.shop.data.*;
                import static com.shop.util.Strings.trim;

                @RestController
                @RequestMapping("/api/orders")
                public class OrderController extends BaseController implements Auditable {
                    private final OrderRepository repo;

                    public OrderController(OrderRepository repo) { this.repo = repo; }

                    @GetMapping(value = "/{id}", produces = "application/json")
                    public Order get(@PathVariable Long id) { return repo.find(id); }

                    @PostMapping
                    public void create(Order order) { order.validate(); repo.save(order); trim("x"); }
                }
            """,
            "src/com/shop/api/BaseController.java":
                "package com.shop.api;\npublic abstract class BaseController {}\n",
            "src/com/shop/api/Auditable.java": "package com.shop.api;\npublic interface Auditable {}\n",
            "src/com/shop/domain/Order.java": """
                package com.shop.domain;
                public class Order { public void validate() {} }
                record Money(java.math.BigDecimal amount, String currency) {}
            """,
            "src/com/shop/data/OrderRepository.java": """
                package com.shop.data;
                import com.shop.domain.Order;
                public class OrderRepository {
                    public Order find(Long id) { return new Order(); }
                    public void save(Order o) {}
                }
            """,
            "src/com/shop/util/Strings.java": """
                package com.shop.util;
                public final class Strings { public static String trim(String s) { return s; } }
            """,
            "target/classes/Gen.java": "public class Gen {}\n",
        })
        cls.ctrl_file = "src/com/shop/api/OrderController.java"

    def test_package_and_imports(self):
        m = module(self.project, self.ctrl_file)
        self.assertEqual(m.language, "java")
        self.assertEqual(m.namespace, "com.shop.api")
        self.assertEqual(m.visible_namespaces, ["com.shop.domain", "com.shop.data", "com.shop.util"])
        self.assertEqual(
            [i.raw for i in m.imports], ["com.shop.domain.Order", "com.shop.data.*", "com.shop.util.Strings"]
        )
        self.assertNotIn("target/classes/Gen.java", self.parsed["files"])

    def test_annotations_and_kinds(self):
        ctrl = symbol(self.project, f"{self.ctrl_file}::OrderController")
        self.assertEqual([a.name for a in ctrl.annotations], ["RestController", "RequestMapping"])
        self.assertEqual(ctrl.annotations[1].arguments[0].value, "/api/orders")
        self.assertEqual([(f.name, f.type_names) for f in ctrl.fields], [("repo", ["OrderRepository"])])

        get = symbol(self.project, f"{self.ctrl_file}::OrderController.get")
        self.assertEqual(get.kind, FunctionKind.METHOD)
        (mapping,) = get.annotations
        self.assertEqual(
            [(a.name, a.value) for a in mapping.arguments],
            [("value", "/{id}"), ("produces", "application/json")],
        )
        self.assertEqual([(p.name, p.type_names) for p in get.parameters], [("id", ["Long"])])

        ctor = symbol(self.project, f"{self.ctrl_file}::OrderController.OrderController")
        self.assertEqual(ctor.kind, FunctionKind.CONSTRUCTOR)

        money = symbol(self.project, "src/com/shop/domain/Order.java::Money")
        self.assertEqual(money.kind, TypeKind.RECORD)
        self.assertEqual([(f.name, f.type_names) for f in money.fields],
                         [("amount", ["BigDecimal"]), ("currency", ["String"])])

    def test_links_across_packages(self):
        c = self.ctrl_file
        repo = "src/com/shop/data/OrderRepository.java::OrderRepository"
        expected = {
            (c, "src/com/shop/domain/Order.java", "imports_file"),
            (c, "src/com/shop/util/Strings.java", "imports_file"),
            (f"{c}::OrderController", "src/com/shop/api/BaseController.java::BaseController", "inherits"),
            (f"{c}::OrderController", "src/com/shop/api/Auditable.java::Auditable", "inherits"),
            (f"{c}::OrderController", "src/com/shop/data/OrderRepository.java::OrderRepository", "uses"),
            (f"{c}::OrderController.get", "src/com/shop/domain/Order.java::Order", "uses"),
            (f"{c}::OrderController.get", f"{repo}.find", "calls"),
            (f"{c}::OrderController.create", "src/com/shop/domain/Order.java::Order.validate", "calls"),
            (f"{c}::OrderController.create", f"{repo}.save", "calls"),
            (f"{c}::OrderController.create", "src/com/shop/util/Strings.java::Strings.trim", "calls"),
            ("src/com/shop/data/OrderRepository.java::OrderRepository.find",
             "src/com/shop/domain/Order.java::Order", "calls"),
        }
        self.assertLessEqual(expected, self.edges)
        # Paket içe aktarması (data.*) tek bir dosyaya bağlanmaz
        self.assertFalse(any(t.startswith("src/com/shop/data") for s, t, r in self.edges
                             if s == c and r == "imports_file"))


# Aynı program dört dilde: LAAST'tan üretilen graf (dosya adları dışında) aynı olmalı.
SAME_PROGRAM = {
    "python": {
        "models.py": """
            class Entity:
                pass

            class Order(Entity):
                def validate(self):
                    pass
        """,
        "service.py": """
            from models import Order

            class Repository:
                def save(self, order: Order):
                    order.validate()

            class Service:
                repo: Repository

                def run(self):
                    o = Order()
                    self.repo.save(o)
        """,
    },
    "typescript": {
        "models.ts": """
            export class Entity {}
            export class Order extends Entity {
              validate() {}
            }
        """,
        "service.ts": """
            import { Order } from './models';
            export class Repository {
              save(order: Order) { order.validate(); }
            }
            export class Service {
              repo: Repository;
              run() { const o = new Order(); this.repo.save(o); }
            }
        """,
    },
    "csharp": {
        "Models.cs": """
            namespace Shop;
            public class Entity {}
            public class Order : Entity {
                public void validate() {}
            }
        """,
        "Service.cs": """
            namespace Shop;
            public class Repository {
                public void save(Order order) { order.validate(); }
            }
            public class Service {
                private Repository repo;
                public void run() { var o = new Order(); repo.save(o); }
            }
        """,
    },
    "java": {
        "Models.java": """
            package shop;
            class Entity {}
            class Order extends Entity {
                public void validate() {}
            }
        """,
        "Service.java": """
            package shop;
            class Repository {
                public void save(Order order) { order.validate(); }
            }
            class Service {
                private Repository repo;
                public void run() { var o = new Order(); repo.save(o); }
            }
        """,
    },
}


def normalized_graph(files: dict) -> tuple[set, set]:
    """Dosya kimliklerini 'models'/'service' gibi ortak adlara indirger."""
    project, parsed, edges = build(files)

    def norm(node_id: str) -> str:
        path, _, qualname = node_id.partition("::")
        stem = os.path.splitext(os.path.basename(path))[0].lower()
        return f"{stem}::{qualname}" if qualname else stem

    symbols = {
        (type(s).__name__, s.qualname, getattr(s, "kind", None))
        for m in project.modules for _, s in iter_symbols(m)
    }
    graph = {(norm(s), norm(t), r) for s, t, r in edges if r != "imports_file"}
    return symbols, graph


class LanguageAgnosticTests(unittest.TestCase):
    def test_same_program_produces_same_laast_and_graph(self):
        results = {lang: normalized_graph(files) for lang, files in SAME_PROGRAM.items()}
        ref_symbols, ref_graph = results["python"]

        self.assertIn(("service::Service.run", "models::Order", "calls"), ref_graph)
        self.assertIn(("models::Order", "models::Entity", "inherits"), ref_graph)
        self.assertIn(("service::Service", "service::Repository", "uses"), ref_graph)

        for lang, (symbols, graph) in results.items():
            with self.subTest(lang=lang):
                self.assertEqual(symbols, ref_symbols)
                self.assertEqual(graph, ref_graph)


class LinkerQualifiedCallTests(unittest.TestCase):
    def test_call_on_other_object_does_not_resolve_to_caller(self):
        # Denetleyicideki create, servisin aynı adlı metodunu çağırıyor (Train Ticket'taki desen)
        _, _, edges = build({
            "api/OrderController.java": """
                package api;
                import svc.OrderService;
                public class OrderController {
                    private OrderService orderService;
                    public Object create(Object o) { return ok(orderService.create(o)); }
                    public Object again(Object o) { return this.create(o); }
                }
            """,
            "svc/OrderService.java": """
                package svc;
                public class OrderService { public Object create(Object o) { return o; } }
            """,
        })
        calls = {(s, t) for s, t, r in edges if r == "calls"}
        self.assertIn(("api/OrderController.java::OrderController.create",
                       "svc/OrderService.java::OrderService.create"), calls)
        # this.create() hâlâ kendi sınıfındaki metoda bağlanır
        self.assertIn(("api/OrderController.java::OrderController.again",
                       "api/OrderController.java::OrderController.create"), calls)
        self.assertNotIn(("api/OrderController.java::OrderController.again",
                          "svc/OrderService.java::OrderService.create"), calls)


class SerializationAndCliTests(unittest.TestCase):
    def test_to_dict_is_json_and_has_stats(self):
        project, _, _ = build(SAME_PROGRAM["java"])
        data = json.loads(json.dumps(to_dict(project)))
        self.assertEqual(data["schema"], "laast")
        self.assertEqual(data["stats"]["languages"], {"java": 2})
        self.assertEqual(data["stats"]["types"], 4)
        order = next(t for m in data["modules"] for t in m.get("types", []) if t["name"] == "Order")
        self.assertEqual(order["kind"], "class")
        self.assertEqual(order["references"], [{"kind": "inherit", "name": "Entity", "line": 3}])

    def test_cli_writes_laast_file(self):
        with tempfile.TemporaryDirectory() as root:
            write_files(root, SAME_PROGRAM["python"])
            out = os.path.join(root, "out.json")
            with redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(cli_main([root, "-o", out]), 0)
            stats = json.loads(stdout.getvalue())
            with open(out, encoding="utf-8") as f:
                data = json.load(f)
        self.assertEqual(stats["modules"], 2)
        self.assertEqual(len(data["modules"]), 2)


if __name__ == "__main__":
    unittest.main()
