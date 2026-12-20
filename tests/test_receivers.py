"""Alıcı türüne dayalı çağrı çözümleme (RQ2'de bulunan hata desenleri)."""

import unittest

from backend.app.laast.receivers import split_chain
from tests.test_laast import build, symbol

COMMON = {
    "common/Gender.java": """
        package common;
        public enum Gender {
            MALE(0, "m");
            private int code; private String name;
            Gender(int code, String name) { this.code = code; this.name = name; }
            public int getCode() { return code; }
            public String getName() { return name; }
        }
    """,
    "common/OrderStatus.java": """
        package common;
        public enum OrderStatus {
            PAID(1, "paid");
            private int code; private String name;
            OrderStatus(int code, String name) { this.code = code; this.name = name; }
            public int getCode() { return code; }
            public String getName() { return name; }
        }
    """,
    "common/Config.java": """
        package common;
        import lombok.Data;
        @Data
        public class Config { private String name; private TripId tripId; }
    """,
    "common/TripId.java": """
        package common;
        public class TripId { public String toString() { return "G1"; } }
    """,
    "common/Item.java": """
        package common;
        public class Item {
            public static class SpanBuilder { public Item build() { return new Item(); } }
        }
    """,
}


def calls_of(edges, source):
    return {t for s, t, r in edges if r == "calls" and s == source}


class ReceiverTypeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project, _, cls.edges = build({
            **COMMON,
            "svc/AdminController.java": """
                package svc;
                import common.*;
                import org.springframework.boot.web.client.RestTemplateBuilder;
                import java.util.List;
                public class AdminController {
                    private OrderService orderService;
                    public String modifyConfig(Config c) { return c.getName(); }
                    public String gender(Gender g) { return g.getName(); }
                    public Object rest(RestTemplateBuilder builder) { return builder.build(); }
                    public void print() { System.out.printf("%d", 1); }
                    public int status() { return OrderStatus.PAID.getCode(); }
                    public String trip(Config c) { return c.getTripId().toString(); }
                    public void create() { orderService.create(); }
                    public int loop(List<OrderStatus> all) {
                        for (OrderStatus s : all) { return s.getCode(); }
                        return 0;
                    }
                    public Object local() { Item.SpanBuilder b = new Item.SpanBuilder(); return b.build(); }
                    public Object fresh() { return new Item.SpanBuilder().build(); }
                }
            """,
            "svc/OrderService.java": """
                package svc;
                public interface OrderService { void create(); }
            """,
            "svc/OrderServiceImpl.java": """
                package svc;
                public class OrderServiceImpl implements OrderService { public void create() {} }
            """,
        })

    def targets(self, method):
        return calls_of(self.edges, f"svc/AdminController.java::AdminController.{method}")

    def test_lombok_getter_does_not_bind_to_other_class(self):
        # Config'in getName'i Lombok'un ürettiği erişimci: projedeki başka getName'e gitmez
        self.assertEqual(self.targets("modifyConfig"), set())
        self.assertEqual(self.targets("gender"), {"common/Gender.java::Gender.getName"})

    def test_external_receiver_has_no_edge(self):
        self.assertEqual(self.targets("rest"), set())
        self.assertEqual(self.targets("print"), set())

    def test_enum_constant_and_foreach_variable(self):
        self.assertEqual(self.targets("status"), {"common/OrderStatus.java::OrderStatus.getCode"})
        self.assertEqual(self.targets("loop"), {"common/OrderStatus.java::OrderStatus.getCode"})

    def test_chain_through_lombok_getter(self):
        # c.getTripId() -> tripId alanının türü (TripId) -> TripId.toString
        self.assertEqual(self.targets("trip"), {"common/TripId.java::TripId.toString"})

    def test_interface_call_reaches_implementation(self):
        self.assertEqual(self.targets("create"), {
            "svc/OrderService.java::OrderService.create",
            "svc/OrderServiceImpl.java::OrderServiceImpl.create",
        })

    def test_local_and_new_receivers(self):
        # new Item.SpanBuilder() yapıcı kenarı + build() türden çözülür
        expected = {"common/Item.java::Item.SpanBuilder.build", "common/Item.java::Item.SpanBuilder"}
        self.assertEqual(self.targets("local"), expected)
        self.assertEqual(self.targets("fresh"), expected)

    def test_variables_and_return_types_are_recorded(self):
        loop = symbol(self.project, "svc/AdminController.java::AdminController.loop")
        self.assertEqual(loop.variables, {"all": "List", "s": "OrderStatus"})
        build_method = symbol(self.project, "common/Item.java::Item.SpanBuilder.build")
        self.assertEqual(build_method.return_type, "Item")


class InheritedMethodTests(unittest.TestCase):
    def test_bare_call_uses_class_hierarchy(self):
        # TCCall, ChainCallable'dan türer: getParent() aynı paketteki ChainRunnable'a gitmez
        _, _, edges = build({
            "m/ChainCallable.java": """
                package m;
                public class ChainCallable { public Object getParent() { return null; } }
            """,
            "m/ChainRunnable.java": """
                package m;
                public class ChainRunnable { public Object getParent() { return null; } }
            """,
            "m/TCCall.java": """
                package m;
                public class TCCall extends ChainCallable {
                    public Object start() { return getParent(); }
                }
            """,
            "m/Adapter.java": """
                package m;
                import org.springframework.web.servlet.HandlerInterceptorAdapter;
                public class Adapter extends HandlerInterceptorAdapter {
                    public boolean check() { return preHandle(null, null, null); }
                }
                class Other { public boolean preHandle(Object a, Object b, Object c) { return true; } }
            """,
        })
        self.assertEqual(calls_of(edges, "m/TCCall.java::TCCall.start"),
                         {"m/ChainCallable.java::ChainCallable.getParent"})
        # Kütüphaneden kalıtılan metot: projedeki aynı adlı metoda bağlanmaz
        self.assertEqual(calls_of(edges, "m/Adapter.java::Adapter.check"), set())

    def test_untyped_receiver_falls_back_to_name_rules(self):
        _, _, edges = build({
            "app/service.py": "def place(repo):\n    return repo.place_order()\n",
            "app/repo.py": "class Repo:\n    def place_order(self):\n        return 1\n",
            "app/typed.py": (
                "from app.repo import Repo\n\n"
                "def run(r: Repo):\n    return r.place_order()\n"
            ),
        })
        self.assertEqual(calls_of(edges, "app/service.py::place"), {"app/repo.py::Repo.place_order"})
        self.assertEqual(calls_of(edges, "app/typed.py::run"), {"app/repo.py::Repo.place_order"})


class SplitChainTests(unittest.TestCase):
    def test_split(self):
        self.assertEqual(split_chain("a.b(x.y, z()).c"), ["a", "b(x.y, z())", "c"])
        self.assertEqual(split_chain("this.traceKeys.getHttp()"), ["this", "traceKeys", "getHttp()"])
        self.assertIsNone(split_chain("a.b("))
        self.assertIsNone(split_chain("a..b"))


if __name__ == "__main__":
    unittest.main()
