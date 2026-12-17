package shop.orders;

import java.util.List;

public interface OrderRepository extends JpaRepository<Order, Long> {
    @Query("select o from Order o where o.customer.id = ?1")
    List<Order> findByCustomer(long customerId);
}
