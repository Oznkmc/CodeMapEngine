"""Faz 2: uç nokta, istemci çağrısı ve veri varlığı tespiti; diller arası bağlar."""

import os
import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path

from backend.app import main
from backend.app.code_parser import CodeParser
from backend.app.components import detect_components, paths
from backend.app.components.rules import RuleError, load_rules, parse_rule
from backend.app.graph.builder import GraphBuilder
from tests.helpers import REPO_URL, fake_repo

POLYGLOT = Path(__file__).parent / "fixtures" / "polyglot"


def detect_in(files: dict[str, str]):
    """Geçici bir klasöre dosyaları yazıp bileşenleri çıkarır."""
    root = tempfile.mkdtemp()
    try:
        for name, content in files.items():
            path = Path(root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(content), encoding="utf-8")
        return detect_components(CodeParser().parse_laast(root))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def endpoints_of(components):
    return {(e.method, e.path) for e in components.endpoints}


class PathTests(unittest.TestCase):
    def test_variable_styles_normalize_to_braces(self):
        cases = {
            "/users/{id}": "/users/{id}",
            "/users/{id:int}": "/users/{id}",
            "/users/:id": "/users/{id}",
            "/users/<int:id>": "/users/{id}",
            "/users/${user.id}/orders": "/users/{user.id}/orders",
            "http://user-svc:8080/api/users/?page=2": "/api/users",
            "{BASE_URL}/users": "/users",
            "users//list/": "/users/list",
            "": "/",
        }
        for raw, expected in cases.items():
            self.assertEqual(paths.normalize(raw), expected, raw)

    def test_literal_text_reads_concatenation_and_arrays(self):
        self.assertEqual(paths.literal_text('"/api/users/" + id', False), "/api/users/{}")
        self.assertEqual(paths.literal_text('BASE + "/users/" + id + "/x"', False), "{}/users/{}/x")
        self.assertEqual(paths.literal_text('{"/a", "/b"}', False), "/a")
        self.assertIsNone(paths.literal_text("url", False))
        self.assertEqual(paths.literal_text("/x", True), "/x")

    def test_key_ignores_variable_names_and_case(self):
        self.assertEqual(paths.key("/Api/Users/{id}"), ("api", "users", "{}"))

    def test_match_score(self):
        k = paths.key
        self.assertEqual(paths.match_score(k("/api/users/{}"), k("/api/users/{user_id}")), 2)
        # istemci temel adresi de içeriyor / sunucu önek altında
        self.assertEqual(paths.match_score(k("/gateway/api/users/1"), k("/api/users/{id}")), 1)
        self.assertEqual(paths.match_score(k("/users/active/{}"), k("/api/users/active/{id}")), 1)
        # sonekte tek ortak sabit yetmez
        self.assertEqual(paths.match_score(k("/price/queryall"), k("/api/order/price/{id}")), 0)
        # tek parça sonek ya da sabit parçası olmayan yol eşleşmez
        self.assertEqual(paths.match_score(k("/x/users"), k("/users")), 0)
        self.assertEqual(paths.match_score(k("/{}"), k("/{id}")), 0)
        self.assertEqual(paths.match_score(k("/api/orders"), k("/api/users")), 0)

    def test_structural_tie_break(self):
        c = detect_in({
            "C.java": """
                @RequestMapping("/api/contacts")
                class C {
                    @GetMapping("/welcome") public void welcome() {}
                    @GetMapping("/{id}") public void one() {}
                }
            """,
            "client.ts": "export const get = (id) => fetch(`/api/contacts/${id}`);\n",
        })
        self.assertEqual(c.client_calls[0].matches, ["C.java::GET /api/contacts/{id}"])

    def test_looks_like_path(self):
        self.assertTrue(paths.looks_like_path("/api/x"))
        self.assertTrue(paths.looks_like_path("https://h/x"))
        self.assertFalse(paths.looks_like_path("config-key"))
        self.assertFalse(paths.looks_like_path("./local.json"))
        self.assertFalse(paths.looks_like_path("not a path/x"))


class RuleFileTests(unittest.TestCase):
    def test_bundled_rules_load(self):
        rules = load_rules()
        kinds = {r.kind for r in rules}
        self.assertEqual(kinds, {"endpoint", "prefix", "client", "entity"})

    def test_invalid_rules_are_rejected(self):
        base = {"id": "r", "kind": "endpoint", "target": "function", "languages": ["python"]}
        with self.assertRaises(RuleError):
            parse_rule({**base, "kind": "bilinmeyen"})
        with self.assertRaises(RuleError):
            parse_rule({**base, "annotation": "("})
        with self.assertRaises(RuleError):
            parse_rule({**base, "target": "call"})  # call deseni yok
        with self.assertRaises(RuleError):
            parse_rule({**base, "languages": []})

    def test_rules_can_be_extended_from_a_directory(self):
        directory = tempfile.mkdtemp()
        try:
            Path(directory, "custom.yml").write_text(
                "- id: hug\n  kind: endpoint\n  target: function\n  languages: [python]\n"
                "  annotation: 'hug\\.(?P<method>get)'\n  path: [0]\n",
                encoding="utf-8",
            )
            rules = load_rules(directory)
            root = tempfile.mkdtemp()
            Path(root, "a.py").write_text('@hug.get("/hi")\ndef hi():\n    pass\n', encoding="utf-8")
            components = detect_components(CodeParser().parse_laast(root), rules)
            shutil.rmtree(root)
        finally:
            shutil.rmtree(directory)
        self.assertEqual(endpoints_of(components), {("GET", "/hi")})


class FrameworkTests(unittest.TestCase):
    def test_flask_route_methods_and_blueprint_prefix(self):
        c = detect_in({"app.py": """
            from flask import Blueprint
            bp = Blueprint("users", __name__, url_prefix="/users")

            @bp.route("/<int:uid>", methods=["GET", "DELETE"])
            def user(uid):
                pass

            @bp.route("/")
            def index():
                pass
        """})
        self.assertEqual(endpoints_of(c), {
            ("GET", "/users/{uid}"), ("DELETE", "/users/{uid}"), ("GET", "/users"),
        })

    def test_spring_request_mapping_with_method(self):
        c = detect_in({"A.java": """
            @RestController
            @RequestMapping(value = "/api/a")
            class AController {
                @RequestMapping(value = "/x", method = RequestMethod.PUT)
                public void x() {}
                @GetMapping({"/y", "/z"})
                public void y() {}
            }
        """})
        self.assertEqual(endpoints_of(c), {("PUT", "/api/a/x"), ("GET", "/api/a/y")})

    def test_aspnet_route_tokens_and_minimal_api(self):
        c = detect_in({"Api.cs": """
            [Route("api/[controller]")]
            public class UsersController : ControllerBase {
                [HttpGet("{id}")]
                public User Get(int id) => null;
                [HttpPost]
                [Route("~/register")]
                public void Register() {}
            }
            public static class Minimal {
                public static void Map(WebApplication app) {
                    app.MapDelete("/items/{id}", (int id) => Results.Ok());
                }
            }
        """})
        self.assertEqual(endpoints_of(c), {
            ("GET", "/api/Users/{id}"), ("POST", "/register"), ("DELETE", "/items/{id}"),
        })

    def test_nest_controller_and_express_router(self):
        c = detect_in({
            "users.controller.ts": """
                @Controller('users')
                export class UsersController {
                    @Get(':id')
                    findOne() {}
                    @Post()
                    create() {}
                }
            """,
            "server.js": """
                const app = express();
                app.get('/health', (req, res) => res.send('ok'));
                const cache = new Map();
                cache.get('/not-a-route');
            """,
        })
        self.assertEqual(endpoints_of(c), {
            ("GET", "/users/{id}"), ("POST", "/users"), ("GET", "/health"),
        })

    def test_jquery_ajax_object_argument(self):
        c = detect_in({"ui.js": """
            function cancel(id) {
                $.ajax({ type: "post", url: "/api/v1/orders/" + id + "/cancel", data: {} });
                $.ajax({ url: path, type: "get" });
            }
        """})
        self.assertEqual([(k.method, k.path) for k in c.client_calls], [("POST", "/api/v1/orders/{}/cancel")])

    def test_client_calls_ignore_non_url_strings(self):
        c = detect_in({"client.py": """
            import requests
            def f(session, cache):
                requests.get("https://example.com/api/items")
                session.post("/api/items", json={})
                cache.get("user-key")
        """})
        self.assertEqual({(k.method, k.path) for k in c.client_calls},
                         {("GET", "/api/items"), ("POST", "/api/items")})

    def test_entities(self):
        c = detect_in({
            "m.py": """
                from dataclasses import dataclass
                from pydantic import BaseModel
                class UserIn(BaseModel):
                    name: str
                @dataclass
                class Point:
                    x: int
                class Plain:
                    pass
            """,
            "E.java": "@Entity\nclass Order {}\nrecord Line(int qty) {}\n",
        })
        self.assertEqual(set(c.entities), {
            "m.py::UserIn", "m.py::Point", "E.java::Order", "E.java::Line",
        })


class ClientPathTests(unittest.TestCase):
    """RQ1'de kaçırılan istemci çağrısı desenleri."""

    def calls(self, files):
        return {(c.method, c.path) for c in detect_in(files).client_calls}

    def test_url_built_in_local_variable(self):
        self.assertEqual(self.calls({"S.java": """
            public class S {
                public Object all(String id) {
                    String base = getServiceUrl("ts-station-service");
                    String stations = base + "/api/v1/stationservice/stations";
                    restTemplate.exchange(stations, HttpMethod.GET, null, Object.class);
                    return restTemplate.exchange(stations + "/" + id, HttpMethod.DELETE, null, Object.class);
                }
                public Object other() {
                    String stations = "/api/v1/other";   // başka fonksiyonun değişkeni karışmaz
                    return restTemplate.getForObject(stations, Object.class);
                }
            }
        """}), {("GET", "/api/v1/stationservice/stations"), ("DELETE", "/api/v1/stationservice/stations/{}"),
                ("GET", "/api/v1/other")})

    def test_adjacent_variables_form_one_segment(self):
        self.assertEqual(paths.normalize("/api/trips/{}{}"), "/api/trips/{}")

    def test_angular_http(self):
        self.assertEqual(self.calls({"a.js": """
            app.controller("c", function ($scope, $http) {
                $http({ method: "delete", url: "/api/v1/configs/" + id, headers: {} });
                $http.get("/api/v1/configs");
            });
        """}), {("DELETE", "/api/v1/configs/{}"), ("GET", "/api/v1/configs")})

    def test_node_bin_is_parsed_but_dotnet_bin_is_not(self):
        components = detect_in({
            "office/bin/router.js": "router.get('/getAll', function (req, res) {});\n",
            "office/app.js": "var router = require('./bin/router');\napp.use('/office', router);\n",
            "api/bin/Debug/Gen.cs": "class Gen { [HttpGet(\"/gen\")] public void G() {} }\n",
        })
        # app.use('/office', router) önek verir; .NET derleme çıktısı okunmaz
        self.assertEqual(endpoints_of(components), {("GET", "/office/getAll")})

    def test_express_mount_with_es_import(self):
        components = detect_in({
            "routes/users.js": "router.post('/:id', (req, res) => {});\nexport default router;\n",
            "app.js": "import users from './routes/users';\napp.use('/api/users', users);\n",
        })
        self.assertEqual(endpoints_of(components), {("POST", "/api/users/{id}")})


class PolyglotTests(unittest.TestCase):
    """Aynı sistemin dört dilde yazılmış servisleri ve TypeScript ön yüzü."""

    @classmethod
    def setUpClass(cls):
        cls.components = detect_components(CodeParser().parse_laast(str(POLYGLOT)))
        cls.calls = {c.source: c for c in cls.components.client_calls}

    def test_endpoints_in_four_frameworks(self):
        frameworks = {e.framework for e in self.components.endpoints}
        self.assertEqual(frameworks, {"FastAPI/Flask", "Spring", "ASP.NET Core", "Express"})
        self.assertIn(("GET", "/catalog/Products/{id}"), endpoints_of(self.components))

    def test_cross_language_links(self):
        ts, py = "frontend/src/api.ts::", "users/app.py::"
        expected = [
            (ts + "loadUser", py + "GET /api/users/{user_id}"),                             # TS -> Python
            (ts + "deleteOrder", "orders/OrderController.java::DELETE /api/orders/{id}"),   # TS -> Java
            (ts + "loadProducts", "catalog/ProductsController.cs::GET /catalog/Products"),  # TS -> C#
            ("orders/OrderController.java::OrderController.delete",
             py + "GET /api/users/{user_id}"),                                              # Java -> Python
            (py + "notify_signup", "notify/server.js::POST /notify/{channel}"),             # Python -> JS
        ]
        for source, endpoint in expected:
            self.assertEqual(self.calls[source].matches, [endpoint], source)

    def test_method_must_agree(self):
        # GET /api/users ile POST /api/orders karışmaz; dış servise giden çağrı eşleşmez
        load_users = self.calls["frontend/src/api.ts::loadUsers"]
        self.assertEqual(load_users.matches, ["users/app.py::GET /api/users"])
        self.assertEqual(self.calls["frontend/src/api.ts::external"].matches, [])

    def test_impact_crosses_languages(self):
        parsed, relations = CodeParser().parse_directory(str(POLYGLOT))
        builder = GraphBuilder()
        builder.add_parsed_data(parsed)
        for rel in relations:
            builder.add_relationship(rel["source"], rel["target"], rel["relation_type"])

        endpoint = "users/app.py::GET /api/users/{user_id}"
        self.assertEqual(builder.graph.nodes[endpoint]["node_type"], "endpoint")
        self.assertEqual(builder.graph.nodes[endpoint]["method"], "GET")
        self.assertEqual(builder.graph.nodes["users/app.py::User"]["role"], "entity")

        affected = set(builder.get_affected_nodes("users/app.py::get_user"))
        self.assertIn(endpoint, affected)
        self.assertIn("frontend/src/api.ts::loadUser", affected)                       # TypeScript
        self.assertIn("orders/OrderController.java::OrderController.delete", affected)  # Java
        self.assertNotIn("frontend/src/api.ts::createOrder", affected)


class AnalyzeApiSummaryTests(unittest.TestCase):
    def test_response_contains_api_summary(self):
        with fake_repo(POLYGLOT):  # fikstür silinmez, ağa çıkılmaz
            result = main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL))
        stats = result["api"]["stats"]
        self.assertEqual(stats["endpoints"], 7)
        self.assertEqual(stats["client_calls"], 8)
        self.assertEqual(stats["matched_calls"], 7)
        self.assertEqual(stats["entities"], 3)
        self.assertTrue(os.path.isdir(POLYGLOT))


if __name__ == "__main__":
    unittest.main()
