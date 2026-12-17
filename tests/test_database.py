"""Faz 3: veritabanı şeması çıkarımı ve kodun tablolara erişimi."""

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from backend.app import main
from backend.app.code_parser import CodeParser
from backend.app.database import access_mode, detect_schema
from backend.app.database.naming import lower_camel, snake_case, table_key, unquote
from backend.app.database.sql import looks_like_sql, parse_script, string_content, table_usage
from backend.app.graph.builder import GraphBuilder

FULLSTACK = Path(__file__).parent / "fixtures" / "fullstack"
ORDERS = "order-service/src/shop/orders"


def schema_of(files: dict[str, str]):
    with tempfile.TemporaryDirectory() as tmp:
        for name, source in files.items():
            path = Path(tmp, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(source), encoding="utf-8")
        return detect_schema(CodeParser().parse_laast(tmp))


def columns(schema, table_id):
    return {c.name: c for c in schema.tables[table_id].columns.values()}


class NamingTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(snake_case("OrderItem"), "order_item")
        self.assertEqual(snake_case("userID"), "user_id")
        self.assertEqual(snake_case("HTTPRequestLog"), "http_request_log")
        self.assertEqual(lower_camel("OrderItem"), "orderItem")
        self.assertEqual(unquote("`shop`.`orders`"), "orders")
        self.assertEqual(unquote("[dbo].[OrderItem]"), "OrderItem")
        for name in ("OrderItem", "order_item", '"ORDER_ITEM"', "[dbo].[OrderItem]"):
            self.assertEqual(table_key(name), "orderitem")


class SqlTests(unittest.TestCase):
    def test_looks_like_sql(self):
        self.assertTrue(looks_like_sql("SELECT * FROM users"))
        self.assertTrue(looks_like_sql("  update orders set a = 1"))
        self.assertTrue(looks_like_sql("with x as (select 1) select * from x"))
        self.assertFalse(looks_like_sql("/api/users"))
        self.assertFalse(looks_like_sql("Selected items"))
        self.assertFalse(looks_like_sql("Update your profile"))

    def test_string_content_of_concatenation(self):
        self.assertEqual(string_content("SELECT 1", True), "SELECT 1")
        self.assertEqual(
            string_content('"SELECT * FROM t WHERE id = " + id + " AND x = 1"', False),
            "SELECT * FROM t WHERE id =  ?  AND x = 1",
        )

    def test_table_usage(self):
        cases = [
            ("SELECT * FROM a JOIN b ON a.x = b.x WHERE y IN (SELECT z FROM c)", ["a", "b", "c"], []),
            ("INSERT INTO t (a) SELECT a FROM s", ["s"], ["t"]),
            ("UPDATE orders SET status = ? WHERE id = ?", [], ["orders"]),
            ("DELETE FROM `shop`.`orders` WHERE id = %s", [], ["orders"]),
            ("WITH recent AS (SELECT * FROM orders) SELECT * FROM recent", ["orders"], []),
            ("select o from Order o where o.customer.id = ?1", ["Order"], []),
            ("SELECT * FROM users WHERE id = ${id} AND org = #{org}", ["users"], []),
        ]
        for sql, reads, writes in cases:
            with self.subTest(sql=sql):
                self.assertEqual(table_usage(sql), (reads, writes))

    def test_regex_fallback_when_sqlglot_fails(self):
        reads, writes = table_usage("DELETE FROM sessions WHERE (((")
        self.assertEqual(writes, ["sessions"])
        self.assertEqual(reads, [])

    def test_parse_script(self):
        tables = {t.name: t for t in parse_script("db/v1.sql", textwrap.dedent("""
            CREATE TABLE `users` (
              `id` int NOT NULL AUTO_INCREMENT,
              `email` varchar(255),
              PRIMARY KEY (`id`)
            ) ENGINE=InnoDB;
            CREATE TABLE posts (id BIGINT PRIMARY KEY, author_id INT REFERENCES users(id));
            ALTER TABLE posts ADD COLUMN editor_id INT;
            ALTER TABLE posts ADD CONSTRAINT fk FOREIGN KEY (editor_id) REFERENCES users (id);
            INSERT INTO users VALUES (1, 'a');
        """))}
        self.assertEqual(set(tables), {"users", "posts"})
        users = {c.name: c for c in tables["users"].columns}
        self.assertTrue(users["id"].primary_key)
        self.assertFalse(users["email"].primary_key)
        self.assertIn("VARCHAR", users["email"].type.upper())
        self.assertEqual(tables["users"].line, 2)
        posts = {c.name: c for c in tables["posts"].columns}
        self.assertEqual((posts["author_id"].ref_table, posts["author_id"].ref_column), ("users", "id"))
        self.assertEqual((posts["editor_id"].ref_table, posts["editor_id"].ref_column), ("users", "id"))

    def test_access_mode(self):
        for name in ("save", "saveAll", "deleteById", "Add", "RemoveRange", "create", "bulk_create",
                     "update_or_create", "executeUpdate"):
            self.assertEqual(access_mode(name), "write", name)
        for name in ("findById", "findAll", "Where", "ToList", "filter", "get", "count", "exists"):
            self.assertEqual(access_mode(name), "read", name)


class FullStackSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = detect_schema(CodeParser().parse_laast(str(FULLSTACK)))

    def test_tables_per_service(self):
        self.assertEqual(set(self.schema.tables), {
            "db:order-service/orders", "db:order-service/customer", "db:order-service/order_line",
            "db:inventory/products", "db:inventory/categories", "db:inventory/stock_audit",
            "db:reviews/reviews_review", "db:reviews/review_tags",
            "db:billing/Invoices", "db:billing/payments",
            "db:notify/subscriptions",
        })

    def test_jpa_entity_merged_with_sql_schema(self):
        orders = self.schema.tables["db:order-service/orders"]
        self.assertEqual(orders.frameworks, ["jpa", "sql"])
        self.assertEqual(orders.entities, [f"{ORDERS}/Order.java::Order"])
        cols = columns(self.schema, "db:order-service/orders")
        # @Column(name), @JoinColumn(name); OneToMany / @Transient / static alanlar kolon değil
        self.assertEqual(list(cols), ["id", "customer_id", "total_amount", "status"])
        self.assertTrue(cols["id"].primary_key)
        self.assertEqual(cols["total_amount"].type, "BigDecimal")
        self.assertIn("VARCHAR", cols["status"].type)  # yalnızca schema.sql'de var
        # Varsayılan adlandırma: OrderLine -> order_line, fullName -> full_name, order -> order_id
        self.assertIn("full_name", columns(self.schema, "db:order-service/customer"))
        self.assertIn("order_id", columns(self.schema, "db:order-service/order_line"))

    def test_python_orms(self):
        products = columns(self.schema, "db:inventory/products")
        self.assertEqual(list(products), ["id", "sku", "stock", "category_id"])
        self.assertTrue(products["id"].primary_key)
        self.assertEqual(products["sku"].type, "String(32)")
        self.assertIn("name", columns(self.schema, "db:inventory/categories"))  # Column("name", ...)
        review = columns(self.schema, "db:reviews/reviews_review")
        self.assertEqual(list(review), ["id", "body", "rating", "reply_to_id"])  # ManyToMany yok
        self.assertEqual(list(columns(self.schema, "db:reviews/review_tags")), ["id", "tag_label"])
        self.assertTrue(self.schema.tables["db:inventory/stock_audit"].inferred)

    def test_ef_core_and_typeorm(self):
        invoices = columns(self.schema, "db:billing/Invoices")  # DbSet adı
        self.assertEqual(list(invoices), ["Id", "CustomerId", "amount_due"])
        payments = columns(self.schema, "db:billing/payments")  # ToTable("payments")
        self.assertEqual(list(payments), ["PaymentNo", "InvoiceId"])  # [NotMapped], gezinme yok
        self.assertTrue(payments["PaymentNo"].primary_key)
        subs = columns(self.schema, "db:notify/subscriptions")
        self.assertEqual(list(subs), ["id", "email_address", "channel"])
        self.assertTrue(subs["id"].primary_key)

    def test_foreign_keys(self):
        fks = {(fk.source, fk.target) for fk in self.schema.foreign_keys}
        self.assertEqual(fks, {
            ("db:order-service/orders::customer_id", "db:order-service/customer::id"),
            ("db:order-service/order_line::order_id", "db:order-service/orders::id"),
            ("db:inventory/products::category_id", "db:inventory/categories::id"),
            ("db:reviews/reviews_review::reply_to_id", "db:reviews/reviews_review::id"),
            ("db:billing/payments::InvoiceId", "db:billing/Invoices::Id"),
        })

    def test_accesses(self):
        found = {(a.source.split("::")[-1], a.mode, a.via, a.table.split("/")[-1])
                 for a in self.schema.accesses}
        expected = {
            ("OrderService.placeOrder", "write", "repository", "orders"),
            ("OrderService.findOrder", "read", "repository", "orders"),
            ("OrderService.forCustomer", "read", "repository", "orders"),
            ("OrderRepository.findByCustomer", "read", "sql", "orders"),  # @Query JPQL: Order -> orders
            ("OrderService.markShipped", "write", "sql", "orders"),
            ("OrderService", "write", "sql", "orders"),                  # CANCEL_SQL sabiti
            ("OrderService.lineCount", "read", "sql", "order_line"),     # "..." + id birleştirmesi
            ("OrderService.lineCount", "read", "sql", "orders"),
            ("list_products", "read", "sql", "products"),
            ("list_products", "read", "sql", "categories"),
            ("add_stock", "write", "sql", "products"),
            ("low_stock", "read", "sql", "products"),                    # sql = "..."; execute(sql)
            ("audit", "write", "sql", "stock_audit"),
            ("recent_reviews", "read", "django", "reviews_review"),
            ("post_review", "write", "django", "reviews_review"),
            ("InvoicesController.List", "read", "dbset", "Invoices"),
            ("InvoicesController.Pay", "write", "dbset", "payments"),
            ("SubscriptionService.subscribe", "write", "repository", "subscriptions"),
            ("SubscriptionService.active", "read", "repository", "subscriptions"),
        }
        self.assertEqual(found, expected)

    def test_summary_stats(self):
        self.assertEqual(self.schema.summary()["stats"], {
            "tables": 11, "columns": 29, "foreign_keys": 5, "mapped_entities": 10,
            "reads": 11, "writes": 8,
        })


class ScopeAndHeuristicTests(unittest.TestCase):
    def test_single_root_has_no_scope(self):
        schema = schema_of({"models.py": """
            class User(Base):
                __tablename__ = "users"
                id = Column(Integer, primary_key=True)
        """})
        self.assertEqual(set(schema.tables), {"db:users"})

    def test_same_table_in_two_services_stays_separate(self):
        entity = """
            package {pkg};
            @Entity
            public class User {{ @Id private Long id; }}
        """
        repo = """
            package {pkg};
            public interface UserRepository extends CrudRepository<User, Long> {{}}
        """
        service = """
            package {pkg};
            public class UserService {{
                private UserRepository userRepository;
                public void save(User u) {{ userRepository.save(u); }}
            }}
        """
        files = {}
        for svc in ("auth", "profile"):
            for name, src in (("User", entity), ("UserRepository", repo), ("UserService", service)):
                files[f"{svc}/src/{name}.java"] = src.format(pkg=svc)
        schema = schema_of(files)
        self.assertEqual(set(schema.tables), {"db:auth/user", "db:profile/user"})
        writes = {(a.source.split("/")[0], a.table) for a in schema.accesses}
        self.assertEqual(writes, {("auth", "db:auth/user"), ("profile", "db:profile/user")})

    def test_plain_text_does_not_create_tables(self):
        schema = schema_of({"ui.py": """
            def hint(show):
                show("Select a file from the list")
                cursor.execute("SELECT * FROM audit_log")
        """})
        self.assertEqual(set(schema.tables), {"db:audit_log"})

    def test_known_table_matched_from_any_string(self):
        schema = schema_of({
            "models.py": """
                class User(Base):
                    __tablename__ = "users"
                    id = Column(Integer, primary_key=True)
            """,
            "report.py": """
                def report(run):
                    run_report("SELECT id FROM users")
            """,
        })
        self.assertEqual([(a.source, a.mode) for a in schema.accesses], [("report.py::report", "read")])

    def test_sql_in_local_variables(self):
        schema = schema_of({
            "a.py": """
                def load(cur):
                    sql = "SELECT * FROM py_table WHERE id = %s"
                    cur.execute(sql)
            """,
            "B.java": """
                class B {
                    void m(long id) {
                        String query = "DELETE FROM java_table " + "WHERE id = " + id;
                        jdbc.update(query);
                    }
                }
            """,
            "c.ts": """
                export function c(db, id) {
                  const sql = `UPDATE ts_table SET seen = 1 WHERE id = ${id}`;
                  return db.run(sql);
                }
            """,
            "D.cs": """
                class D {
                    void M() {
                        var sql = @"INSERT INTO cs_table (a) VALUES (1)";
                        conn.Execute(sql);
                    }
                }
            """,
        })
        found = {(a.table, a.mode) for a in schema.accesses}
        self.assertEqual(found, {("db:py_table", "read"), ("db:java_table", "write"),
                                 ("db:ts_table", "write"), ("db:cs_table", "write")})

    def test_mongo_document(self):
        schema = schema_of({"Event.java": """
            @Document(collection = "events")
            public class Event { @Id private String id; private String eventType; }
        """, "AuditEntry.java": """
            @Document
            public class AuditEntry { @Id private String id; }
        """})
        self.assertEqual(set(schema.tables), {"db:events", "db:auditEntry"})
        self.assertEqual(schema.tables["db:events"].store, "mongodb")
        self.assertIn("eventType", columns(schema, "db:events"))  # Mongo'da ad dönüşümü yok


class GraphImpactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parsed, relationships = CodeParser().parse_directory(str(FULLSTACK))
        cls.builder = GraphBuilder()
        cls.builder.add_parsed_data(cls.parsed)
        for rel in relationships:
            cls.builder.add_relationship(rel["source"], rel["target"], rel["relation_type"])
        cls.graph = cls.builder.graph

    def test_table_and_column_nodes(self):
        self.assertEqual(self.graph.nodes["db:order-service/orders"]["node_type"], "table")
        column = self.graph.nodes["db:order-service/orders::status"]
        self.assertEqual(column["node_type"], "column")
        self.assertEqual(self.graph.edges["db:order-service/orders", "db:order-service/orders::status"]
                         ["relation_type"], "contains")
        self.assertEqual(self.graph.edges[f"{ORDERS}/Order.java::Order", "db:order-service/orders"]
                         ["relation_type"], "maps_to")
        self.assertEqual(self.graph.edges[f"{ORDERS}/OrderService.java::OrderService.placeOrder",
                                          "db:order-service/orders"]["relation_type"], "writes_table")

    def test_column_change_reaches_frontend(self):
        """Ön yüz -> calls_api -> uç nokta -> servis -> writes_table -> tablo -> kolon."""
        affected = set(self.builder.get_affected_nodes("db:order-service/orders::status"))
        for node in (
            "db:order-service/orders",
            f"{ORDERS}/Order.java::Order",
            f"{ORDERS}/OrderService.java::OrderService.placeOrder",
            f"{ORDERS}/OrderController.java::OrderController.create",
            f"{ORDERS}/OrderController.java::POST /api/orders",
            "web/src/orders.ts::placeOrder",
            "web/src/orders.ts::loadOrder",
        ):
            self.assertIn(node, affected)
        # Başka servisin tabloları etkilenmez
        self.assertNotIn("db:inventory/products", affected)
        self.assertNotIn("web/src/orders.ts::loadProducts", affected)

    def test_foreign_key_propagates(self):
        affected = set(self.builder.get_affected_nodes("db:inventory/categories::id"))
        self.assertIn("db:inventory/products::category_id", affected)
        self.assertIn("inventory/app.py::add_stock", affected)
        self.assertIn("web/src/orders.ts::loadProducts", affected)


class AnalyzeDatabaseSummaryTests(unittest.TestCase):
    def test_response_contains_database_summary(self):
        original = main.GitFetcher.clone_repository, main.GitFetcher.cleanup
        main.GitFetcher.clone_repository = staticmethod(lambda url: str(FULLSTACK))
        main.GitFetcher.cleanup = staticmethod(lambda path: None)  # fikstür silinmesin
        try:
            result = main.analyze_impact(main.AnalyzeRequest(repo_url="x"))
        finally:
            main.GitFetcher.clone_repository, main.GitFetcher.cleanup = original
        database = result["database"]
        self.assertEqual(database["stats"]["tables"], 11)
        orders = next(t for t in database["tables"] if t["id"] == "db:order-service/orders")
        self.assertEqual([c["name"] for c in orders["columns"]],
                         ["id", "customer_id", "total_amount", "status"])
        self.assertTrue(os.path.isdir(FULLSTACK))


if __name__ == "__main__":
    unittest.main()
