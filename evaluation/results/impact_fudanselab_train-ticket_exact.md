## github.com/fudanselab/train-ticket (exact)

Baş commit `313886e9`, 2026-12-21. 279 commit okundu, 40 commit ölçüldü (9 tanesinde 2'den az, 0 tanesinde 20'den fazla kaynak dosya değişmiş, 230 tanesi ön elemede ya da ebeveyn analizinde düştü); 284 sorgu.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 24.3 | 14.4 | 8.9 | 9.9 | 11.4 | 8.7 | 30.8 | 13.9 | 15.3 | 8.4 |
| Ağırlıksız erişilebilirlik | 25.7 | 15.3 | 8.9 | 10.7 | 11.8 | 9.0 | 31.5 | 13.9 | 15.2 | 8.6 |
| Yalnızca import grafı | 8.8 | 3.8 | 1.9 | 2.6 | 2.6 | 2.2 | 9.7 | 2.6 | 9.1 | 0.4 |
| Aynı klasör | 34.2 | 30.3 | 25.0 | 19.0 | 30.6 | 28.3 | 40.5 | 100.0 | 1.3 | 833.0 |

Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.

**Risk sınıfına göre isabet (CIG):**

| Risk | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 1109 | 199 | 17.9 |
| Orta | 699 | 97 | 13.9 |
| Düşük | 583 | 25 | 4.3 |

**Birlikte değişen çiftlerin grafla ilişkisi:**

| İlişki | Çift | Oran |
|---|---|---|
| Tohuma bağımlı (etki yönü) | 321 | 11.1 |
| Tohumun bağımlılığı (ters yön) | 349 | 12.1 |
| Kardeş (ortak bağımlılık / bağımlı) | 516 | 17.8 |
| Graf bağı yok | 1708 | 59.0 |

