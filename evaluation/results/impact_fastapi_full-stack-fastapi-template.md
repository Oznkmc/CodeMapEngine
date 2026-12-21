## github.com/fastapi/full-stack-fastapi-template (current_graph)

Baş commit `19245037`, 2026-12-21. 1000 commit okundu, 54 commit ölçüldü (941 tanesinde 2'den az, 5 tanesinde 20'den fazla kaynak dosya değişmiş); 226 sorgu.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 17.7 | 8.8 | 5.3 | 12.0 | 15.1 | 10.8 | 22.7 | 18.1 | 15.1 | 4.3 |
| Ağırlıksız erişilebilirlik | 19.0 | 9.3 | 5.9 | 12.6 | 16.7 | 11.0 | 24.1 | 18.3 | 14.7 | 4.6 |
| Yalnızca import grafı | 18.6 | 8.1 | 5.2 | 10.8 | 14.7 | 10.2 | 21.9 | 15.7 | 13.3 | 3.5 |
| Aynı klasör | 36.7 | 30.4 | 26.3 | 26.3 | 44.7 | 36.2 | 47.4 | 100.0 | 3.5 | 150.0 |

Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.

**Risk sınıfına göre isabet (CIG):**

| Risk | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 465 | 93 | 20.0 |
| Orta | 321 | 40 | 12.5 |
| Düşük | 187 | 8 | 4.3 |

**Birlikte değişen çiftlerin grafla ilişkisi:**

| İlişki | Çift | Oran |
|---|---|---|
| Tohuma bağımlı (etki yönü) | 144 | 12.3 |
| Tohumun bağımlılığı (ters yön) | 146 | 12.4 |
| Kardeş (ortak bağımlılık / bağımlı) | 464 | 39.5 |
| Graf bağı yok | 420 | 35.8 |

