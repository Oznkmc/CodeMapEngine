## github.com/fudanselab/train-ticket (current_graph)

Baş commit `313886e9`, 2026-12-20. 279 commit okundu, 44 commit ölçüldü (201 tanesinde 2'den az, 34 tanesinde 20'den fazla kaynak dosya değişmiş); 387 sorgu.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 18.1 | 12.6 | 7.9 | 8.3 | 9.8 | 6.8 | 25.7 | 12.3 | 9.1 | 12.2 |
| Ağırlıksız erişilebilirlik | 16.0 | 13.3 | 8.1 | 8.8 | 10.2 | 6.7 | 24.8 | 12.4 | 8.9 | 13.2 |
| Yalnızca import grafı | 10.6 | 5.2 | 2.8 | 3.0 | 3.2 | 2.4 | 13.4 | 3.3 | 8.9 | 1.3 |
| Aynı klasör | 44.7 | 39.1 | 28.0 | 21.8 | 30.9 | 27.4 | 53.2 | 100.0 | 1.7 | 702.0 |

Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.

**Risk sınıfına göre isabet (CIG):**

| Risk | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 1990 | 274 | 13.8 |
| Orta | 1310 | 102 | 7.8 |
| Düşük | 1437 | 33 | 2.3 |

**Birlikte değişen çiftlerin grafla ilişkisi:**

| İlişki | Çift | Oran |
|---|---|---|
| Tohuma bağımlı (etki yönü) | 413 | 9.2 |
| Tohumun bağımlılığı (ters yön) | 487 | 10.9 |
| Kardeş (ortak bağımlılık / bağımlı) | 1227 | 27.4 |
| Graf bağı yok | 2347 | 52.5 |

