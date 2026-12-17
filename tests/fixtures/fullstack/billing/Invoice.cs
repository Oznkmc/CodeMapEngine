namespace Billing;

public class Invoice
{
    public int Id { get; set; }
    public long CustomerId { get; set; }
    [Column("amount_due")]
    public decimal Amount { get; set; }
    public List<Payment> Payments { get; set; }
}

public class Payment
{
    [Key]
    public int PaymentNo { get; set; }
    public int InvoiceId { get; set; }
    public Invoice Invoice { get; set; }
    [NotMapped]
    public string Display { get; set; }
}
