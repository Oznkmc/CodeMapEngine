namespace Shop.Catalog;

[ApiController]
[Route("catalog/[controller]")]
public class ProductsController : ControllerBase
{
    [HttpGet]
    public IEnumerable<Product> List() => new List<Product>();

    [HttpGet("{id:int}")]
    public Product Get(int id) => new Product(id, "x");
}

public record Product(int Id, string Name);
