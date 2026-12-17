package shop.orders;

@RestController
@RequestMapping("/api/orders")
public class OrderController {
    private RestTemplate restTemplate;

    @PostMapping
    public Order create(@RequestBody Order order) { return order; }

    @DeleteMapping("/{id}")
    public void delete(@PathVariable long id) {
        restTemplate.getForObject("http://users:8000/api/users/" + id, User.class);
    }
}

@Entity
class Order { long id; }
