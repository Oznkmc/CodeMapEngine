import axios from 'axios';
export async function loadUsers() { return fetch('/api/users'); }
export async function loadUser(id: string) { return fetch(`/api/users/${id}`); }
export async function createOrder(order: object) { return axios.post('/api/orders', order); }
export async function deleteOrder(id: string) { return fetch(`/api/orders/${id}`, { method: 'DELETE' }); }
export async function loadProducts() { return axios.get('http://catalog:8080/catalog/products'); }
export const external = () => fetch('https://api.github.com/repos/x/y');
