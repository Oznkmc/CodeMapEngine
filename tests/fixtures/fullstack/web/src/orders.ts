import axios from 'axios';

export async function placeOrder(customerId: number, total: number) {
  return axios.post('/api/orders', { customerId, total });
}

export async function loadOrder(id: number) {
  const res = await fetch(`/api/orders/${id}`);
  return res.json();
}

export async function loadProducts() {
  return (await axios.get('/api/products')).data;
}

export async function loadInvoices() {
  return (await axios.get('/api/invoices')).data;
}
