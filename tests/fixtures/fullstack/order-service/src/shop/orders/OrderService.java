package shop.orders;

import java.util.List;

@Service
public class OrderService {
    private static final String CANCEL_SQL = "UPDATE orders SET status = 'CANCELLED' WHERE id = ?";

    @Autowired
    private OrderRepository orderRepository;
    private JdbcTemplate jdbcTemplate;

    public Order placeOrder(Order order) {
        return orderRepository.save(order);
    }

    public Order findOrder(long id) {
        return orderRepository.findById(id).orElse(null);
    }

    public List<Order> forCustomer(long customerId) {
        return orderRepository.findByCustomer(customerId);
    }

    public void markShipped(long id) {
        jdbcTemplate.update("UPDATE orders SET status = 'SHIPPED' WHERE id = ?", id);
    }

    public int lineCount(long id) {
        return jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM order_line l JOIN orders o ON o.id = l.order_id WHERE o.id = " + id,
            Integer.class);
    }
}
