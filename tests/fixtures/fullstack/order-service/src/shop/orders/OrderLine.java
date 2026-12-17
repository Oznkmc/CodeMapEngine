package shop.orders;

@Entity
public class OrderLine {
    @Id
    private Long id;

    @ManyToOne
    private Order order;

    private int quantity;
}
