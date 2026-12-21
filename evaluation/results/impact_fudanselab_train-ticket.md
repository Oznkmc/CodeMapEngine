## github.com/fudanselab/train-ticket (current_graph)

Baş commit `313886e9`, 2026-12-21. 279 commit okundu, 45 commit ölçüldü (200 tanesinde 2'den az, 34 tanesinde 20'den fazla kaynak dosya değişmiş); 389 sorgu.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 16.4 | 12.3 | 7.9 | 8.5 | 10.3 | 6.8 | 24.7 | 13.2 | 8.2 | 13.0 |
| Ağırlıksız erişilebilirlik | 15.9 | 13.3 | 8.2 | 9.0 | 10.6 | 6.9 | 24.9 | 13.3 | 8.1 | 13.9 |
| Yalnızca import grafı | 10.8 | 5.2 | 2.8 | 3.3 | 3.5 | 2.7 | 13.6 | 3.5 | 9.0 | 1.3 |
| Aynı klasör | 45.0 | 39.0 | 27.9 | 22.2 | 31.2 | 27.8 | 53.4 | 100.0 | 1.6 | 704.0 |

Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.

**Risk sınıfına göre isabet (CIG):**

| Risk | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 2168 | 280 | 12.9 |
| Orta | 1391 | 104 | 7.5 |
| Düşük | 1497 | 39 | 2.6 |

**Birlikte değişen çiftlerin grafla ilişkisi:**

| İlişki | Çift | Oran |
|---|---|---|
| Tohuma bağımlı (etki yönü) | 427 | 9.5 |
| Tohumun bağımlılığı (ters yön) | 516 | 11.5 |
| Kardeş (ortak bağımlılık / bağımlı) | 1223 | 27.3 |
| Graf bağı yok | 2310 | 51.6 |

