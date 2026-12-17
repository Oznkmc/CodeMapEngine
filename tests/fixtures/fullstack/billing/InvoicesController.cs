namespace Billing;

[ApiController]
[Authorize]
[Route("api/invoices")]
public class InvoicesController : ControllerBase
{
    private readonly BillingContext _context;

    public InvoicesController(BillingContext context)
    {
        _context = context;
    }

    [HttpGet]
    public List<Invoice> List() => _context.Invoices.Where(i => i.Amount > 0).ToList();

    [HttpPost]
    public void Pay(Payment payment)
    {
        _context.Payments.Add(payment);
        _context.SaveChanges();
    }
}
